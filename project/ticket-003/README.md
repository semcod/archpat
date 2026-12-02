# Ticket 003: feat(uribus): add opt-in loopback UriBus D1 advisory bridge for synthesized variants

- **ID**: ticket-003
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-02

## Goal and scope

Add an opt-in, fail-open loopback UriBus D1 advisory bridge (`src/archpat/uribus.py`) for synthesized architecture variants, keeping deterministic validation, Pareto ranking, and `execution_ready=False` strictly authoritative locally.

## Acceptance criteria

- [x] AC-01: Enforce bare loopback HTTP validation (`127.0.0.1`, `localhost`, `[::1]`) and redirect suppression for `uribus_loopback_origin`.
- [x] AC-02: Send bounded typed `choice` + `score` questions to `proc://uribus/decision/d1` via `POST /v1/uribus/call` and reject out-of-feasible-set remote selections.
- [x] AC-03: Provide `synthesize_with_uribus_advisory` disabled by default (`ARCHPAT_URIBUS_ADVISORY=1` opt-in), failing open on transport/HTTP errors without mutating `selected_id` or `execution_ready=False`.
- [x] AC-04: Cover unit protocol/boundary tests in `tests/test_uribus.py` and verify live end-to-end against local `:18799`.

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
| Estimated effort | 54 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
