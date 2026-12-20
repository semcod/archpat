"""Tests for optional ArchPat ApiFit CLI preview profile and offline wheel contract."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from archpat import apifit_ask

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ENDPOINTS = {
    "archpat.version",
    "archpat.schema",
    "archpat.validate",
    "archpat.coverage",
    "archpat.view",
    "archpat.diff",
    "archpat.impact",
}
FORBIDDEN_TOKENS = {
    "synthesize",
    "normalize",
    "serve",
    "mcp",
    "migrate",
    "probe",
    "delta",
    "--out",
    "--overwrite",
}


def test_registry_exposes_only_read_only_cli_endpoints() -> None:
    doc = apifit_ask.registry()
    assert doc["schema"] == "wellmanifest.api-registry/v1"
    endpoints = doc["endpoints"]
    assert {ep["id"] for ep in endpoints} == EXPECTED_ENDPOINTS
    for ep in endpoints:
        assert ep["service"] == "archpat"
        assert ep["protocol"] == "cli"
        assert ep["readOnly"] is True
        assert ep["effects"] == ["read"]
        assert ep["requiresConfirmation"] is False
        assert ep["cli"]["binary"] == "archpat"
        template_tokens = set(ep["cli"]["commandTemplate"].split())
        assert not (template_tokens & FORBIDDEN_TOKENS)


def test_apifit_requirements_pins_private_wheel_offline() -> None:
    req = (REPO_ROOT / "tests" / "apifit" / "requirements.txt").read_text(encoding="utf-8")
    lines = [line.strip() for line in req.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert "--no-index" in lines
    assert "apifit==0.4.1" in lines


def test_missing_apifit_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def _missing(_name: str):
        raise ModuleNotFoundError("No module named 'apifit.ask'", name="apifit.ask")

    monkeypatch.setattr(apifit_ask, "import_module", _missing)
    with pytest.raises(ValueError, match="tests/apifit/requirements\\.txt"):
        apifit_ask.preview("show archpat version")
    assert apifit_ask.main(["show archpat version"]) == 2
    assert "tests/apifit/requirements.txt" in capsys.readouterr().err


@pytest.mark.parametrize(
    "fake_result",
    [
        {"schema": "apifit/ask/v1", "operation": "archpat.version", "argv": ["archpat", "--version"], "executed": True},
        {"schema": "apifit/ask/v2", "operation": "archpat.version", "argv": ["archpat", "--version"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.synthesize", "argv": ["archpat", "synthesize", "s.json"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.normalize", "argv": ["archpat", "normalize", "note.md", "--out", "s.json"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.serve", "argv": ["archpat", "serve"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.mcp", "argv": ["archpat", "mcp"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.validate", "argv": ["archpat", "validate", "m.json", "--out", "x.json"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.validate", "argv": ["archpat", "validate", "../secret.json"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.validate", "argv": ["archpat", "validate", "--out"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.schema", "argv": ["archpat", "schema", "evil"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.view", "argv": ["archpat", "view", "m.json", "--layer", "secrets"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.impact", "argv": ["archpat", "impact", "m.json", "--bad"], "executed": False},
        {"schema": "apifit/ask/v1", "operation": "archpat.version", "argv": ["rm", "-rf", "/"], "executed": False},
    ],
)
def test_preview_rejects_tampered_results(monkeypatch: pytest.MonkeyPatch, fake_result: dict) -> None:
    monkeypatch.setattr(apifit_ask, "_load_apifit_ask", lambda: SimpleNamespace(ask=lambda prompt, reg: fake_result))
    with pytest.raises(ValueError, match="Invalid ApiFit query preview"):
        apifit_ask.preview("show archpat version")


def test_live_apifit_preview_round_trip(capsys: pytest.CaptureFixture[str]) -> None:
    pytest.importorskip("apifit.ask")
    from apifit.mapping import Incompatible

    cases = [
        ("show archpat version", "archpat.version", ["archpat", "--version"]),
        ("pokaż wersję archpat", "archpat.version", ["archpat", "--version"]),
        ("show archpat schema ir-v2", "archpat.schema", ["archpat", "schema", "ir-v2"]),
        ("pokaż schemat archpat graph", "archpat.schema", ["archpat", "schema", "graph"]),
        ("validate archpat graph model.json", "archpat.validate", ["archpat", "validate", "model.json"]),
        ("sprawdź graf archpat model.json", "archpat.validate", ["archpat", "validate", "model.json"]),
        ("show archpat coverage model.json", "archpat.coverage", ["archpat", "coverage", "model.json"]),
        ("pokaż pokrycie archpat model.json", "archpat.coverage", ["archpat", "coverage", "model.json"]),
        ("show archpat view model.json layer domain", "archpat.view", ["archpat", "view", "model.json", "--layer", "domain"]),
        (
            "pokaż widok archpat model.json warstwa deployment",
            "archpat.view",
            ["archpat", "view", "model.json", "--layer", "deployment"],
        ),
        ("diff archpat graphs old.json new.json", "archpat.diff", ["archpat", "diff", "old.json", "new.json"]),
        ("porównaj grafy archpat old.json new.json", "archpat.diff", ["archpat", "diff", "old.json", "new.json"]),
        ("check archpat impact model.json node orders-api", "archpat.impact", ["archpat", "impact", "model.json", "orders-api"]),
        ("sprawdź wpływ archpat model.json węzeł orders-api", "archpat.impact", ["archpat", "impact", "model.json", "orders-api"]),
    ]
    for prompt, expected_op, expected_argv in cases:
        out = apifit_ask.preview(prompt)
        assert out == {
            "schema": "archpat.ask/v1",
            "operation": expected_op,
            "argv": expected_argv,
            "executed": False,
        }

    with pytest.raises(Incompatible):
        apifit_ask.preview("archpat synthesize story.json")

    assert apifit_ask.main(["show archpat version"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["operation"] == "archpat.version"
    assert payload["executed"] is False
