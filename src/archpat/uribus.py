"""Opt-in loopback UriBus D1 advisory bridge for synthesized architecture variants.

Strict boundary: local deterministic validation and Pareto ranking in
``archpat.synthesis`` remain authoritative. UriBus/D1 is advisory only
(``advisory_only=True``, ``execution_ready=False``) and fail-open on
transport/service unavailability while failing closed on unsafe non-loopback URLs.
"""

from __future__ import annotations

from http.client import HTTPException
import json
import math
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from .llm import MAX_RESPONSE_BYTES, _NoRedirect, _strict_json
from .models import StorySpec, SynthesisResult
from .synthesis import synthesize

DEFAULT_URIBUS_URL = "http://127.0.0.1:18799"
DEFAULT_URIBUS_PROFILE = "d1:3b"
URIBUS_DECISION_URI = "proc://uribus/decision/d1"
MIN_TIMEOUT_SECONDS = 1.0
MAX_TIMEOUT_SECONDS = 60.0
DEFAULT_TIMEOUT_SECONDS = 25.0
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def uribus_loopback_origin(url: str | None = None) -> str:
    """Validate and normalize a bare loopback HTTP origin for local UriBus REST API."""
    raw = url if url is not None else (os.getenv("ARCHPAT_URIBUS_URL") or os.getenv("URTLOG_API_URL") or DEFAULT_URIBUS_URL)
    if not isinstance(raw, str) or not raw or len(raw) > 512 or any(ord(c) <= 32 for c in raw):
        raise ValueError("UriBus URL must be a bare loopback HTTP origin without whitespace or control chars")
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        raise ValueError("UriBus URL is not a valid HTTP origin") from None
    if (
        parts.scheme != "http"
        or parts.hostname not in LOOPBACK_HOSTS
        or parts.username is not None
        or parts.password is not None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or port == 0
    ):
        raise ValueError("UriBus URL must target an explicit loopback HTTP origin without path, query, or credentials")
    host = "[::1]" if parts.hostname == "::1" else parts.hostname
    return f"http://{host}:{port}" if port is not None else f"http://{host}"


def _validate_advisory_args(profile: str, caller: str, timeout: float) -> tuple[str, str, float]:
    if not isinstance(profile, str) or not profile.strip() or len(profile) > 128 or any(ord(c) < 32 for c in profile):
        raise ValueError("profile must be a valid non-empty string")
    if not isinstance(caller, str) or not caller.strip() or len(caller) > 64 or any(ord(c) < 32 for c in caller):
        raise ValueError("caller must be a valid non-empty string")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout):
        raise ValueError("timeout must be a finite number between 1.0 and 60.0 seconds")
    if not MIN_TIMEOUT_SECONDS <= float(timeout) <= MAX_TIMEOUT_SECONDS:
        raise ValueError("timeout must be between 1.0 and 60.0 seconds")
    return profile.strip(), caller.strip(), float(timeout)


def _post_uribus_json(endpoint: str, payload: dict[str, Any], caller: str, timeout: float) -> dict[str, Any]:
    req = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Urtlog-Principal": caller,
            "X-Urtlog-Roles": "ops,assistant",
        },
        method="POST",
    )
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    try:
        with opener.open(req, timeout=timeout) as resp:
            length = resp.headers.get("Content-Length")
            if length and length.isdigit() and int(length) > MAX_RESPONSE_BYTES:
                raise RuntimeError("UriBus response exceeded the 2 MiB response limit")
            raw = resp.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        code = exc.code
        exc.close()
        raise RuntimeError(f"UriBus call failed with HTTP {code}; response body suppressed") from None
    except (URLError, OSError, TimeoutError, HTTPException, ValueError, UnicodeError):
        raise RuntimeError("UriBus call failed; check the configured loopback endpoint and timeout") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("UriBus response exceeded the 2 MiB response limit")
    try:
        envelope = _strict_json(raw)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise RuntimeError("UriBus response is not valid strict JSON") from None
    if not isinstance(envelope, dict):
        raise RuntimeError("UriBus response must be a JSON object")
    return envelope


