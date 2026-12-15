# Plexboxd

A small self-hosted generator that turns **your own** Plex ratings and watch
history into a clean, public, static web page. It runs as one container next to
Plex, rebuilds on a schedule (and when Plex tells it you rated or finished
something), and pushes plain HTML to GitHub Pages. Nothing on your network
accepts traffic from the internet.

```
Plex (LAN) ──read──> plexboxd container ──git push──> GitHub Pages ──> visitors
                         ▲
        Plex webhook ────┘  (local only, optional)
```

## What the page shows

- Header with your display name and avatar
- Stats: movies, shows and episodes watched, ratings count, hours watched this year, rating histogram
- Four tabs (Recent, Top movies, Top TV, All ratings), each linkable by URL; the top tabs have Load more
- Recently watched (latest 50, consecutive episodes of a show merged into one card, with an All / Movies / TV filter and Load more)
- Top rated movies and shows
- All ratings: poster grid with half-star ratings, with search, type and rating filters, and sorting by date rated, date last watched, rating, release year or title
- Every item links to its TMDB (or IMDb / TVDB) page

## Security model

- **Only your account.** History is requested for your account id and filtered
  again in code; ratings are read with your own token, so they are yours by
  construction. Other users of the server never appear.
- **No Plex URLs in the output.** Posters are downloaded during the build,
  resized to WebP and saved under a hashed filename. Plex thumb URLs, rating
  keys, file paths and library names never leave the container.
- **Leak check on every build.** Before anything is written or published the
  whole output is scanned for the Plex token, `X-Plex-Token`, `192.168.`,
  `plex.direct`, other private and Tailscale address ranges, `.ts.net`, Plex
  library paths, your Plex hostname, the GitHub token and the webhook secret.
  One hit fails the build and the previous site stays untouched.
- **Secrets only in env vars.** The Plex token is sent as a header, never in a
  URL. The GitHub token is passed to git through the environment, never on a
  command line or in a git config file. Logs are scrubbed of secrets.
- **Search engines are asked to stay out** by default (`ALLOW_INDEXING=false`).
  Anyone with the link can still view the page.

## Try it without Plex

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"        # Windows: .venv\Scripts\pip
.venv/bin/plexboxd preview --demo        # http://127.0.0.1:8766/
```

## Getting the tokens

**Plex token (`PLEX_TOKEN`)**: in Plex Web open any movie, choose
**⋯ → Get Info → View XML**. The address of the page that opens ends with
`X-Plex-Token=...`; copy that value. Use the token of the server owner account.

**GitHub token (`GITHUB_TOKEN`)**: GitHub → Settings → Developer settings →
Personal access tokens → **Fine-grained tokens** → Generate new token.

- Repository access: **Only select repositories** → your output repo
- Permissions: **Contents: Read and write** (nothing else)

**TMDB key**: not needed. Links are built from the IDs Plex already stores.

## GitHub Pages setup

1. Create a new **public** repository for the output, for example
   `youruser/plexboxd-site`. Keep it separate from this code repo so the token
   on your NAS can only touch published files. (Pages on a free account needs a
   public repo.)
2. Set `GITHUB_REPO=youruser/plexboxd-site` and `GITHUB_TOKEN` in `.env`, then
   start the container once so the first build is pushed.
3. In the output repo: **Settings → Pages → Build and deployment → Deploy from
   a branch**, branch `main`, folder `/ (root)`.
4. The page appears at `https://youruser.github.io/plexboxd-site/`.

Each publish force-pushes a single commit, so the repo stays small and does
not keep a public history of every change. If nothing changed since the last
publish, nothing is pushed.

**Custom domain (optional)**: set `CUSTOM_DOMAIN=ratings.example.com`, add a
DNS `CNAME` record pointing that name at `youruser.github.io`, then enter the
domain under Settings → Pages and enable **Enforce HTTPS**.

## Install on Unraid (Compose Manager)

1. Open an Unraid terminal and fetch the code:
   ```bash
   mkdir -p /mnt/user/appdata/plexboxd
   git clone https://github.com/astruyk/Plexboxd /mnt/user/appdata/plexboxd/repo
   cd /mnt/user/appdata/plexboxd/repo
   cp .env.example .env && chmod 600 .env
   nano .env
   ```
2. Fill in at least `PLEX_URL` (`http://<unraid-lan-ip>:32400`), `PLEX_TOKEN`,
   `PLEX_USERNAME`, `GITHUB_REPO`, `GITHUB_TOKEN` and a random `WEBHOOK_SECRET`
   (`openssl rand -hex 24`).
