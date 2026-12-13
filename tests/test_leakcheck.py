import pytest

from plexboxd.leakcheck import LeakError, assert_clean, scan

TOKEN = "aBcD1234efGH5678ijKL"


def _site(tmp_path, files):
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return tmp_path


def test_clean_site_passes(tmp_path):
    site = _site(tmp_path, {
        "index.html": "<a href='https://www.themoviedb.org/movie/603'>The Matrix</a>",
        "data/ratings.json": '{"items":[{"title":"10.0 Earthquake","year":2014}]}',
    })
    assert scan(site, {"PLEX_TOKEN": TOKEN}) == []
    assert_clean(site, {"PLEX_TOKEN": TOKEN})


@pytest.mark.parametrize(
    "content,rule",
    [
        (f"img?X-Plex-Token={TOKEN}", "X-Plex-Token"),
        (f'{{"t":"{TOKEN}"}}', "secret PLEX_TOKEN"),
        (f"case {TOKEN.upper()}", "secret PLEX_TOKEN"),
        ("http://192.168.2.109:32400/web", "private IP (192.168.x.x)"),
        ("https://1-2-3-4.abc123.plex.direct:32400", "plex.direct URL"),
        ("/library/metadata/123/thumb/1700", "Plex library path"),
        ("host nas.tail1234.ts.net", "Tailscale hostname"),
        ("server at 10.0.0.5 today", "private or tailnet IP address"),
        ("tailscale 100.101.102.103", "private or tailnet IP address"),
        ("docker 172.17.0.2", "private or tailnet IP address"),
    ],
)
def test_each_rule_fires(tmp_path, content, rule):
    site = _site(tmp_path, {"data/x.json": content})
    rules = {f.rule for f in scan(site, {"PLEX_TOKEN": TOKEN})}
    assert rule in rules


def test_token_inside_binary_file_is_caught(tmp_path):
    site = _site(tmp_path, {"posters/a.webp": b"\x00\x01RIFF" + TOKEN.encode() + b"\xff\xfe"})
    assert [f.rule for f in scan(site, {"PLEX_TOKEN": TOKEN})] == ["secret PLEX_TOKEN"]


def test_extra_patterns_and_host(tmp_path):
    site = _site(tmp_path, {"index.html": "see plex.Example.net for more"})
    assert scan(site, {}, ["plex.example.net"])[0].rule == "configured private pattern"


def test_error_never_echoes_the_secret(tmp_path):
    site = _site(tmp_path, {"index.html": TOKEN})
    with pytest.raises(LeakError) as err:
        assert_clean(site, {"PLEX_TOKEN": TOKEN})
    assert TOKEN not in str(err.value)
    assert "index.html" in str(err.value)


def test_public_addresses_do_not_trip_ip_rule(tmp_path):
    site = _site(tmp_path, {"index.html": "v 1.10.2.3 and 172.15.0.1 and 100.128.0.1 and 8.8.8.8"})
    assert scan(site) == []
