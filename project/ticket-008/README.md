# Ticket 008: Bind explicit event contract URNs on synthesized outbox and relay edges for FIT-CQRS-007

- **ID**: ticket-008
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-14

## Goal and scope

Bind explicit event contract URNs (`data_urns`) on synthesized `outbox->relay` and
`relay->projector` edges in `cqrs_event_sourced` blueprints (`src/archpat/synthesis.py`)
so architecture synthesis satisfies `FIT-CQRS-007` (required `domain_event` / `integration_event`
contract conformance) for event-driven UriBus / ticket preprocessing flows.

## Acceptance criteria

- [x] AC-01: `src/archpat/synthesis.py` binds explicit event contract `data_urns` on synthesized `outbox->relay` and `relay->projector` edges in `cqrs_event_sourced` blueprints so `FIT-CQRS-007` passes.
- [x] AC-02: `tests/test_synthesis_fitness_contracts.py` verifies `FIT-CQRS-001..007` pass (7/7) on synthesized CQRS/outbox stories including UriBus ticket preprocessing flows.
- [x] AC-03: Full `semcod/archpat` test suite and `./project/governance-check.sh` (`--actor ci`) pass with 0 errors.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 52/100 |
| Complexity | M |
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
