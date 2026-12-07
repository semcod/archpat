# Ticket 005: Implement Etap 4-6 fitness, Pareto calibration, migration DAG, and PC pilot

- **ID**: ticket-005
- **Owner**: agent:gemini
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-07

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION: Implement `semcod/archpat#3` covering `docs/ROADMAP.md` Etap 4–6 (`ARP-010`..`ARP-015`) across `src/archpat/fitness_catalog.py`, `src/archpat/pareto_calibration.py`, `src/archpat/migration_plan.py`, `src/archpat/pilot_pc_calibration.py`, `src/archpat/__init__.py`, and `tests/test_etap4_6_roadmap.py`.

## Acceptance criteria

- [x] AC-01 (ARP-010): CQRS/ES/contracts fitness catalog detecting query->mutation, dual write owners, missing contracts, sourceless projections, outbox non-atomicity, and transport/schema confusion while allowing valid brokerless small models.
- [x] AC-02 (ARP-011): Multi-criteria Pareto optimization and weight-sensitivity reports separating hard constraints from preference weights, tracking `measured | estimated | assumed` metric provenance, and refusing unproved global-optimum claims.
- [x] AC-03 (ARP-012 & ARP-013): Cycle-free `strangler` / `expand_contract` migration DAG linking existing tickets without side-effect execution, plus idempotent Forge candidate qualification dossier blocking stale snapshots, distinguishing infra vs implementation errors, and gating confirmed status on full evidence.
- [x] AC-04 (ARP-014 & ARP-015): PC vertical scenario pipeline with interruption/resume checkpoints plus change-cost benchmark separating synthesis latency from model/runtime timings, explicit baseline limitations, and no unmeasured `%` savings claims.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
