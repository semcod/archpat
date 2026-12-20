"""Translate bounded read-only requests into inert ArchPat CLI previews."""

from __future__ import annotations

import argparse
from importlib import import_module
import json
import re
import sys
from typing import Any

_INVALID_PREVIEW = "Invalid ApiFit query preview"
_SCHEMA_KINDS = frozenset({"story", "graph", "ir-v2"})
_VIEW_LAYERS = frozenset({"domain", "data_flow", "deployment", "temporal", "implementation"})
_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/@:+-]+$")
_SAFE_NODE_RE = re.compile(r"^[A-Za-z0-9._:/-]+$")


def _endpoint(
    op_id: str,
    title: str,
    template: str,
    pl: list[str],
    en: list[str],
    parameters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": op_id,
        "service": "archpat",
        "title": title,
        "protocol": "cli",
        "readOnly": True,
        "effects": ["read"],
        "requiresConfirmation": False,
        "cli": {
            "binary": "archpat",
            "commandTemplate": template,
        },
        "parameters": parameters or [],
        "nlIntents": [
            {"lang": "pl", "phrases": pl},
            {"lang": "en", "phrases": en},
        ],
    }


def registry() -> dict[str, Any]:
    """Expose only read-only CLI endpoints conforming to `wellmanifest.api-registry/v1`."""
    return {
        "schema": "wellmanifest.api-registry/v1",
        "version": "1.0.0",
        "services": [{"id": "archpat", "name": "ArchPat", "protocol": "cli"}],
        "endpoints": [
            _endpoint(
                "archpat.version",
                "version",
                "archpat --version",
                ["pokaż wersję archpat", "wersja archpat"],
                ["show archpat version", "archpat version"],
            ),
            _endpoint(
                "archpat.schema",
                "schema",
                "archpat schema {kind}",
                ["pokaż schemat archpat {kind}", "schemat archpat {kind}"],
                ["show archpat schema {kind}", "archpat schema {kind}"],
                [
                    {
                        "name": "kind",
                        "location": "arg",
                        "type": "string",
                        "required": True,
                        "enum": ["story", "graph", "ir-v2"],
                    },
                ],
            ),
            _endpoint(
                "archpat.validate",
                "validate",
                "archpat validate {graph}",
                ["sprawdź graf archpat {graph}", "waliduj graf archpat {graph}"],
                ["validate archpat graph {graph}", "check archpat graph {graph}"],
                [{"name": "graph", "location": "arg", "type": "string", "required": True}],
            ),
            _endpoint(
                "archpat.coverage",
                "coverage",
                "archpat coverage {graph}",
                ["pokaż pokrycie archpat {graph}", "pokrycie archpat {graph}"],
                ["show archpat coverage {graph}", "archpat coverage {graph}"],
                [{"name": "graph", "location": "arg", "type": "string", "required": True}],
            ),
            _endpoint(
                "archpat.view",
                "view",
                "archpat view {graph} --layer {layer}",
                ["pokaż widok archpat {graph} warstwa {layer}", "widok archpat {graph} warstwa {layer}"],
                ["show archpat view {graph} layer {layer}", "archpat view {graph} layer {layer}"],
                [
                    {"name": "graph", "location": "arg", "type": "string", "required": True},
                    {
                        "name": "layer",
                        "location": "flag",
                        "type": "string",
                        "required": True,
                        "enum": ["domain", "data_flow", "deployment", "temporal", "implementation"],
                    },
                ],
            ),
            _endpoint(
                "archpat.diff",
                "diff",
                "archpat diff {before} {after}",
                ["porównaj grafy archpat {before} {after}"],
                ["diff archpat graphs {before} {after}", "compare archpat graphs {before} {after}"],
                [
                    {"name": "before", "location": "arg", "type": "string", "required": True},
                    {"name": "after", "location": "arg", "type": "string", "required": True},
                ],
            ),
            _endpoint(
                "archpat.impact",
                "impact",
                "archpat impact {graph} {node}",
                ["sprawdź wpływ archpat {graph} węzeł {node}"],
                ["check archpat impact {graph} node {node}", "archpat impact {graph} node {node}"],
                [
                    {"name": "graph", "location": "arg", "type": "string", "required": True},
                    {"name": "node", "location": "arg", "type": "string", "required": True},
                ],
            ),
        ],
    }


