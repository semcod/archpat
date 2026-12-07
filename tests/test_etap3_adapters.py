"""Unit tests for Etap 3 adapters (ARP-006..ARP-009)."""

from __future__ import annotations

import json
import unittest
from datetime import UTC, datetime
from pathlib import Path

from archpat import (
    AsIsModuleBoundary,
    AsIsOperationBoundary,
    AsIsSchemaContract,
    AutodoReceipt,
    Code2SchemaBundle,
    ForgeCatalogAdapter,
    ForgeCatalogEntry,
    ForgeCatalogSnapshot,
    ForgeReuseAdapter,
    ForgeReuseIndexSnapshot,
    ForgeSnapshotAdapter,
    ForgeSnapshotFile,
    ForgeSnapshotRecord,
    NlUriDslProfileAdapter,
    PolycellProfileAdapter,
    StorySpec,
    UrtResolution,
    bind_autodo_receipt,
    build_uritime_plan,
    diff_as_is_to_ir,
    import_as_is_bundles,
    replay_autodo_receipts,
    synthesize,
)
from archpat.ir_v2 import migrate_v1_to_v2

FIXTURES = Path(__file__).parent / "fixtures"


def _sample_story() -> StorySpec:
    return StorySpec(
        id="etap3_story",
        title="Etap 3 vertical flow",
        actor="student",
        goal="Submit exercise after step A and inspect feedback before deadline B",
        acceptance_criteria=[
            "Operation submit_a runs after prepare_a and before deadline B",
            "Feedback query remains side-effect free",
        ],
        operations=[
            {
                "id": "prepare_a",
                "name": "Prepare A",
                "kind": "command",
                "capability": "submit_exercise",
                "aggregate": "exercise",
                "input_urns": ["urn:data:draft:v1"],
                "output_urns": ["urn:data:prepared:v1"],
                "temporal": {"text": "start immediately", "timezone": "Europe/Warsaw"},
            },
            {
                "id": "submit_a",
                "name": "Submit A",
                "kind": "command",
                "capability": "submit_exercise",
                "aggregate": "exercise",
                "input_urns": ["urn:data:prepared:v1"],
                "output_urns": ["urn:data:submission:v1"],
                "temporal": {"text": "after prepare_a, before 18:00 CET", "timezone": "Europe/Warsaw"},
            },
            {
                "id": "inspect_feedback",
                "name": "Inspect Feedback",
                "kind": "query",
                "capability": "inspect_feedback",
                "aggregate": "exercise",
                "input_urns": ["urn:data:submission:v1"],
                "output_urns": ["urn:data:feedback:v1"],
            },
        ],
    )


