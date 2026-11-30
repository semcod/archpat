# Ticket 002: Trace invocations and reads in architecture impact

- **ID**: ticket-002
- **Owner**: agent:codex
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-11-30

## Goal and scope

Include interface invocations and storage reads in forward model impact. Follow the declared edge direction for calls. Keep response and proposal edges outside that traversal.

## Acceptance criteria

- [x] AC-01: Actor impact reaches the interfaces, their operations and the query projection.
- [x] AC-02: Query impact reaches the projection without following response edges. Existing dependency direction is covered by the interface tests.