def _load_apifit_ask() -> Any:
    """Import optional `apifit.ask`, failing closed when the package is absent."""
    try:
        return import_module("apifit.ask")
    except ModuleNotFoundError as exc:
        if exc.name not in ("apifit", "apifit.ask"):
            raise
        raise ValueError(
            "ask requires the optional ApiFit wheel (tests/apifit/requirements.txt)"
        ) from exc


def _require_path(value: Any) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value.startswith("-")
        or not _SAFE_PATH_RE.fullmatch(value)
        or ".." in value.replace("\\", "/").split("/")
    ):
        raise ValueError(_INVALID_PREVIEW)
    return value


def _require_node(value: Any) -> str:
    if not isinstance(value, str) or not value or value.startswith("-") or not _SAFE_NODE_RE.fullmatch(value):
        raise ValueError(_INVALID_PREVIEW)
    return value


def _require_enum(value: Any, allowed: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(_INVALID_PREVIEW)
    return value


def _validate_view(argv: list[Any]) -> list[str]:
    if len(argv) != 5 or argv[:2] != ["archpat", "view"] or argv[3] != "--layer":
        raise ValueError(_INVALID_PREVIEW)
    return ["archpat", "view", _require_path(argv[2]), "--layer", _require_enum(argv[4], _VIEW_LAYERS)]


def _validate_argv(operation: str, argv: Any) -> list[str]:
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        raise ValueError(_INVALID_PREVIEW)
    if operation == "archpat.version":
        if argv != ["archpat", "--version"]:
            raise ValueError(_INVALID_PREVIEW)
        return list(argv)
    if operation == "archpat.schema":
        if len(argv) != 3 or argv[:2] != ["archpat", "schema"]:
            raise ValueError(_INVALID_PREVIEW)
        return ["archpat", "schema", _require_enum(argv[2], _SCHEMA_KINDS)]
    if operation in ("archpat.validate", "archpat.coverage"):
        sub = operation.split(".", 1)[1]
        if len(argv) != 3 or argv[:2] != ["archpat", sub]:
            raise ValueError(_INVALID_PREVIEW)
        return ["archpat", sub, _require_path(argv[2])]
    if operation == "archpat.view":
        return _validate_view(argv)
    if operation == "archpat.diff":
        if len(argv) != 4 or argv[:2] != ["archpat", "diff"]:
            raise ValueError(_INVALID_PREVIEW)
        return ["archpat", "diff", _require_path(argv[2]), _require_path(argv[3])]
    if operation == "archpat.impact":
        if len(argv) != 4 or argv[:2] != ["archpat", "impact"]:
            raise ValueError(_INVALID_PREVIEW)
        return ["archpat", "impact", _require_path(argv[2]), _require_node(argv[3])]
    raise ValueError(_INVALID_PREVIEW)


def preview(prompt: str) -> dict[str, Any]:
    """Compile a Polish or English read-only request into an inert preview without executing it."""
    api = _load_apifit_ask()
    result = api.ask(prompt, registry())
    if (
        not isinstance(result, dict)
        or result.get("schema") != "apifit/ask/v1"
        or result.get("executed") is not False
    ):
        raise ValueError(_INVALID_PREVIEW)
    operation = result.get("operation")
    if not isinstance(operation, str):
        raise ValueError(_INVALID_PREVIEW)
    argv = _validate_argv(operation, result.get("argv"))
    return {
        "schema": "archpat.ask/v1",
        "operation": operation,
        "argv": argv,
        "executed": False,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint printing a single inert `archpat.ask/v1` JSON preview."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "prompt",
        help="e.g. 'show archpat version' or 'pokaż wersję archpat'",
    )
    try:
        result = preview(parser.parse_args(argv).prompt)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
