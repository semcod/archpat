"""ARP-007: Temporal planning and read-only autodo receipt adapters (URT / uritime / autodo)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from .ir_v2 import (
    SHA256_RE,
    URT_TEMPORAL_REF_RE,
    ArchitectureIRv2,
    NodeV2,
    ProvenanceRecord,
    UritimeBinding,
)
from .models import Finding, Model


class UrtResolution(Model):
    operation_id: str = Field(min_length=1, max_length=128)
    phrase: str = Field(min_length=1, max_length=2000)
    anchor: str | None = None
    timezone: str = "Europe/Warsaw"
    temporal_ref: str | None = None
    resolution_status: Literal["resolved", "unresolved", "ambiguous"] = "unresolved"
    resolved_at: datetime | None = None
    deadline_at: datetime | None = None
    after_operation_id: str | None = None

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Invalid IANA timezone: {value!r}") from exc
        return value

    @field_validator("temporal_ref")
    @classmethod
    def check_temporal_ref(cls, value: str | None) -> str | None:
        if value is not None and not URT_TEMPORAL_REF_RE.fullmatch(value):
            raise ValueError("temporal_ref must match urt:v1:... or urn:uuid:...")
        return value


class UritimePlanStep(Model):
    order_index: int = Field(ge=0)
    operation_id: str
    phrase: str
    anchor: str | None = None
    timezone: str
    temporal_ref: str | None = None
    resolution_status: Literal["resolved", "unresolved", "ambiguous"]
    after_operation_id: str | None = None
    resolved_at: datetime | None = None
    deadline_at: datetime | None = None


class UritimePlanResult(Model):
    schema_version: Literal["archpat.uritime-plan/v1"] = "archpat.uritime-plan/v1"
    story_id: str
    ordered_steps: list[UritimePlanStep] = Field(default_factory=list)
    diagnostics: list[Finding] = Field(default_factory=list)
    valid: bool
    execution_ready: Literal[False] = False


class AutodoReceipt(Model):
    schema_version: Literal["autodo.receipt/v1"] = "autodo.receipt/v1"
    run_id: str = Field(min_length=1, max_length=128)
    attempt_id: str = Field(min_length=1, max_length=128)
    operation_id: str = Field(min_length=1, max_length=128)
    node_id: str = Field(min_length=1, max_length=128)
    poa_uri: str = Field(min_length=1, max_length=256)
    status: Literal["succeeded", "failed", "timed_out", "cancelled"]
    temporal_ref: str | None = None
    phrase: str | None = None
    anchor: str | None = None
    timezone: str | None = None
    resolution_status: Literal["resolved", "unresolved", "ambiguous"] = "resolved"
    observed_at: datetime | None = None
    receipt_sha256: str | None = None

    @field_validator("receipt_sha256")
    @classmethod
    def check_receipt_sha(cls, value: str | None) -> str | None:
        if value is not None and not SHA256_RE.fullmatch(value):
            raise ValueError("receipt_sha256 must be a 64-char lowercase hex digest")
        return value


def _topo_sort_operations(op_ids: list[str], deps: dict[str, str | None]) -> tuple[list[str], list[str]]:
    in_deg = {oid: 0 for oid in op_ids}
    children: dict[str, list[str]] = {oid: [] for oid in op_ids}
    missing_deps: list[str] = []
    for oid in op_ids:
        dep = deps.get(oid)
        if not dep:
            continue
        if dep not in in_deg:
            missing_deps.append(f"{oid}->{dep}")
            continue
        in_deg[oid] += 1
        children[dep].append(oid)
    queue = sorted(oid for oid, d in in_deg.items() if d == 0)
    ordered: list[str] = []
    while queue:
        cur = queue.pop(0)
        ordered.append(cur)
        for nxt in sorted(children[cur]):
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                queue.append(nxt)
        queue.sort()
    if len(ordered) != len(op_ids):
        remaining = [oid for oid in op_ids if oid not in ordered]
        return ordered + remaining, [*missing_deps, f"cycle:{','.join(sorted(remaining))}"]
    return ordered, missing_deps


def build_uritime_plan(
    ir: ArchitectureIRv2,
    resolutions: list[UrtResolution] | None = None,
) -> UritimePlanResult:
    """Build an ordered uritime plan from ArchitectureIRv2 while keeping phrase, anchor, timezone, and gaps."""
    res_map = {item.operation_id: item for item in (resolutions or [])}
    temporal_ops = [op for op in ir.story.operations if op.temporal is not None or op.id in res_map]
    op_ids = [op.id for op in temporal_ops]
    deps = {op.id: (res_map[op.id].after_operation_id if op.id in res_map else None) for op in temporal_ops}
    ordered_ids, topo_errors = _topo_sort_operations(op_ids, deps)

    diagnostics: list[Finding] = []
    for err in topo_errors:
        diagnostics.append(
            Finding(severity="error", code="TEMPORAL_DEPENDENCY_INVALID", subject=err, message=f"Invalid temporal dependency: {err}")
        )

    op_lookup = {op.id: op for op in temporal_ops}
    steps: list[UritimePlanStep] = []
    for idx, oid in enumerate(ordered_ids):
        op = op_lookup[oid]
        res = res_map.get(oid)
        phrase = res.phrase if res is not None else (op.temporal.text if op.temporal else oid)
        timezone = res.timezone if res is not None else (op.temporal.timezone if op.temporal else "Europe/Warsaw")
        status = res.resolution_status if res is not None else (op.temporal.resolution_status if op.temporal else "unresolved")
        anchor = res.anchor if res is not None else None
        tref = res.temporal_ref if res is not None else None
        resolved_at = res.resolved_at if res is not None else None
        deadline_at = res.deadline_at if res is not None else None
        after_id = res.after_operation_id if res is not None else None

        if status != "resolved":
            diagnostics.append(
                Finding(
                    severity="warning",
                    code="TEMPORAL_UNRESOLVED",
                    subject=oid,
                    message=f"Operation '{oid}' temporal declaration '{phrase}' has status={status}.",
                )
            )
        if resolved_at and deadline_at and resolved_at > deadline_at:
            diagnostics.append(
                Finding(
                    severity="error",
                    code="TEMPORAL_DEADLINE_VIOLATION",
                    subject=oid,
                    message=f"Resolved start time ({resolved_at.isoformat()}) exceeds deadline ({deadline_at.isoformat()}).",
                )
            )
        if after_id and after_id in res_map:
            prev_res = res_map[after_id]
            if prev_res.resolved_at and resolved_at and resolved_at < prev_res.resolved_at:
                diagnostics.append(
                    Finding(
                        severity="error",
                        code="TEMPORAL_ORDER_CONFLICT",
                        subject=f"{after_id}->{oid}",
                        message=f"Operation '{oid}' resolved before dependency '{after_id}'.",
                    )
                )

        steps.append(
            UritimePlanStep(
                order_index=idx,
                operation_id=oid,
                phrase=phrase,
                anchor=anchor,
                timezone=timezone,
                temporal_ref=tref,
                resolution_status=status,
                after_operation_id=after_id,
                resolved_at=resolved_at,
                deadline_at=deadline_at,
            )
        )

    valid = not any(item.severity == "error" for item in diagnostics)
    return UritimePlanResult(story_id=ir.story.id, ordered_steps=steps, diagnostics=diagnostics, valid=valid)


def bind_autodo_receipt(ir: ArchitectureIRv2, receipt: AutodoReceipt) -> ArchitectureIRv2:
    """Attach a recorded autodo execution receipt onto its target node without mutating historical facts."""
    updated = ir.model_copy(deep=True)
    matched: NodeV2 | None = None
    for item in updated.nodes:
        if item.node.id == receipt.node_id:
            matched = item
            break
    if matched is None:
        raise ValueError(f"Unknown target node_id in autodo receipt: {receipt.node_id!r}")

    matched.profiles.uritime = UritimeBinding(
        poa_uri=receipt.poa_uri,
        temporal_ref=receipt.temporal_ref,
        owner="autodo",
        contract_schema="ur.command-envelope/v1",
    )
    matched.node.process_uri = receipt.poa_uri
    matched.node.properties.setdefault("autodo_attempts", []).append(
        {
            "run_id": receipt.run_id,
            "attempt_id": receipt.attempt_id,
            "operation_id": receipt.operation_id,
            "status": receipt.status,
            "temporal_ref": receipt.temporal_ref,
            "phrase": receipt.phrase,
            "anchor": receipt.anchor,
            "timezone": receipt.timezone,
            "resolution_status": receipt.resolution_status,
            "observed_at": receipt.observed_at.isoformat() if receipt.observed_at else None,
        }
    )
    matched.provenance.append(
        ProvenanceRecord(
            source_kind="runtime_observation",
            producer=f"autodo:{receipt.run_id}:{receipt.attempt_id}",
            evidence_level="integration_verified" if receipt.status == "succeeded" else "contract_verified",
            content_sha256=receipt.receipt_sha256,
            note=f"Attempt status={receipt.status} op={receipt.operation_id}",
        )
    )
    return updated


def replay_autodo_receipts(plan: UritimePlanResult, receipts: list[AutodoReceipt]) -> dict[str, object]:
    """Pure, side-effect-free replay reconstructing step outcomes against a uritime plan."""
    by_op: dict[str, list[AutodoReceipt]] = {}
    for rec in receipts:
        by_op.setdefault(rec.operation_id, []).append(rec)

    history: list[dict[str, object]] = []
    for step in plan.ordered_steps:
        attempts = by_op.get(step.operation_id, [])
        last_status = attempts[-1].status if attempts else "not_executed"
        history.append(
            {
                "order_index": step.order_index,
                "operation_id": step.operation_id,
                "phrase": step.phrase,
                "anchor": step.anchor,
                "timezone": step.timezone,
                "resolution_status": step.resolution_status,
                "attempt_count": len(attempts),
                "final_status": last_status,
                "attempt_ids": [a.attempt_id for a in attempts],
            }
        )
    return {
        "schema_version": "archpat.autodo-replay/v1",
        "story_id": plan.story_id,
        "replay_only": True,
        "effects_triggered": 0,
        "plan_valid": plan.valid,
        "steps": history,
    }
