"""Integration and regression tests for Etap 4-6 (ARP-010..ARP-015)."""

from __future__ import annotations

import unittest

from archpat import (
    CalibratedVariantInput,
    CalibrationObservation,
    ExistingTicketBinding,
    ForgeCandidateInput,
    ForgeDossierLedger,
    ForgeSnapshotFile,
    ForgeSnapshotRecord,
    HardConstraintSpec,
    MetricMeasurement,
    MigrationTaskSpec,
    PreferenceWeights,
    StorySpec,
    build_migration_dag,
    evaluate_fitness_catalog,
    evaluate_pareto_and_sensitivity,
    measure_change_calibration,
    qualify_forge_candidate,
    run_pc_vertical_scenario,
)
from archpat.models import ArchitectureGraph, Constraints, Edge, Node, OperationSpec


def _small_brokerless_story() -> StorySpec:
    return StorySpec(
        id="story.brokerless",
        title="Small local brokerless evaluation model",
        actor="operator",
        goal="Direct single-process event store + projector without external broker.",
        acceptance_criteria=["Event store append and projection remain valid without outbox/broker."],
        constraints=Constraints(
            interfaces=["shell"],
            required_patterns=["cqrs", "event_sourcing"],
        ),
        operations=[
            OperationSpec(
                id="op.cmd",
                name="RecordItem",
                kind="command",
                aggregate="item",
                capability="item_write",
                input_urns=["urn:schema:item-cmd:v1"],
            ),
            OperationSpec(
                id="op.qry",
                name="ReadItem",
                kind="query",
                aggregate="item",
                capability="item_read",
                output_urns=["urn:schema:item-view:v1"],
            ),
        ],
    )


def _valid_brokerless_graph() -> ArchitectureGraph:
    story = _small_brokerless_story()
    common = {"owner": "story_application", "process_group": "application", "story_ids": [story.id]}
    nodes = [
        Node(id="actor", label="Operator", role="actor", capability="user", deployment="external", **common),
        Node(id="adapter.shell", label="Shell", role="adapter", capability="operation_descriptor", interface="shell", **common),
        Node(id="cmd", label="Cmd", role="command_handler", capability="item_write", operation_id="op.cmd", aggregate_id="item", properties={"idempotency_key": True, "expected_version": True}, **common),
        Node(id="qry", label="Qry", role="query_handler", capability="item_read", operation_id="op.qry", aggregate_id="item", properties={"read_only": True}, **common),
        Node(id="agg", label="ItemAgg", role="aggregate", capability="aggregate_ownership", aggregate_id="item", **common),
        Node(id="es", label="Events", role="event_store", capability="event_store", properties={"append_only": True, "logical_store": "db"}, **common),
        Node(id="proj", label="Projector", role="projector", capability="projection", properties={"replay_side_effect_free": True, "checkpoint_and_dedup": True}, **common),
        Node(id="rm", label="ReadModel", role="read_model", capability="projection", **common),
    ]
    edges = [
        Edge(id="ea1", source="actor", target="adapter.shell", kind="invoke", interface="shell"),
        Edge(id="ea2", source="adapter.shell", target="cmd", kind="command", operation_id="op.cmd", interface="shell", data_urns=["urn:schema:item-cmd:v1"]),
        Edge(id="ea3", source="adapter.shell", target="qry", kind="query", operation_id="op.qry", interface="shell", data_urns=["urn:schema:item-view:v1"]),
        Edge(id="e1", source="cmd", target="agg", kind="command", operation_id="op.cmd", data_urns=["urn:schema:item-cmd:v1"]),
        Edge(id="e2", source="agg", target="es", kind="write", effect="write", interface="sql", transaction_group="tx1", data_urns=["urn:schema:item-event:v1"]),
        Edge(id="e3", source="es", target="proj", kind="event", interface="in_process", data_urns=["urn:schema:item-event:v1"]),
        Edge(id="e4", source="proj", target="rm", kind="write", effect="write", interface="sql", data_urns=["urn:schema:item-view:v1"]),
        Edge(id="e5", source="qry", target="rm", kind="read", effect="read", interface="sql", operation_id="op.qry", data_urns=["urn:schema:item-view:v1"]),
    ]
    return ArchitectureGraph(id="g.brokerless", variant="modular_monolith", story=story, patterns=["cqrs", "event_sourcing"], nodes=nodes, edges=edges)


