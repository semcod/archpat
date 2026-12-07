"""ARP-012 & ARP-013: Cycle-free migration DAG and Forge candidate qualification dossier."""

from __future__ import annotations

from typing import Literal

import networkx as nx
from pydantic import Field

from .models import Finding, Model
from .synthesis import fingerprint

MigrationPhase = Literal["expand", "compat_adapter", "migrate_projection", "contract_retire"]
MigrationStrategy = Literal["strangler", "expand_contract"]
FailureKind = Literal["none", "infrastructure", "implementation"]
IntegrationStatus = Literal[
    "confirmed",
    "unconfirmed_missing_evidence",
    "blocked_stale_snapshot",
    "blocked_infrastructure",
    "failed_implementation",
]


class ExistingTicketBinding(Model):
    """Existing repository/Planfile ticket reused rather than unconditionally re-allocated."""

    ticket_id: str = Field(min_length=1)
    workstream: str = Field(min_length=1)
    paths: list[str] = Field(default_factory=list)
    contracts: list[str] = Field(default_factory=list)


class MigrationTaskSpec(Model):
    """One declarative strangler / expand-contract migration step."""

    task_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    phase: MigrationPhase
    depends_on: list[str] = Field(default_factory=list)
    allowed_paths: list[str] = Field(default_factory=list)
    preconditions: list[str] = Field(default_factory=list)
    contracts: list[str] = Field(default_factory=list)
    expected_evidence: list[str] = Field(default_factory=list)
    backward_compatible_contract: str | None = None
    explicit_ticket_id: str | None = None


class PlannedMigrationTask(Model):
    """Resolved task node inside a non-executing migration DAG plan."""

    task_id: str
    title: str
    phase: MigrationPhase
    depends_on: list[str]
    allowed_paths: list[str]
    preconditions: list[str]
    contracts: list[str]
    expected_evidence: list[str]
    bound_ticket_id: str | None = None
    reused_existing_ticket: bool = False


class MigrationDagPlan(Model):
    """Validated strangler / expand-contract work DAG (planning only; never executes tasks)."""

    strategy: MigrationStrategy
    valid: bool
    executed: bool = False
    topological_order: list[str] = Field(default_factory=list)
    tasks: list[PlannedMigrationTask] = Field(default_factory=list)
    diagnostics: list[Finding] = Field(default_factory=list)


def _match_existing_ticket(
    spec: MigrationTaskSpec,
    existing_tickets: list[ExistingTicketBinding],
) -> tuple[str | None, bool]:
    if spec.explicit_ticket_id:
        return spec.explicit_ticket_id, True
    spec_paths = set(spec.allowed_paths)
    spec_contracts = set(spec.contracts)
    best: ExistingTicketBinding | None = None
    best_overlap = 0
    for ticket in existing_tickets:
        overlap = len(spec_paths & set(ticket.paths)) + len(spec_contracts & set(ticket.contracts))
        if overlap > best_overlap:
            best = ticket
            best_overlap = overlap
    if best is not None:
        return best.ticket_id, True
    return None, False


