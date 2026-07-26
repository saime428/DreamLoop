from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated

import typer

from .analysis import ai_status, dreamloop_dir, save_ai_config, test_provider_connection
from .core import DreamLoop
from .export_markdown import export_markdown
from .images import image_status, save_image_config, test_image_provider_connection

app = typer.Typer(help="Local-first AI dream journal.")
import_app = typer.Typer(help="Import local data.")
weather_app = typer.Typer(help="Sync local context such as weather.")
ai_app = typer.Typer(help="Configure local and optional cloud AI providers.")
image_app = typer.Typer(help="Configure optional dream image generation.")
app.add_typer(import_app, name="import")
app.add_typer(weather_app, name="weather")
app.add_typer(ai_app, name="ai")
app.add_typer(image_app, name="image")


@app.command()
def init() -> None:
    loop = DreamLoop()
    loop.init()
    typer.echo(f"DreamLoop initialized at {loop.data_dir}")


@app.command()
def add(
    content: Annotated[str, typer.Argument(help="Dream text to save.")],
    tag: Annotated[list[str] | None, typer.Option("--tag", "-t")] = None,
    mood: Annotated[str | None, typer.Option("--mood", "-m")] = None,
    dreamed_on: Annotated[str | None, typer.Option("--date", help="Dream date as YYYY-MM-DD.")] = None,
) -> None:
    parsed_date = date.fromisoformat(dreamed_on) if dreamed_on else None
    dream_id = DreamLoop().add_dream(content, tags=tag or [], mood=mood, dreamed_on=parsed_date)
    typer.echo(f"Saved dream #{dream_id} (analysis pending)")


@app.command("list")
def list_dreams() -> None:
    dreams = DreamLoop().list_dreams()
    for dream in dreams:
        tags = ", ".join(dream["tags"]) or "no tags"
        mood = dream["manual_mood"] or "no mood"
        typer.echo(f"#{dream['id']} {dream['dreamed_on']} [{mood}] {tags} - {dream['content']}")


@app.command()
def show(dream_id: int) -> None:
    dream = DreamLoop().get_dream(dream_id)
    typer.echo(json.dumps(dream, ensure_ascii=False, indent=2))


@app.command()
def analyze(pending: Annotated[bool, typer.Option("--pending")] = False) -> None:
    if not pending:
        typer.echo("Use --pending to analyze queued dreams.")
        raise typer.Exit(code=1)
    status = ai_status()
    if not status.ready:
        typer.echo(status.warning or "AI provider is not ready. Keep using DreamLoop as a local journal.")
        return
    analyzed = DreamLoop().analyze_pending()
    typer.echo(f"Analyzed {len(analyzed)} pending dream(s).")


@app.command()
def doctor() -> None:
    loop = DreamLoop()
    loop.init()
    status = ai_status(loop.root)
    typer.echo("DreamLoop doctor")
    typer.echo(f"data_dir: {loop.data_dir}")
    typer.echo(f"sqlite: {'ok' if loop.db_path.exists() else 'missing'}")
    typer.echo(f"provider: {status.provider}")
    typer.echo(f"model: {status.model or 'none'}")
    typer.echo(f"mode: {status.mode}")
    typer.echo(f"base_url: {status.base_url or 'none'}")
    typer.echo(f"ready: {status.ready}")
    typer.echo(f"connection: {test_provider_connection(loop.root)}")
    if status.warning:
        typer.echo(f"warning: {status.warning}")
    image = image_status(loop.root)
    typer.echo(f"image_provider: {image.provider}")
    typer.echo(f"image_model: {image.model or 'none'}")
    typer.echo(f"image_ready: {image.ready}")
    if image.warning:
        typer.echo(f"image_warning: {image.warning}")
    typer.echo("secrets: hidden")


