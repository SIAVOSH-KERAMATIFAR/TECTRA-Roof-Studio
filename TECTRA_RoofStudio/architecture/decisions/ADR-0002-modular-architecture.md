# ADR-0002 modular-architecture
Date: 2026-12-04
Status: Proposed; no independent approval.
Problem: Avoid monolith
Alternatives: Manifest DAG; dynamic plugins
Selected provisional approach: Manifest DAG and injected adapters
Reason: keep core testable and phase scope bounded.
Consequences and compatibility: Deterministic; lifecycle composition pending
Affected: Core, M01-M18
Evidence: test_registry, test_cycle
Approval: independent management review required.
