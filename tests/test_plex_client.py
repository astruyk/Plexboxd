import httpx
import pytest

from plexboxd import plex_client
from plexboxd.plex_client import PlexClient, PlexError

TOKEN = "tok-abcdef123456"


def make_client(handler):
    return PlexClient("http://plex.test:32400", TOKEN, transport=httpx.MockTransport(handler))


def container(**kw):
    return httpx.Response(200, json={"MediaContainer": kw})


def test_token_is_sent_in_header_never_in_url():
    seen = []

    def handler(request):
        seen.append(request)
        return container(Directory=[])

    make_client(handler).sections()
    assert seen[0].headers["X-Plex-Token"] == TOKEN
    assert TOKEN not in str(seen[0].url)


def test_sections_filters_by_type_and_allowlist():
    def handler(request):
        return container(Directory=[
            {"key": "1", "type": "movie", "title": "Movies"},
            {"key": "2", "type": "show", "title": "TV Shows"},
            {"key": "3", "type": "artist", "title": "Music"},
            {"key": "4", "type": "movie", "title": "Kids"},
        ])

    client = make_client(handler)
    assert [s["key"] for s in client.sections()] == ["1", "2", "4"]
    assert [s["key"] for s in client.sections(["movies", "tv shows"])] == ["1", "2"]


def test_resolve_account_id():
    def handler(request):
        return container(Account=[{"id": 1, "name": "Owner"}, {"id": 7, "name": "Friend"}])

    client = make_client(handler)
    assert client.resolve_account_id("owner") == 1
    with pytest.raises(PlexError):
        client.resolve_account_id("nobody")


def test_paging_follows_container_headers(monkeypatch):
    monkeypatch.setattr(plex_client, "PAGE", 2)
    starts = []

    def handler(request):
        start = int(request.headers["X-Plex-Container-Start"])
        starts.append(start)
        items = [{"ratingKey": str(i)} for i in range(5)][start : start + 2]
        return container(totalSize=5, Metadata=items)

    items = list(make_client(handler).section_items("1", plex_client.TYPE_MOVIE))
    assert [i["ratingKey"] for i in items] == ["0", "1", "2", "3", "4"]
    assert starts == [0, 2, 4]


def test_history_drops_other_accounts_and_libraries():
    entries = [
        {"accountID": 1, "type": "movie", "librarySectionID": "1", "viewedAt": 900, "title": "mine"},
        {"accountID": 7, "type": "movie", "librarySectionID": "1", "viewedAt": 800, "title": "friend"},
        {"accountID": 1, "type": "track", "librarySectionID": "3", "viewedAt": 700, "title": "song"},
        {"accountID": 1, "type": "episode", "librarySectionID": "9", "viewedAt": 600, "title": "hidden lib"},
        {"accountID": 1, "type": "episode", "librarySectionID": "2", "viewedAt": 500, "title": "mine too"},
        {"accountID": 1, "type": "movie", "librarySectionID": "1", "viewedAt": 10, "title": "too old"},
    ]

    def handler(request):
        assert request.url.params["accountID"] == "1"
        return container(Metadata=entries)

    got = make_client(handler).history(1, {"1", "2"}, since_epoch=100, min_entries=1)
    assert [e["title"] for e in got] == ["mine", "mine too"]


def test_history_reads_past_cutoff_until_min_entries():
    entries = [
        {"accountID": 1, "type": "movie", "librarySectionID": "1", "viewedAt": 50 - i, "title": str(i)}
        for i in range(6)
    ]
    got = make_client(lambda r: container(Metadata=entries)).history(
        1, {"1"}, since_epoch=1000, min_entries=4
    )
    assert len(got) == 4


def test_metadata_batches_and_survives_missing_items(monkeypatch):
    monkeypatch.setattr(plex_client, "META_BATCH", 2)
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if "9" in request.url.path:
            return httpx.Response(404)
        keys = request.url.path.rsplit("/", 1)[-1].split(",")
        return container(Metadata=[{"ratingKey": k, "duration": 1} for k in keys])

    meta = make_client(handler).metadata(["1", "2", "9", "", "2"])
    assert set(meta) == {"1", "2"}
    assert len(paths) == 2


def test_rated_episodes_falls_back_when_filter_rejected():
    def handler(request):
        if "episode.userRating>>" in request.url.params:
            return httpx.Response(400)
        return container(Metadata=[{"title": "a", "userRating": 8}, {"title": "b"}])

    eps = make_client(handler).rated_episodes("2")
    assert [e["title"] for e in eps] == ["a"]


def test_errors_do_not_include_token_or_host():
    client = make_client(lambda r: httpx.Response(401))
    with pytest.raises(PlexError) as err:
        client.sections()
    assert TOKEN not in str(err.value) and "plex.test" not in str(err.value)


def test_poster_redirect_is_followed_without_the_token():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.host == "plex.test":
            return httpx.Response(302, headers={"location": "https://images.example/photo/abc"})
        return httpx.Response(200, content=b"IMG")

    assert make_client(handler).image("/library/metadata/1/thumb/2") == b"IMG"
    assert seen[0].headers.get("X-Plex-Token") == TOKEN
    assert "X-Plex-Token" not in seen[1].headers and TOKEN not in str(seen[1].url)


def test_poster_redirect_to_plain_http_is_refused():
    def handler(request):
        return httpx.Response(302, headers={"location": "http://images.example/x"})

    assert make_client(handler).image("/library/metadata/1/thumb/2") is None
