"""Tests for English/Spanish language selection and persistence."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from auto_link import i18n
from auto_link.cli import main


def test_catalogs_have_same_keys() -> None:
    assert set(i18n.MESSAGES["en"]) == set(i18n.MESSAGES["es"])


def test_normalize_language() -> None:
    assert i18n.normalize_language("es_ES.UTF-8") == "es"
    assert i18n.normalize_language("Spanish_Spain") == "es"
    assert i18n.normalize_language("en-US") == "en"
    assert i18n.normalize_language("fr_FR") is None
    assert i18n.normalize_language(None) is None


def test_translate_with_placeholders() -> None:
    i18n.set_language("es")
    assert i18n.t("main.found", count=3) == "[+] Encontrados 3 archivo(s) HTML para procesar."
    i18n.set_language("en")
    assert i18n.t("main.found", count=3) == "[+] Found 3 HTML file(s) to process."


def test_resolution_order(monkeypatch) -> None:
    # Env var wins over the saved preference
    i18n.save_language("en")
    monkeypatch.setenv(i18n.ENV_LANG, "es")
    assert i18n.resolve_language() == "es"

    # --lang wins over everything
    assert i18n.resolve_language("en") == "en"

    # Without env var, the saved preference is used
    monkeypatch.delenv(i18n.ENV_LANG)
    i18n.save_language("es")
    assert i18n.resolve_language() == "es"


def test_first_run_prompts_and_saves(monkeypatch) -> None:
    monkeypatch.delenv(i18n.ENV_LANG)
    monkeypatch.setattr(i18n, "is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "2")

    assert i18n.resolve_language(allow_prompt=True) == "es"
    assert i18n.load_saved_language() == "es"

    # Second run: no prompt, saved choice is reused
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("should not prompt again"))
    assert i18n.resolve_language(allow_prompt=True) == "es"


def test_non_interactive_first_run_does_not_prompt_or_save(monkeypatch) -> None:
    monkeypatch.delenv(i18n.ENV_LANG)
    monkeypatch.setattr(i18n, "is_interactive", lambda: False)
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "es")
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("must not prompt"))

    assert i18n.resolve_language(allow_prompt=True) == "es"
    assert not Path(i18n.config_path()).exists()


def test_cli_set_lang_saves_and_keeps_other_keys(capsys) -> None:
    cfg = Path(i18n.config_path())
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(json.dumps({"other": 1}), encoding="utf-8")

    assert main(["--set-lang", "es"]) == 0
    assert "Idioma establecido" in capsys.readouterr().out
    assert json.loads(cfg.read_text(encoding="utf-8")) == {"other": 1, "language": "es"}


def test_cli_lang_flag_translates_output(tmp_path: Path, local_server, capsys) -> None:
    html = tmp_path / "page.html"
    html.write_text(f'<a href="{local_server.base_url}/broken">x</a>', encoding="utf-8")

    with pytest.raises(SystemExit):
        main([str(html), "--check", "--retries", "0", "--lang", "es"])
    out = capsys.readouterr().out
    assert "Analizando:" in out
    assert "ROTO" in out
    assert not Path(i18n.config_path()).exists()  # --lang is one-off, not saved


def test_spanish_markdown_report(tmp_path: Path, local_server) -> None:
    html = tmp_path / "page.html"
    html.write_text(f'<a href="{local_server.base_url}/broken">x</a>', encoding="utf-8")
    report = tmp_path / "informe.md"

    with pytest.raises(SystemExit):
        main([str(html), "--check", "--retries", "0", "-q", "--lang", "es", "--report", str(report)])
    text = report.read_text(encoding="utf-8")
    assert "# Informe de auditoría de auto_link" in text
    assert "## Problemas" in text


def test_spanish_survey_accepts_s_as_yes(monkeypatch, capsys) -> None:
    from auto_link import cli

    i18n.set_language("es")
    monkeypatch.setattr("builtins.input", lambda _: "s")
    cli.satisfaction_survey()
    assert "¡Gracias por usar auto_link!" in capsys.readouterr().out


def test_after_update_asks_only_once(tmp_path: Path, local_server, monkeypatch) -> None:
    """A user upgrading from 2.0.0 has no saved language: ask on the first run only."""
    monkeypatch.delenv(i18n.ENV_LANG)
    monkeypatch.setattr(i18n, "is_interactive", lambda: True)
    html = tmp_path / "ok.html"
    html.write_text(f'<a href="{local_server.base_url}/ok">ok</a>', encoding="utf-8")

    calls = []

    def fake_input(prompt: str) -> str:
        calls.append(prompt)
        return "2"

    monkeypatch.setattr("builtins.input", fake_input)
    for _ in range(3):
        assert main([str(html), "--check", "--retries", "0", "-q"]) == 0
    assert len(calls) == 1
    assert i18n.load_saved_language() == "es"


def test_cancelled_prompt_still_saved(monkeypatch) -> None:
    """Pressing Ctrl+C / Enter at the chooser keeps the suggested language and never asks again."""
    monkeypatch.delenv(i18n.ENV_LANG)
    monkeypatch.setattr(i18n, "is_interactive", lambda: True)
    monkeypatch.setattr(i18n, "detect_system_language", lambda: "en")

    def cancel(_):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", cancel)
    assert i18n.resolve_language(allow_prompt=True) == "en"
    assert i18n.load_saved_language() == "en"