def build_migration_dag(
    tasks: list[MigrationTaskSpec],
    *,
    existing_tickets: list[ExistingTicketBinding] | None = None,
    strategy: MigrationStrategy = "strangler",
) -> MigrationDagPlan:
    """Validate and order a migration DAG without triggering execution or duplicating tickets."""
    diagnostics: list[Finding] = []
    by_id = {task.task_id: task for task in tasks}
    if len(by_id) != len(tasks):
        diagnostics.append(
            Finding(code="MIGRATION_DUPLICATE_TASK", subject="migration_dag", message="Task IDs in migration plan must be unique.", severity="error")
        )

    graph = nx.DiGraph()
    for task in tasks:
        graph.add_node(task.task_id)
    for task in tasks:
        for dep in task.depends_on:
            if dep not in by_id:
                diagnostics.append(
                    Finding(
                        code="MIGRATION_UNKNOWN_DEP",
                        subject=task.task_id,
                        message=f"Task {task.task_id!r} depends on missing task {dep!r}.",
                        severity="error",
                    )
                )
            else:
                graph.add_edge(dep, task.task_id)

    acyclic = nx.is_directed_acyclic_graph(graph)
    if not acyclic:
        diagnostics.append(
            Finding(
                code="MIGRATION_CYCLE_DETECTED",
                subject="migration_dag",
                message="Migration dependency graph contains a cycle and cannot be scheduled.",
                severity="error",
            )
        )

    topo_order = list(nx.topological_sort(graph)) if acyclic and not any(f.code == "MIGRATION_UNKNOWN_DEP" for f in diagnostics) else []

    # Verify strangler / expand-contract backward-compatibility invariant:
    # A `contract_retire` step for contract C must depend (transitively) on `compat_adapter` or `expand` for C.
    compat_providers: dict[str, set[str]] = {}
    for task in tasks:
        if task.phase in {"expand", "compat_adapter"}:
            for contract_id in set(task.contracts) | ({task.backward_compatible_contract} if task.backward_compatible_contract else set()):
                compat_providers.setdefault(contract_id, set()).add(task.task_id)

    for task in tasks:
        if task.phase == "contract_retire":
            retired_contracts = set(task.contracts) | ({task.backward_compatible_contract} if task.backward_compatible_contract else set())
            if not retired_contracts:
                diagnostics.append(
                    Finding(
                        code="MIGRATION_BACKWARD_COMPAT_BYPASS",
                        subject=task.task_id,
                        message="Retire task must reference the backward-compatible contract or adapter it supersedes.",
                        severity="error",
                    )
                )
            ancestors = nx.ancestors(graph, task.task_id) if task.task_id in graph and acyclic else set()
            for contract_id in retired_contracts:
                providers = compat_providers.get(contract_id, set())
                if not providers or not (providers & ancestors):
                    diagnostics.append(
                        Finding(
                            code="MIGRATION_BACKWARD_COMPAT_BYPASS",
                            subject=task.task_id,
                            message=(
                                f"Retire step {task.task_id!r} drops contract {contract_id!r} without a preceding "
                                "expand/compat_adapter dependency."
                            ),
                            severity="error",
                        )
                    )

    bindings = existing_tickets or []
    planned: list[PlannedMigrationTask] = []
    ordered_ids = topo_order if topo_order else [task.task_id for task in tasks]
    seen_planned: set[str] = set()
    for tid in ordered_ids:
        if tid in seen_planned or tid not in by_id:
            continue
        seen_planned.add(tid)
        spec = by_id[tid]
        matched_ticket, reused = _match_existing_ticket(spec, bindings)
        planned.append(
            PlannedMigrationTask(
                task_id=spec.task_id,
                title=spec.title,
                phase=spec.phase,
                depends_on=list(spec.depends_on),
                allowed_paths=list(spec.allowed_paths),
                preconditions=list(spec.preconditions),
                contracts=list(spec.contracts),
                expected_evidence=list(spec.expected_evidence),
                bound_ticket_id=matched_ticket,
                reused_existing_ticket=reused,
            )
        )

    valid = len(diagnostics) == 0
    return MigrationDagPlan(
        strategy=strategy,
        valid=valid,
        executed=False,
        topological_order=topo_order,
        tasks=planned,
        diagnostics=diagnostics,
    )


class ForgeCandidateInput(Model):
    """Input evidence bundle for ARP-013 Forge candidate qualification."""

    idempotency_key: str = Field(min_length=1)
    repository: str = Field(min_length=1)
    revision: str = Field(min_length=1)
    snapshot_sha256: str = Field(min_length=1)
    expected_snapshot_sha256: str = Field(min_length=1)
    patch_sha256: str = Field(min_length=1)
    architecture_version: str = Field(min_length=1)
    environment_id: str = Field(min_length=1)
    contracts_verified: bool = False
    test_passed: bool = False
    required_receipt_ids: list[str] = Field(default_factory=list)
    present_receipt_ids: list[str] = Field(default_factory=list)
    failure_kind: FailureKind = "none"
    failure_detail: str | None = None