3. Docker tab → **Compose → Add New Stack**, name it `plexboxd`, and under
   **Advanced** set the stack directory to `/mnt/user/appdata/plexboxd/repo`.
   Then **Compose Up**. From the terminal the equivalent is
   `docker compose up -d`.

   The image `ghcr.io/astruyk/plexboxd:latest` is built and published by
   GitHub Actions on every push to `main` (tests must pass first). To update,
   use **Update Stack** in Compose Manager, or `docker compose pull && docker
   compose up -d`. Pin a specific build with a `sha-xxxxxxx` tag (or a `vX.Y.Z`
   tag once releases are tagged) if you'd rather not follow `latest`.
4. Watch the log (`docker logs -f plexboxd`). A healthy first run ends with
   `Leak check passed` and `Published to github.com/...`.

Generated files and the poster cache live in `/mnt/user/appdata/plexboxd/data`.

To check a build without publishing:

```bash
docker compose run --rm plexboxd plexboxd build --dry-run
```

### Plex webhook (optional, needs Plex Pass)

The compose file publishes the webhook port on `127.0.0.1` only. Because Plex
runs on the host network, it can reach it there and nothing else on the LAN
can. In Plex Web: **Settings → Webhooks → Add Webhook**:

```
http://127.0.0.1:8765/rebuild?secret=<WEBHOOK_SECRET>
```

Only your own `media.rate` and `media.scrobble` events trigger a rebuild;
events from other users are ignored. Bursts are debounced (`DEBOUNCE_SECONDS`).
To trigger by hand from the Unraid terminal:

```bash
curl -X POST "http://127.0.0.1:8765/rebuild?secret=<WEBHOOK_SECRET>"
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `PLEX_URL` | | Plex address as seen from the container |
| `PLEX_TOKEN` | | Server owner's token |
| `PLEX_USERNAME` | | Account whose history is published |
| `PLEX_ACCOUNT_ID` | resolved | Pin the server-local account id (owner is `1`) |
| `PLEX_LIBRARIES` | all movie + TV | Comma-separated library allowlist |
| `SITE_TITLE` | `Plexboxd` | Small label above your name |
| `DISPLAY_NAME` | username | Name in the header |
| `SHOW_AVATAR` | `true` | Include your Plex avatar |
| `AVATAR_URL` | | Use this image instead of the Plex avatar |
| `ALLOW_INDEXING` | `false` | Let search engines index the page |
| `TZ` | `America/Toronto` | Timezone for dates and "this year" |
| `RECENT_LIMIT` | `50` | Recently watched cards per page (Load more shows the next page) |
| `TOP_LIMIT` | `24` | Most cards per Top rated shelf (trimmed to whole rows) |
| `REBUILD_INTERVAL_MINUTES` | `60` | Scheduled rebuild interval |
| `DEBOUNCE_SECONDS` | `60` | Quiet time after a webhook before rebuilding |
| `WEBHOOK_ENABLED` | `true` | Enable `/rebuild` |
| `WEBHOOK_PORT` | `8765` | Port inside the container |
| `WEBHOOK_SECRET` | | Required value of `?secret=` |
| `PUBLISHER` | `local` | `github`, `local` (build only) or `cloudflare` (stub) |
| `GITHUB_REPO` | | Output repo, `owner/name` |
| `GITHUB_BRANCH` | `main` | Branch Pages serves from |
| `GITHUB_TOKEN` | | Fine-grained token for that repo |
| `CUSTOM_DOMAIN` | | Writes a `CNAME` file |
| `ENABLE_REVIEWS` | `false` | Written reviews (not implemented, see below) |
| `LEAK_EXTRA_PATTERNS` | | Extra strings the output must never contain |
| `DATA_DIR` | `data` (`/data` in Docker) | Site, cache and state |

## Commands

```
plexboxd build [--dry-run] [--demo]    build once; publishes unless --dry-run
plexboxd preview [--demo] [--port N]   build without publishing and serve on 127.0.0.1
plexboxd run                           scheduler + webhook (container default)
```

Add `-v` before the command for debug logging.

## Notes and limits

- **"Watched" counts** come from the library's watched state for your account.
  **Hours this year** sums the full runtime of each play in your history, so
  it is an estimate.
- **Date rated** uses Plex's `lastRatedAt`. Items Plex has no rating date for
  show no date.
- **Written reviews** live in Plex's cloud, not on your server, and are only
  reachable through the private, undocumented API behind watch.plex.tv. It can
  change or break without notice. The flag and a fail-soft hook exist, but the
  fetch is not implemented yet; turning the flag on only logs a warning.
- **Cloudflare Pages**: `publishers/cloudflare.py` is a stub showing where a
  wrangler-based publisher plugs in.

## Development

```bash
pip install -e ".[dev]"
pytest
```

Layout: `plex_client.py` (HTTP) → `sources.py` (what to fetch) → `model.py`
(pure shaping) → `posters.py` → `render.py` → `leakcheck.py` →
`publishers/`. `service.py` holds the scheduler and webhook, `cli.py` the
entry point.
