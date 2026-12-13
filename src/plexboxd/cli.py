"""Command line entry point.

  plexboxd build [--dry-run] [--demo]   one build; publishes unless --dry-run
  plexboxd preview [--demo] [--port N]  build without publishing, serve locally
  plexboxd run                          scheduler + webhook (the container default)
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import replace

from .config import ConfigError, Settings, load_dotenv


class _Redact(logging.Filter):
    """Belt and braces: scrub secrets from every log line."""

    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self.secrets = [s for s in secrets if len(s) >= 6]

    def filter(self, record: logging.LogRecord) -> bool:
        if self.secrets:
            message = record.getMessage()
            for secret in self.secrets:
                message = message.replace(secret, "***")
            record.msg, record.args = message, None
        return True


def setup_logging(settings: Settings, verbose: bool) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    )
    handler.addFilter(_Redact(list(settings.secrets().values())))
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    # httpx logs full request URLs at INFO; keep them out of the container log.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("PIL").setLevel(logging.WARNING)


def _source(settings: Settings, demo: bool):
    if demo:
        from .demo import DemoSource

        return DemoSource()
    from .sources import PlexSource

    return PlexSource(settings)


def _build_once(settings: Settings, *, demo: bool, publish: bool):
    from .build import build

    source = _source(settings, demo)
    try:
        return build(settings, source, publish=publish)
    finally:
        source.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="plexboxd", description=__doc__.split("\n")[0])
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="build once")
    p_build.add_argument("--dry-run", action="store_true", help="build but do not publish")
    p_build.add_argument("--demo", action="store_true", help="use bundled sample data")

    p_prev = sub.add_parser("preview", help="build without publishing and serve locally")
    p_prev.add_argument("--demo", action="store_true", help="use bundled sample data")
    p_prev.add_argument("--port", type=int, default=8766)
    p_prev.add_argument("--host", default="127.0.0.1")
    p_prev.add_argument("--no-build", action="store_true", help="serve the existing build")

    sub.add_parser("run", help="scheduler + webhook service")

    args = parser.parse_args(argv)
    load_dotenv()
    settings = Settings.from_env()
    demo = getattr(args, "demo", False)
    if demo:
        settings = replace(
            settings,
            display_name=settings.display_name or "Demo Viewer",
            data_dir=settings.data_dir / "demo",
        )
    setup_logging(settings, args.verbose)
    log = logging.getLogger("plexboxd")

    try:
        if args.command == "build":
            publish = not args.dry_run and not demo
            settings.validate(need_plex=not demo, need_publisher=publish)
            _build_once(settings, demo=demo, publish=publish)
            return 0

        import uvicorn

        from .service import create_app

        if args.command == "preview":
            settings.validate(need_plex=not demo and not args.no_build, need_publisher=False)
            if not args.no_build:
                _build_once(settings, demo=demo, publish=False)
            log.info("Preview at http://%s:%d/ (Ctrl+C to stop)", args.host, args.port)
            app = create_app(settings, serve_dir=settings.site_dir)
            uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
            return 0

        if args.command == "run":
            settings.validate(need_plex=True, need_publisher=True)
            log.info(
                "Plexboxd starting: publisher=%s, webhook %s on port %d",
                settings.publisher,
                "enabled" if settings.webhook_enabled else "disabled",
                settings.webhook_port,
            )
            if settings.webhook_enabled and not settings.webhook_secret:
                log.warning("WEBHOOK_SECRET is empty: anything that can reach the port can trigger rebuilds")
            app = create_app(
                settings, lambda: _build_once(settings, demo=False, publish=True)
            )
            uvicorn.run(app, host="0.0.0.0", port=settings.webhook_port, log_level="warning")
            return 0
    except ConfigError as exc:
        log.error("%s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001
        log.error("Failed: %s", exc)
        log.debug("Detail", exc_info=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