class QualificationDossier(Model):
    """Idempotent candidate qualification dossier binding snapshot, patch, tests, and receipts."""

    idempotency_key: str
    admitted: bool
    integration_status: IntegrationStatus
    deduplicated: bool = False
    execution_count: int = Field(ge=1)
    failure_kind: FailureKind = "none"
    repository: str
    revision: str
    snapshot_sha256: str
    patch_sha256: str
    architecture_version: str
    environment_id: str
    missing_receipt_ids: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    dossier_sha256: str


class ForgeDossierLedger:
    """In-memory idempotency ledger ensuring duplicate submissions never duplicate side effects."""

    def __init__(self) -> None:
        self._records: dict[str, QualificationDossier] = {}
        self.submission_counts: dict[str, int] = {}

    def get(self, key: str) -> QualificationDossier | None:
        return self._records.get(key)

    def record(self, key: str, dossier: QualificationDossier) -> None:
        self._records[key] = dossier


def qualify_forge_candidate(
    candidate: ForgeCandidateInput,
    *,
    ledger: ForgeDossierLedger | None = None,
) -> QualificationDossier:
    """Qualify a Forge candidate dossier strictly separating infra errors, stale snapshots, and test evidence."""
    if ledger is not None:
        prior = ledger.get(candidate.idempotency_key)
        if prior is not None:
            ledger.submission_counts[candidate.idempotency_key] = ledger.submission_counts.get(candidate.idempotency_key, 1) + 1
            return prior.model_copy(update={"deduplicated": True})

    reasons: list[str] = []
    missing_receipts = sorted(set(candidate.required_receipt_ids) - set(candidate.present_receipt_ids))

    if candidate.snapshot_sha256 != candidate.expected_snapshot_sha256:
        status: IntegrationStatus = "blocked_stale_snapshot"
        failure_kind: FailureKind = candidate.failure_kind if candidate.failure_kind != "none" else "none"
        reasons.append(
            f"Stale snapshot {candidate.snapshot_sha256!r} does not match expected {candidate.expected_snapshot_sha256!r}."
        )
        admitted = False
    elif candidate.failure_kind == "infrastructure":
        status = "blocked_infrastructure"
        failure_kind = "infrastructure"
        reasons.append(candidate.failure_detail or "Infrastructure environment blocked verification; implementation status unknown.")
        admitted = False
    elif candidate.failure_kind == "implementation" or not candidate.test_passed:
        status = "failed_implementation"
        failure_kind = "implementation"
        reasons.append(candidate.failure_detail or "Candidate behavioral tests did not pass.")
        admitted = False
    elif not candidate.contracts_verified or missing_receipts:
        status = "unconfirmed_missing_evidence"
        failure_kind = "none"
        if not candidate.contracts_verified:
            reasons.append("Test pass alone cannot confirm integration until contracts are verified.")
        if missing_receipts:
            reasons.append(f"Missing required qualification receipts: {missing_receipts}.")
        admitted = False
    else:
        status = "confirmed"
        failure_kind = "none"
        admitted = True

    base_payload = {
        "idempotency_key": candidate.idempotency_key,
        "admitted": admitted,
        "integration_status": status,
        "failure_kind": failure_kind,
        "repository": candidate.repository,
        "revision": candidate.revision,
        "snapshot_sha256": candidate.snapshot_sha256,
        "patch_sha256": candidate.patch_sha256,
        "architecture_version": candidate.architecture_version,
        "environment_id": candidate.environment_id,
        "missing_receipt_ids": missing_receipts,
        "reasons": reasons,
    }
    dossier = QualificationDossier(
        **base_payload,
        deduplicated=False,
        execution_count=1,
        dossier_sha256=fingerprint(base_payload),
    )
    if ledger is not None:
        ledger.submission_counts[candidate.idempotency_key] = 1
        ledger.record(candidate.idempotency_key, dossier)
    return dossier


__all__ = [
    "ExistingTicketBinding",
    "ForgeCandidateInput",
    "ForgeDossierLedger",
    "MigrationDagPlan",
    "MigrationTaskSpec",
    "PlannedMigrationTask",
    "QualificationDossier",
    "build_migration_dag",
    "qualify_forge_candidate",
]
