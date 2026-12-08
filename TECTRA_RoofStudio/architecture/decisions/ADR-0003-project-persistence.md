# ADR-0003 project-persistence
Date: 2026-12-04
Status: Proposed; no independent approval.
Problem: Persistent ownership
Alternatives: Extensible Storage + DataStorage; shared parameters; file sidecar
Selected provisional approach: In-memory contract now; propose Extensible Storage + DataStorage
Reason: keep core testable and phase scope bounded.
Consequences and compatibility: RVT metadata not implemented
Affected: Ownership, M16
Evidence: test_ownership, test_manual
Approval: independent management review required.