class TestEtap4To6Roadmap(unittest.TestCase):
    def test_arp010_fitness_catalog_diagnostics_and_brokerless_validity(self) -> None:
        clean_graph = _valid_brokerless_graph()
        clean_report = evaluate_fitness_catalog(
            clean_graph,
            known_contracts={"urn:schema:item-cmd:v1", "urn:schema:item-event:v1", "urn:schema:item-view:v1"},
            require_contract_refs=True,
        )
        self.assertTrue(clean_report.acceptable)
        self.assertTrue(clean_report.brokerless_model)
        self.assertEqual([f for f in clean_report.findings if f.severity == "error"], [])

        # Inject query->mutation, dual aggregate owner, missing contract, and sourceless projection
        broken = clean_graph.model_copy(deep=True)
        broken.nodes.append(
            Node(id="agg2", label="SecondOwner", role="aggregate", capability="aggregate_ownership", aggregate_id="item", owner="story_application", process_group="application", story_ids=[broken.story.id])
        )
        broken.nodes.append(
            Node(id="orphan_rm", label="OrphanView", role="read_model", capability="projection", owner="story_application", process_group="application", story_ids=[broken.story.id])
        )
        broken.edges.append(
            Edge(id="e_bad_qry", source="qry", target="agg", kind="command", effect="write", data_urns=["urn:missing:contract"])
        )
        broken_report = evaluate_fitness_catalog(
            broken,
            known_contracts={"urn:schema:item-cmd:v1", "urn:schema:item-event:v1", "urn:schema:item-view:v1"},
        )
        self.assertFalse(broken_report.acceptable)
        codes = {f.code for f in broken_report.findings}
        self.assertIn("FIT-CQRS-001", codes)
        self.assertIn("FIT-CQRS-002", codes)
        self.assertIn("FIT-CQRS-004", codes)
        self.assertIn("FIT-CQRS-007", codes)

    def test_arp011_pareto_hard_constraints_weight_sensitivity_and_provenance(self) -> None:
        candidates = [
            CalibratedVariantInput(
                variant_id="violating_fast",
                ram_mb=MetricMeasurement(value=8192.0, basis="estimated", source="model_prior", unit="MB"),
                latency_ms=MetricMeasurement(value=2.0, basis="measured", source="bench", unit="ms"),
                cost=MetricMeasurement(value=0.1, basis="assumed", source="prior", unit="rel"),
                process_count=1,
                fitness_ok=True,
            ),
            CalibratedVariantInput(
                variant_id="modular_monolith",
                ram_mb=MetricMeasurement(value=320.0, basis="measured", source="pc_run", unit="MB"),
                latency_ms=MetricMeasurement(value=14.0, basis="measured", source="pc_run", unit="ms"),
                cost=MetricMeasurement(value=1.0, basis="estimated", source="ops_prior", unit="rel"),
                process_count=1,
                fitness_ok=True,
            ),
            CalibratedVariantInput(
                variant_id="worker_split",
                ram_mb=MetricMeasurement(value=512.0, basis="measured", source="pc_run", unit="MB"),
                latency_ms=MetricMeasurement(value=8.0, basis="measured", source="pc_run", unit="ms"),
                cost=MetricMeasurement(value=2.0, basis="estimated", source="ops_prior", unit="rel"),
                process_count=2,
                fitness_ok=True,
            ),
        ]
        report = evaluate_pareto_and_sensitivity(
            candidates,
            hard_constraints=HardConstraintSpec(max_ram_mb=1024.0),
            weights=PreferenceWeights(ram=2.0, latency=0.5, cost=1.0, processes=1.0),
        )
        self.assertFalse(report.is_global_optimum)
        self.assertIn("Not a global optimum", report.optimality_disclaimer)
        # Infeasible variant must never win despite low latency and low cost
        self.assertNotEqual(report.selected_id, "violating_fast")
        self.assertEqual(report.selected_id, "modular_monolith")
        self.assertEqual(set(report.pareto_ids), {"modular_monolith", "worker_split"})

        latency_shift = next(s for s in report.sensitivity if s.profile_name == "low_latency")
        self.assertEqual(latency_shift.selected_id, "worker_split")
        self.assertTrue(latency_shift.changed_from_baseline)

    def test_arp012_arp013_migration_dag_and_idempotent_forge_dossier(self) -> None:
        # Cycle-free strangler DAG reuses existing ticket identities and does not execute anything
        plan = build_migration_dag(
            tasks=[
                MigrationTaskSpec(
                    task_id="t.expand",
                    title="Expand schema",
                    phase="expand",
                    allowed_paths=["src/storage.py"],
                    contracts=["urn:contract:grade:v1"],
                    expected_evidence=["schema_check"],
                ),
                MigrationTaskSpec(
                    task_id="t.adapter",
                    title="Compatibility adapter",
                    phase="compat_adapter",
                    depends_on=["t.expand"],
                    allowed_paths=["src/adapter.py"],
                    contracts=["urn:contract:grade:v1"],
                    expected_evidence=["compat_test"],
                ),
                MigrationTaskSpec(
                    task_id="t.retire",
                    title="Retire old path",
                    phase="contract_retire",
                    depends_on=["t.adapter"],
                    allowed_paths=["src/legacy.py"],
                    contracts=["urn:contract:grade:v1"],
                    backward_compatible_contract="urn:contract:grade:v1",
                    expected_evidence=["cleanup_check"],
                ),
            ],
            existing_tickets=[
                ExistingTicketBinding(
                    ticket_id="ticket-009",
                    workstream="application",
                    paths=["src/adapter.py"],
                    contracts=["urn:contract:grade:v1"],
                )
            ],
        )
        self.assertTrue(plan.valid)
        self.assertFalse(plan.executed)
        self.assertEqual(plan.topological_order, ["t.expand", "t.adapter", "t.retire"])
        adapter_task = next(t for t in plan.tasks if t.task_id == "t.adapter")
        self.assertEqual(adapter_task.bound_ticket_id, "ticket-009")
        self.assertTrue(adapter_task.reused_existing_ticket)

        # Reject cyclic or backward-compat-bypassing plans
        cyclic = build_migration_dag(
            tasks=[
                MigrationTaskSpec(task_id="a", title="A", phase="expand", depends_on=["b"]),
                MigrationTaskSpec(task_id="b", title="B", phase="contract_retire", depends_on=["a"], contracts=["urn:c1"]),
            ]
        )
        self.assertFalse(cyclic.valid)
        cyclic_codes = {f.code for f in cyclic.diagnostics}
        self.assertIn("MIGRATION_CYCLE_DETECTED", cyclic_codes)
        self.assertIn("MIGRATION_BACKWARD_COMPAT_BYPASS", cyclic_codes)

        # ARP-013: Forge qualification dossier idempotency, stale snapshot, infra vs impl, missing receipt
        ledger = ForgeDossierLedger()
        base = {
            "idempotency_key": "idem-001",
            "repository": "semcod/archpat",
            "revision": "abc1234",
            "snapshot_sha256": "a" * 64,
            "expected_snapshot_sha256": "a" * 64,
            "patch_sha256": "b" * 64,
            "architecture_version": "modular_monolith",
            "environment_id": "pc-ci",
            "contracts_verified": True,
            "test_passed": True,
            "required_receipt_ids": ["r1"],
            "present_receipt_ids": ["r1"],
        }
        first = qualify_forge_candidate(ForgeCandidateInput(**base), ledger=ledger)
        second = qualify_forge_candidate(ForgeCandidateInput(**base), ledger=ledger)
        self.assertTrue(first.admitted)
        self.assertEqual(first.integration_status, "confirmed")
        self.assertFalse(first.deduplicated)
        self.assertTrue(second.deduplicated)
        self.assertEqual(second.dossier_sha256, first.dossier_sha256)

        stale = qualify_forge_candidate(
            ForgeCandidateInput(**{**base, "idempotency_key": "idem-stale", "snapshot_sha256": "c" * 64})
        )
        self.assertFalse(stale.admitted)
        self.assertEqual(stale.integration_status, "blocked_stale_snapshot")

        infra_err = qualify_forge_candidate(
            ForgeCandidateInput(**{**base, "idempotency_key": "idem-infra", "failure_kind": "infrastructure", "test_passed": False})
        )
        self.assertEqual(infra_err.integration_status, "blocked_infrastructure")
        self.assertEqual(infra_err.failure_kind, "infrastructure")

        missing_ev = qualify_forge_candidate(
            ForgeCandidateInput(**{**base, "idempotency_key": "idem-unconfirmed", "present_receipt_ids": []})
        )
        self.assertFalse(missing_ev.admitted)
        self.assertEqual(missing_ev.integration_status, "unconfirmed_missing_evidence")

    def test_arp014_arp015_pc_vertical_scenario_interrupt_resume_and_calibration(self) -> None:
        snap = ForgeSnapshotRecord(
            snapshot_id="e" * 64,
            repository="semcod/archpat",
            revision="rev-pc-001",
            tree_sha256="f" * 64,
            files=[ForgeSnapshotFile(path="src/evaluator.py", sha256="d" * 64)],
        )
        interrupted = run_pc_vertical_scenario(snapshot=snap, interrupt_after_stage="pareto_decided")
        self.assertEqual(interrupted.status, "interrupted")
        self.assertEqual(interrupted.checkpoint.completed_stages, ["requirements", "variants_synthesized", "pareto_decided"])

        resumed = run_pc_vertical_scenario(snapshot=snap, resume_checkpoint=interrupted.checkpoint)
        self.assertEqual(resumed.status, "completed")
        self.assertTrue(resumed.resumed_from_checkpoint)
        self.assertEqual(resumed.checkpoint.completed_stages[-1], "qualification_checked")
        self.assertTrue(resumed.checkpoint.qualification is not None and resumed.checkpoint.qualification.admitted)
        self.assertTrue(len(resumed.limitations) >= 1 and len(resumed.unsupported_cases) >= 1)

        # ARP-015: Disallows percent savings claim without measured runtime RAM baselines
        calib = measure_change_calibration()
        self.assertEqual(calib.baseline.synthesis_ms.basis, "measured")
        self.assertEqual(calib.baseline.model_runtime_ms.basis, "measured")
        self.assertFalse(calib.percent_savings_claim_allowed)
        self.assertFalse(calib.release_readiness.publication_executed)
        self.assertTrue(calib.release_readiness.ready_for_daily_use)

        # Allows percent savings comparison only when measured RAM baselines exist on both sides
        measured_calib = measure_change_calibration(
            baseline_observation=CalibrationObservation(
                label="base",
                synthesis_ms=MetricMeasurement(value=5.0, basis="measured", source="pc", unit="ms"),
                model_runtime_ms=MetricMeasurement(value=10.0, basis="measured", source="pc", unit="ms"),
                peak_ram_mb=MetricMeasurement(value=256.0, basis="measured", source="psutil", unit="MB"),
                manual_edits_count=2,
                contract_errors_count=1,
                changed_files_count=4,
            ),
            changed_observation=CalibrationObservation(
                label="chg",
                synthesis_ms=MetricMeasurement(value=4.0, basis="measured", source="pc", unit="ms"),
                model_runtime_ms=MetricMeasurement(value=9.0, basis="measured", source="pc", unit="ms"),
                peak_ram_mb=MetricMeasurement(value=224.0, basis="measured", source="psutil", unit="MB"),
                manual_edits_count=0,
                contract_errors_count=0,
                changed_files_count=2,
            ),
        )
        self.assertTrue(measured_calib.percent_savings_claim_allowed)
        self.assertEqual(measured_calib.delta_manual_edits, -2)
        self.assertEqual(measured_calib.delta_contract_errors, -1)


if __name__ == "__main__":
    unittest.main()
