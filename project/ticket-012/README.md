# Ticket 012: Add optional read-only ApiFit CLI preview profile for archpat

- **ID**: ticket-012
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-20

## Goal and scope

Add a pure-stdlib optional read-only ApiFit CLI preview profile for `archpat`:
- `src/archpat/apifit_ask.py`: exposes `registry()`, `preview()`, and `main()` conforming to `wellmanifest.api-registry/v1` with 7 read-only CLI endpoints (`archpat.version`, `archpat.schema`, `archpat.validate`, `archpat.coverage`, `archpat.view`, `archpat.diff`, `archpat.impact`), fail-closed loading when `apifit.ask` is absent, and strict argv validation rejecting mutating subcommands or `--out` file writes.
- `tests/apifit/requirements.txt`: offline wheelhouse pin (`--no-index`, `apifit==0.4.1`).
- `tests/test_apifit_ask.py`: unit and optional live round-trip tests covering read-only constraints, fail-closed missing dependency, tampered argv rejection, and Polish/English prompt compilation.

## Acceptance criteria

- [x] AC-01: Read-only registry, strict argv validator, and CLI preview implemented without importing heavy CLI/server dependencies.
- [x] AC-02: Offline `tests/apifit/requirements.txt` and `tests/test_apifit_ask.py` pass without `apifit` installed and with `apifit.ask` on `PYTHONPATH`.
- [x] AC-03: `./project/governance-check.sh --base origin/main --head HEAD` and `wellman check` pass with 0 errors.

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
