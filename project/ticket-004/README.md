# Ticket 004: Implement Etap 3 Forge, URT, code2schema, and Polycell adapters

- **ID**: ticket-004
- **Owner**: agent:gemini
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-07

## Goal and scope

Implement Etap 3 (`ARP-006`..`ARP-009`, `semcod/archpat#2`) modular ecosystem adapters built on `ArchitectureIRv2`, `ProfileBindings`, `ProvenanceRecord`, and `as_is_to_be_delta`:
- `src/archpat/forge_adapter.py` (`ARP-006`): versioned `Catalog`, `SnapshotStore`, and `ReuseIndex` adapters with deterministic evidence digesting and revision-change invalidation plus snapshot fixture.
- `src/archpat/temporal_adapter.py` (`ARP-007`): URT / uritime / autodo temporal plan and receipt binding adapters preserving NL phrase, anchor, timezone, resolution state, `"after A, before B"` ordering, unresolved-time diagnostics, and side-effect-free receipt replay.
- `src/archpat/code2schema_adapter.py` (`ARP-008`): idempotent `code2schema` / `Deconnected` as-is importer preserving schema versions, marking heuristic commands/queries as hypotheses, and never treating absent runtime evidence as unused code.
- `src/archpat/profile_adapters.py` (`ARP-009`): `PolycellProfileAdapter` and `NlUriDslProfileAdapter` import/export over upstream ARP-003 contracts preserving unsupported fields alongside diagnostics instead of dropping data.
- `src/archpat/__init__.py` and `tests/test_etap3_adapters.py` + `tests/fixtures/forge_snapshot_v1.json`.

## Acceptance criteria

- [x] AC-01 (ARP-006): Repeated snapshot analysis for the same source identity returns identical evidence, and revision changes invalidate affected reuse matches (`tests/fixtures/forge_snapshot_v1.json`).
- [x] AC-02 (ARP-007): Temporal plan preserves phrase/anchor/timezone/status, validates `"after A, before B"` order, reports unresolved time, and replays autodo receipts without side effects.
- [x] AC-03 (ARP-008): `code2schema` / `Deconnected` import deduplicates identical sources, preserves schema versions, marks heuristic ops as hypotheses, and separates missing runtime evidence from unused status.
- [x] AC-04 (ARP-009): Polycell and `nl-uri-dsl-llm` round-trip valid examples, reject invalid URIs, and preserve unsupported semantics with explicit diagnostics.
- [x] AC-05: Offline test suite (`pytest`) and `./project/governance-check.sh` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
