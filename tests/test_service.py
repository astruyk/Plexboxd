import asyncio
import json

from fastapi.testclient import TestClient

from plexboxd.config import Settings
from plexboxd.service import Rebuilder, create_app, is_relevant_event

SETTINGS = Settings(plex_username="Me", plex_account_id=1, webhook_secret="s3cret-value", debounce_seconds=0)


def event(kind="media.rate", title="Me", account_id=1):
    return {"event": kind, "Account": {"id": account_id, "title": title}}


def test_only_my_rate_and_scrobble_events_count():
    assert is_relevant_event(event("media.rate"), SETTINGS)
    assert is_relevant_event(event("media.scrobble", title="me"), SETTINGS)
    assert not is_relevant_event(event("media.play"), SETTINGS)
    assert not is_relevant_event(event("media.rate", title="Friend", account_id=7), SETTINGS)
    assert not is_relevant_event({}, SETTINGS)


def _client():
    app = create_app(SETTINGS, lambda: None)
    return TestClient(app), app.state.rebuilder  # no lifespan: scheduler not started


def test_rebuild_requires_secret():
    client, rebuilder = _client()
    assert client.post("/rebuild").status_code == 403
    assert client.post("/rebuild?secret=wrong").status_code == 403
    assert not rebuilder._event.is_set()


def test_manual_trigger_queues_rebuild():
    client, rebuilder = _client()
    r = client.post("/rebuild", headers={"X-Plexboxd-Secret": "s3cret-value"})
    assert r.status_code == 202 and rebuilder._event.is_set()


def test_plex_payload_from_other_user_is_ignored():
    client, rebuilder = _client()
    payload = json.dumps(event(title="Friend", account_id=7))
    r = client.post("/rebuild?secret=s3cret-value", files={"payload": (None, payload)})
    assert r.json() == {"status": "ignored"} and not rebuilder._event.is_set()

    payload = json.dumps(event())
    r = client.post("/rebuild?secret=s3cret-value", files={"payload": (None, payload)})
    assert r.status_code == 202 and rebuilder._event.is_set()


def test_webhook_disabled_returns_404():
    from dataclasses import replace

    app = create_app(replace(SETTINGS, webhook_enabled=False), lambda: None)
    assert TestClient(app).post("/rebuild?secret=s3cret-value").status_code == 404


def test_burst_of_triggers_causes_one_extra_build():
    from dataclasses import replace

    calls = []

    async def scenario():
        settings = replace(SETTINGS, debounce_seconds=1)
        rebuilder = Rebuilder(settings, lambda: calls.append(1))
        task = asyncio.create_task(rebuilder.run())
        await asyncio.sleep(0.2)  # startup build done
        for _ in range(5):
            rebuilder.trigger()
            await asyncio.sleep(0.05)
        await asyncio.sleep(1.6)
        task.cancel()

    asyncio.run(scenario())
    assert len(calls) == 2  # startup + one debounced rebuild


def test_failed_build_keeps_service_alive():
    async def scenario():
        def boom():
            raise RuntimeError("plex down")

        rebuilder = Rebuilder(SETTINGS, boom)
        await rebuilder._build("test")
        return rebuilder.last_status

    assert asyncio.run(scenario()) == "error"
