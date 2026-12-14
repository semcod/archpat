"""Regression test proving synthesized CQRS+ES variants pass FIT-CQRS-001..007 including contract refs."""
from __future__ import annotations

from archpat import StorySpec, evaluate_fitness_catalog, synthesize


def test_synthesized_variants_bind_explicit_event_contract_urns_fit_cqrs_007() -> None:
    story = StorySpec(
        id="uribus-event-contracts",
        title="UriBus event contract verification",
        actor="Autonomy worker",
        goal="Verify outbox and relay edges always carry explicit event contract URNs.",
        acceptance_criteria=[
            "All feasible synthesized variants pass FIT-CQRS-001..007 with require_contract_refs=True.",
        ],
        operations=[
            {
                "id": "ingest",
                "name": "Ingest ticket envelope",
                "kind": "command",
                "capability": "uribus.ticket.ingest",
                "aggregate": "ticket_context",
                "input_urns": ["urn:uribus:contract:ticket-envelope:v1"],
                "output_urns": ["urn:uribus:event:ticket-ingested:v1"],
            },
            {
                "id": "read-brief",
                "name": "Read ticket brief",
                "kind": "query",
                "capability": "uribus.ticket.brief",
                "aggregate": "ticket_context",
                "input_urns": ["urn:uribus:ticket:id"],
                "output_urns": ["urn:uribus:artifact:ticket-brief:v1"],
            },
        ],
        constraints={"ram_budget_mb": 4096, "reserved_ram_mb": 1024, "max_processes": 4, "offline": True},
    )
    res = synthesize(story)
    assert res.selected_id is not None
    for cand in res.candidates:
        if not cand.feasible:
            continue
        report = evaluate_fitness_catalog(cand.graph, require_contract_refs=True)
        assert report.acceptable is True, [f"{f.code}: {f.message}" for f in report.findings]
        assert all(rule.passed for rule in report.rules)