@app.command()
def demo(
    reset: Annotated[
        bool,
        typer.Option("--reset/--no-reset", help="Reset .dreamloop before adding demo dreams."),
    ] = False,
    language: Annotated[str, typer.Option("--language", "-l", help="Demo language: en or zh.")] = "en",
    if_empty: Annotated[bool, typer.Option("--if-empty", help="Only seed demo data when no dreams exist.")] = False,
) -> None:
    loop = DreamLoop()
    if reset and loop.data_dir.exists():
        shutil.rmtree(loop.data_dir)
    if language not in {"en", "zh"}:
        typer.echo("Language must be one of: en, zh.")
        raise typer.Exit(code=1)
    if if_empty and loop.list_dreams():
        typer.echo("Demo skipped because local dreams already exist.")
        return
    created = loop.seed_demo(language=language)
    typer.echo(f"Added {len(created)} demo dream(s): {', '.join(f'#{dream_id}' for dream_id in created)}")
    typer.echo("Run `dreamloop web` and open the Dashboard, Patterns, and Gallery pages.")


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class _RedactAccessLogToken(logging.Filter):
    """Keep ?token=... out of uvicorn's access log, which logs full query strings.

    The web app redirects the token out of the URL after handing it to a cookie,
    but that first request -- and every scripted ?token= call on /api/ -- would
    still be written to the log verbatim.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str) and "token=" in args[2]:
            redacted = re.sub(r"token=[^&\s]*", "token=REDACTED", args[2])
            record.args = (*args[:2], redacted, *args[3:])
        return True


def _load_or_create_web_token() -> str:
    path = dreamloop_dir() / "web_token"
    if path.exists():
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    token = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            delete=False,
        ) as temporary:
            temporary.write(token + "\n")
            temporary_path = Path(temporary.name)
        os.chmod(temporary_path, 0o600)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    return token


@app.command()
def web(
    host: str = "127.0.0.1",
    port: int = 8765,
    no_auth: Annotated[
        bool,
        typer.Option(
            "--no-auth",
            help="Disable token auth on non-loopback binds (DREAMLOOP_NO_AUTH=1 does the same).",
        ),
    ] = False,
) -> None:
    import uvicorn

    from .web import create_app

    # First logging touchpoint in the project: server-side degradation paths
    # in web.py log through logging.getLogger("dreamloop.web").
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("uvicorn.access").addFilter(_RedactAccessLogToken())
    auth_token: str | None = None
    unauthenticated = False
    if host not in LOOPBACK_HOSTS:
        if no_auth or os.environ.get("DREAMLOOP_NO_AUTH") == "1":
            # Without a token there is nothing for a scripted client to present,
            # so header-less API writes stay open in this mode.
            unauthenticated = True
            typer.echo(
                "WARNING: token auth is disabled; anyone who can reach this address can read all dreams."
            )
        else:
            pinned = os.environ.get("DREAMLOOP_TOKEN")
            auth_token = pinned or _load_or_create_web_token()
            source = "DREAMLOOP_TOKEN" if pinned else ".dreamloop/web_token"
            url_host = "<this-machine-address>" if host == "0.0.0.0" else host
            typer.echo(f"Token auth enabled for non-loopback binding (token from {source}).")
            typer.echo(f"Access URL: http://{url_host}:{port}/?token={auth_token}")
    if host == "0.0.0.0":
        typer.echo("WARNING: binding to 0.0.0.0 can expose private dream data on your network.")
    try:
        uvicorn.run(
            lambda: create_app(auth_token=auth_token, allow_unauthenticated_writes=unauthenticated),
            factory=True,
            host=host,
            port=port,
        )
    except OSError as exc:
        typer.echo(f"Failed to start DreamLoop on {host}:{port}: {exc}")
        typer.echo("If this port is blocked or already bound, try:")
        typer.echo("  dreamloop web --port 18080")
        raise typer.Exit(code=1) from exc


@app.command()
def export(
    format: Annotated[
        str,
        typer.Option("--format", "-f", help="Export format: json or markdown."),
    ] = "json",
    language: Annotated[
        str,
        typer.Option("--language", "-l", help="Analysis language for markdown export."),
    ] = "en",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output file for json or directory for markdown."),
    ] = None,
) -> None:
    loop = DreamLoop()
    loop.init()
    export_format = format.strip().lower()
    if export_format == "json":
        out = output or (loop.data_dir / "exports" / f"dreamloop-export-{date.today().isoformat()}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(loop.list_dreams(), ensure_ascii=False, indent=2), encoding="utf-8")
        typer.echo(f"Exported dreams to {out}")
        return
    if export_format == "markdown":
        out_dir = export_markdown(loop, output_dir=output, language=language)
        count = len(loop.list_dreams())
        typer.echo(f"Exported {count} dream(s) to {out_dir}")
        typer.echo(f"Index: {out_dir / '_index.md'}")
        return
    typer.echo("Format must be one of: json, markdown.")
    raise typer.Exit(code=1)


@import_app.command("ics")
def import_ics(path: Path) -> None:
    count = DreamLoop().import_ics(path)
    typer.echo(f"Imported {count} calendar event(s).")


@weather_app.command("sync")
def weather_sync(lat: float, lon: float) -> None:
    count = DreamLoop().sync_weather(lat, lon)
    typer.echo(f"Synced {count} weather day(s).")


@ai_app.command("status")
def ai_status_command() -> None:
    status = ai_status()
    typer.echo(f"provider: {status.provider}")
    typer.echo(f"model: {status.model or 'none'}")
    typer.echo(f"mode: {status.mode}")
    typer.echo(f"base_url: {status.base_url or 'none'}")
    typer.echo(f"ready: {status.ready}")
    if status.warning:
        typer.echo(f"warning: {status.warning}")


@ai_app.command("use")
def ai_use(
    provider: Annotated[str, typer.Argument(help="Provider: ollama, deepseek, openai, custom, or none.")],
    model: Annotated[str | None, typer.Option("--model")] = None,
    base_url: Annotated[str | None, typer.Option("--base-url")] = None,
) -> None:
    if provider not in {"ollama", "deepseek", "openai", "custom", "none"}:
        typer.echo("Provider must be one of: ollama, deepseek, openai, custom, none.")
        raise typer.Exit(code=1)
    path = save_ai_config(provider=provider, model=model, base_url=base_url)
    status = ai_status()
    typer.echo(f"AI provider set to {status.provider} ({status.model or 'no model'}).")
    typer.echo(f"Config saved to {path}")


@ai_app.command("test")
def ai_test() -> None:
    typer.echo(test_provider_connection())


@image_app.command("use")
def image_use(
    provider: str,
    model: Annotated[str | None, typer.Option("--model")] = None,
    base_url: Annotated[str | None, typer.Option("--base-url")] = None,
) -> None:
    save_image_config(provider=provider, model=model, base_url=base_url)
    status = image_status()
    typer.echo(f"Image provider set to {status.provider} ({status.model or 'local card'}).")


@image_app.command("test")
def image_test() -> None:
    typer.echo(test_image_provider_connection())


def main() -> None:
    app()
