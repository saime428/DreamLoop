from __future__ import annotations

import logging
import sys
from types import SimpleNamespace

from typer.testing import CliRunner

from dreamloop.cli import _RedactAccessLogToken, app
from dreamloop.images import save_image_config


def test_cli_help_renders_without_type_errors():
    result = CliRunner().invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "Local-first AI dream journal" in result.output


def test_cli_ai_status_and_use_commands(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    use_result = runner.invoke(app, ["ai", "use", "ollama", "--model", "qwen3:8b"])
    status_result = runner.invoke(app, ["ai", "status"])

    assert use_result.exit_code == 0
    assert status_result.exit_code == 0
    assert "ollama" in status_result.output
    assert "qwen3:8b" in status_result.output


def test_cli_doctor_reports_local_status_without_revealing_secrets(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    runner = CliRunner()

    runner.invoke(app, ["ai", "use", "deepseek"])
    result = runner.invoke(app, ["doctor"])

    assert result.exit_code == 0
    assert "DreamLoop doctor" in result.output
    assert "data_dir:" in result.output
    assert "sqlite:" in result.output
    assert "provider: deepseek" in result.output
    assert "image_provider:" in result.output
    assert "DEEPSEEK_API_KEY is not configured" in result.output
    assert "sk-" not in result.output


def test_cli_demo_adds_sample_data_without_resetting_existing_dreams(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    add_result = runner.invoke(app, ["add", "Do not remove this dream."])
    demo_result = runner.invoke(app, ["demo"])
    list_result = runner.invoke(app, ["list"])

    assert add_result.exit_code == 0
    assert demo_result.exit_code == 0
    assert "Added 3 demo dream" in demo_result.output
    assert list_result.output.count("#") >= 4
    assert "Do not remove this dream." in list_result.output


def test_cli_demo_language_and_if_empty_skip_existing_data(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()

    first = runner.invoke(app, ["demo", "--language", "zh", "--if-empty"])
    second = runner.invoke(app, ["demo", "--language", "zh", "--if-empty"])
    list_result = runner.invoke(app, ["list"])

    assert first.exit_code == 0
    assert "Added 5 demo dream" in first.output
    assert second.exit_code == 0
    assert "Demo skipped" in second.output
    assert list_result.output.count("#") == 5


def test_cli_image_test_reports_provider_status(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    save_image_config(tmp_path, provider="local_card")
    result = CliRunner().invoke(app, ["image", "test"])

    assert result.exit_code == 0
    assert "local visual cards" in result.output


def test_access_log_filter_redacts_token_from_request_line():
    request_line = "/log?lang=en&token=secret-token"
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5100", "GET", request_line, "1.1", 200),
        None,
    )

    assert _RedactAccessLogToken().filter(record) is True
    assert record.args[2] == "/log?lang=en&token=REDACTED"
    assert "secret-token" not in record.getMessage()


def test_access_log_filter_leaves_untokened_records_alone():
    args = ("127.0.0.1:5100", "GET", "/log?lang=en", "1.1", 200)
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None
    )

    assert _RedactAccessLogToken().filter(record) is True
    assert record.args == args


def _launch_web(monkeypatch, argv):
    """Run `dreamloop web` with uvicorn stubbed, returning create_app's kwargs."""
    captured: dict[str, object] = {}

    def record_run(app_factory, **kwargs):
        app_factory()

    def fake_create_app(root=None, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace()

    monkeypatch.setitem(sys.modules, "uvicorn", SimpleNamespace(run=record_run))
    monkeypatch.setattr("dreamloop.web.create_app", fake_create_app)
    result = CliRunner().invoke(app, argv)
    assert result.exit_code == 0, result.output
    return captured, result.output


def test_cli_web_loopback_binds_without_auth(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    kwargs, _ = _launch_web(monkeypatch, ["web"])

    assert kwargs == {"auth_token": None, "allow_unauthenticated_writes": False}


def test_cli_web_enables_token_auth_on_non_loopback_bind(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DREAMLOOP_TOKEN", "pinned-token")
    monkeypatch.delenv("DREAMLOOP_NO_AUTH", raising=False)

    kwargs, output = _launch_web(monkeypatch, ["web", "--host", "0.0.0.0"])

    assert kwargs == {"auth_token": "pinned-token", "allow_unauthenticated_writes": False}
    assert "DREAMLOOP_TOKEN" in output
    assert "?token=pinned-token" in output
    # The pinned token does not come from the file, so do not point users at it.
    assert "web_token" not in output


def test_cli_web_no_auth_flag_opts_out_of_token_and_write_checks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    kwargs, output = _launch_web(monkeypatch, ["web", "--host", "0.0.0.0", "--no-auth"])

    assert kwargs == {"auth_token": None, "allow_unauthenticated_writes": True}
    assert "token auth is disabled" in output
    assert not (tmp_path / ".dreamloop" / "web_token").exists()


def test_cli_web_suggests_alt_port_when_bind_fails(monkeypatch):
    def fail_to_start(*args, **kwargs):
        raise OSError("address already in use")

    monkeypatch.setitem(sys.modules, "uvicorn", SimpleNamespace(run=fail_to_start))

    result = CliRunner().invoke(app, ["web"])

    assert result.exit_code == 1
    assert "Failed to start DreamLoop on 127.0.0.1:8765" in result.output
    assert "dreamloop web --port 18080" in result.output