def advise_synthesis_via_uribus(
    result: SynthesisResult | dict[str, Any],
    *,
    uribus_url: str | None = None,
    profile: str = DEFAULT_URIBUS_PROFILE,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    caller: str = "archpat",
) -> dict[str, Any]:
    """Request an advisory D1 recommendation over locally feasible SynthesisResult variants."""
    parsed = result if isinstance(result, SynthesisResult) else SynthesisResult.model_validate(result)
    feasible = [cand for cand in parsed.candidates if cand.feasible]
    if not feasible:
        raise ValueError("cannot request UriBus advisory without feasible catalog candidates")
    selected_profile, selected_caller, bounded_timeout = _validate_advisory_args(profile, caller, timeout)
    origin = uribus_loopback_origin(uribus_url)
    feasible_ids = [cand.id for cand in feasible]
    options: dict[str, str] = {
        c.id: (
            f"ram={c.metrics.total_ram_mb_estimate}MB proc={c.metrics.process_count} "
            f"edges={c.metrics.cross_process_edges} score={c.score}"
        )
        for c in feasible
    }
    if len(options) < 2:
        options["NO_MATCH"] = "Abstain when the sole feasible candidate is unsuitable."
    req_payload = {
        "uri": URIBUS_DECISION_URI,
        "actor": selected_caller,
        "arguments": {
            "model": selected_profile,
            "timeout": max(1.0, round(bounded_timeout - 2.0, 2)),
            "state": {
                "deterministic_selected_id": parsed.selected_id,
                "pareto_ids": list(parsed.pareto_ids),
            },
            "questions": [
                {
                    "id": "variant_choice",
                    "type": "choice",
                    "question": "Which feasible CQRS+ES architecture variant best fits the synthesis trade-offs?",
                    "options": options,
                },
                {
                    "id": "fit_score",
                    "type": "score",
                    "question": "Rate fit confidence for the advised variant from 1 (low) to 5 (high).",
                    "options": ["1", "2", "3", "4", "5"],
                },
            ],
        },
    }
    endpoint = f"{origin}/v1/uribus/call"
    envelope = _post_uribus_json(endpoint, req_payload, selected_caller, bounded_timeout)
    if envelope.get("ok") is False:
        raise RuntimeError("UriBus call returned failure status")
    payload = envelope.get("result") if isinstance(envelope.get("result"), dict) else envelope
    if payload.get("status") not in {None, "proposed", "succeeded", "ok"}:
        raise RuntimeError(f"UriBus advisory was rejected or blocked (status={payload.get('status')!r})")

    answers = payload.get("answers") if isinstance(payload.get("answers"), dict) else {}
    probs = payload.get("probabilities") if isinstance(payload.get("probabilities"), dict) else {}
    choice_probs = probs.get("variant_choice") if isinstance(probs.get("variant_choice"), dict) else {}
    advised_variant = answers.get("variant_choice") or payload.get("selected_option")
    if advised_variant not in set(feasible_ids):
        raise RuntimeError("UriBus advisory returned a variant outside the locally validated feasible set")

    raw_conf = choice_probs.get(advised_variant, payload.get("confidence"))
    confidence = float(raw_conf) if isinstance(raw_conf, (int, float)) and not isinstance(raw_conf, bool) and math.isfinite(raw_conf) else None
    return {
        "status": "advised",
        "advisory_only": True,
        "execution_ready": False,
        "semantic_review_required": True,
        "endpoint": endpoint,
        "profile": selected_profile,
        "input_sha256": parsed.input_sha256,
        "feasible_ids": feasible_ids,
        "authoritative_selected_id": parsed.selected_id,
        "advised_variant": advised_variant,
        "agrees_with_deterministic": advised_variant == parsed.selected_id,
        "fit_score": answers.get("fit_score"),
        "confidence": confidence,
        "uribus_plan_event_id": envelope.get("plan_event_id"),
        "uribus_log_event_id": envelope.get("log_event_id"),
        "decision_event_id": payload.get("decision_event_id"),
    }


def synthesize_with_uribus_advisory(
    story: StorySpec | dict[str, Any],
    inventories: list[dict[str, Any]] | None = None,
    *,
    uribus_url: str | None = None,
    profile: str = DEFAULT_URIBUS_PROFILE,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    enable_uribus: bool | None = None,
    caller: str = "archpat",
) -> dict[str, Any]:
    """Run deterministic synthesis, then optionally attach fail-open UriBus D1 advisory output."""
    result = synthesize(story, inventories)
    enabled = enable_uribus if enable_uribus is not None else os.getenv("ARCHPAT_URIBUS_ADVISORY", "").strip().lower() in {"1", "true", "yes"}
    if not enabled:
        advisory: dict[str, Any] = {
            "status": "disabled",
            "advisory_only": True,
            "execution_ready": False,
            "authoritative_selected_id": result.selected_id,
        }
    elif not any(cand.feasible for cand in result.candidates):
        advisory = {
            "status": "skipped_no_feasible",
            "advisory_only": True,
            "execution_ready": False,
            "authoritative_selected_id": None,
        }
    else:
        _validate_advisory_args(profile, caller, timeout)
        uribus_loopback_origin(uribus_url)
        try:
            advisory = advise_synthesis_via_uribus(
                result,
                uribus_url=uribus_url,
                profile=profile,
                timeout=timeout,
                caller=caller,
            )
        except RuntimeError as exc:
            advisory = {
                "status": "unavailable",
                "advisory_only": True,
                "execution_ready": False,
                "authoritative_selected_id": result.selected_id,
                "error": type(exc).__name__,
                "reason": str(exc),
            }
    return {
        "synthesis": result.model_dump(mode="json"),
        "execution_ready": False,
        "uribus_advisory": advisory,
    }