class TestEtap3Adapters(unittest.TestCase):
    def test_arp006_forge_deterministic_snapshot_and_revision_invalidation(self) -> None:
        raw = json.loads((FIXTURES / "forge_snapshot_v1.json").read_text(encoding="utf-8"))
        snapshot = ForgeSnapshotRecord.model_validate(raw["snapshot"])
        reuse_idx = ForgeReuseIndexSnapshot.model_validate(raw["reuse_index"])

        adapter = ForgeSnapshotAdapter()
        ev1 = adapter.analyze_snapshot(snapshot, reuse_idx)
        ev2 = adapter.analyze_snapshot(snapshot, reuse_idx)
        self.assertEqual(ev1, ev2)
        self.assertFalse(ev1["execution_ready"])
        self.assertEqual(len(ev1["reuse_matches"]), 2)

        cat = ForgeCatalogAdapter(
            ForgeCatalogSnapshot(
                repository="semcod/sample-service",
                revision=snapshot.revision,
                entries=[
                    ForgeCatalogEntry(
                        process_uri="proc://semcod.forge/exercise/submit/v1",
                        contract_version="1.2.0",
                        capability="submit_exercise",
                        effect="write",
                        input_schema="ExerciseSubmitInput",
                        output_schema="ExerciseSubmitOutput",
                    )
                ],
            )
        )
        ir = migrate_v1_to_v2(synthesize(_sample_story()).candidates[0].graph)
        cmd_node = next(n for n in ir.nodes if n.node.capability == "submit_exercise")
        bound = cat.bind_node(cmd_node, snapshot_id=snapshot.snapshot_id)
        self.assertIsNotNone(bound.profiles.forge)
        self.assertEqual(bound.profiles.forge.process_uri, "proc://semcod.forge/exercise/submit/v1")

        next_snapshot = ForgeSnapshotRecord(
            snapshot_id="9" * 64,
            repository=snapshot.repository,
            revision="b" * 40,
            tree_sha256="8" * 64,
            files=[
                ForgeSnapshotFile(path="src/exercise/command.py", sha256="7" * 64),
                snapshot.files[1],
            ],
        )
        inv = ForgeReuseAdapter().invalidate_on_revision_change(ev1, next_snapshot)
        self.assertTrue(inv["stale"])
        self.assertEqual(len(inv["invalidated"]), 2)

    def test_arp007_temporal_ordering_unresolved_diagnostics_and_pure_replay(self) -> None:
        ir = migrate_v1_to_v2(synthesize(_sample_story()).candidates[0].graph)
        unresolved_plan = build_uritime_plan(ir)
        self.assertTrue(any(f.code == "TEMPORAL_UNRESOLVED" for f in unresolved_plan.diagnostics))

        t1 = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
        t2 = datetime(2026, 12, 7, 11, 0, tzinfo=UTC)
        deadline = datetime(2026, 12, 7, 17, 0, tzinfo=UTC)
        resolved_plan = build_uritime_plan(
            ir,
            resolutions=[
                UrtResolution(
                    operation_id="prepare_a",
                    phrase="start immediately",
                    anchor="2026-12-07T10:00:00+01:00",
                    timezone="Europe/Warsaw",
                    temporal_ref="urt:v1:2026-12-07T10:00:00Z",
                    resolution_status="resolved",
                    resolved_at=t1,
                ),
                UrtResolution(
                    operation_id="submit_a",
                    phrase="after prepare_a, before 18:00 CET",
                    anchor="after:prepare_a",
                    timezone="Europe/Warsaw",
                    temporal_ref="urt:v1:2026-12-07T11:00:00Z",
                    resolution_status="resolved",
                    after_operation_id="prepare_a",
                    resolved_at=t2,
                    deadline_at=deadline,
                ),
            ],
        )
        self.assertTrue(resolved_plan.valid)
        self.assertEqual([s.operation_id for s in resolved_plan.ordered_steps], ["prepare_a", "submit_a"])
        self.assertEqual(resolved_plan.ordered_steps[1].anchor, "after:prepare_a")

        cmd_node_id = next(n.node.id for n in ir.nodes if n.node.role == "command_handler")
        rec = AutodoReceipt(
            run_id="run-1",
            attempt_id="att-1",
            operation_id="submit_a",
            node_id=cmd_node_id,
            poa_uri="urn:poa:exercise.submit#v1",
            status="succeeded",
            temporal_ref="urt:v1:2026-12-07T11:00:00Z",
            phrase="after prepare_a, before 18:00 CET",
            anchor="after:prepare_a",
            timezone="Europe/Warsaw",
            observed_at=t2,
            receipt_sha256="a" * 64,
        )
        ir_bound = bind_autodo_receipt(ir, rec)
        replay = replay_autodo_receipts(resolved_plan, [rec])
        self.assertTrue(replay["replay_only"])
        self.assertEqual(replay["effects_triggered"], 0)
        self.assertEqual(replay["steps"][1]["final_status"], "succeeded")
        self.assertFalse(ir_bound.execution_ready)

    def test_arp008_code2schema_deduplication_hypotheses_and_runtime_absence(self) -> None:
        story = _sample_story()
        bundle = Code2SchemaBundle(
            schema_version="code2schema.bundle/v1",
            extractor="code2schema",
            extractor_version="0.4.2",
            repository="semcod/sample-service",
            revision="c" * 40,
            modules=[
                AsIsModuleBoundary(
                    module_id="exercise_mod",
                    path="src/exercise/handler.py",
                    source_sha256="d" * 64,
                    owner="application",
                    capability="submit_exercise",
                    runtime_observed=False,
                    operations=[
                        AsIsOperationBoundary(
                            id="inferred_submit",
                            kind="command",
                            capability="submit_exercise",
                            inference_basis="heuristic",
                            runtime_observed=False,
                            schemas=[AsIsSchemaContract(schema_name="SubmitCmd", schema_version="2.1.0")],
                        )
                    ],
                )
            ],
        )
        imported = import_as_is_bundles([bundle, bundle], story)
        self.assertEqual(imported.extensions["as_is_dedupe_sources"], 1)
        self.assertFalse(imported.extensions["runtime_absence_proves_unused"])
        op_node = next(n for n in imported.nodes if n.node.operation_id == "inferred_submit")
        self.assertTrue(op_node.node.properties["hypothesis"])
        self.assertEqual(op_node.evidence_level, "proposed")
        self.assertFalse(op_node.node.properties["absence_means_unused"])

        target_ir = migrate_v1_to_v2(synthesize(story).candidates[0].graph)
        delta = diff_as_is_to_ir([bundle], target_ir)
        self.assertEqual(delta["schema_versions_preserved"], ["2.1.0"])
        self.assertFalse(delta["as_is_summary"]["unused_proof"])

    def test_arp009_polycell_and_nl_uri_adapters_preserve_unknown_semantics(self) -> None:
        ir = migrate_v1_to_v2(synthesize(_sample_story()).candidates[0].graph)
        node = ir.nodes[0]

        poly = PolycellProfileAdapter()
        imported_poly, poly_findings = poly.import_cell(
            {
                "schema": "wellmanifest.polycell.cell/v1",
                "urn": "urn:wm:cell:autonomy:backlog.reconciliation:v1",
                "process_ref": "poa://autonomy.local/process/reconcile/v1",
                "owner_lang": "python",
                "effects": ["pure", "custom_future_effect"],
                "x_custom_hint": "preserve-me",
            },
            node,
        )
        self.assertTrue(any(f.code == "UNSUPPORTED_POLYCELL_SEMANTICS" for f in poly_findings))
        exported_poly, exp_err = poly.export_cell(imported_poly)
        self.assertEqual(exp_err, [])
        self.assertEqual(exported_poly["x_custom_hint"], "preserve-me")
        self.assertIn("custom_future_effect", exported_poly["effects"])

        _, bad_poly = poly.import_cell({"urn": "https://not-a-cell-urn.example/bad"}, node)
        self.assertTrue(any(f.code == "INVALID_POLYCELL_URN" for f in bad_poly))

        nl = NlUriDslProfileAdapter()
        imported_nl, nl_findings = nl.import_process_uri(
            {
                "schema": "process-uri/v1",
                "uri": "proc://heyasa.forge/project/impact/v1",
                "provenance_source": "nl_deterministic",
                "custom_extension": {"tier": "safe"},
            },
            node,
        )
        self.assertTrue(any(f.code == "UNSUPPORTED_NL_URI_SEMANTICS" for f in nl_findings))
        exported_nl, nl_exp_err = nl.export_process_uri(imported_nl)
        self.assertEqual(nl_exp_err, [])
        self.assertEqual(exported_nl["uri"], "proc://heyasa.forge/project/impact/v1")
        self.assertEqual(exported_nl["custom_extension"], {"tier": "safe"})

        _, bad_nl = nl.import_process_uri({"uri": "not a valid uri"}, node)
        self.assertTrue(any(f.code == "INVALID_NL_PROCESS_URI" for f in bad_nl))


if __name__ == "__main__":
    unittest.main()
