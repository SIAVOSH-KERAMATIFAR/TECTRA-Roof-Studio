# ADR-0004 geometry-tolerances
Date: 2026-12-04
Status: Proposed; no independent approval.
Problem: Unit and precision consistency
Alternatives: SI metres; internal feet throughout
Selected provisional approach: SI metres, 1e-6 m mathematical tolerance; feet conversion at adapter
Reason: keep core testable and phase scope bounded.
Consequences and compatibility: Revit tolerance separate; full geometry pending
Affected: M01-M04
Evidence: test_geometry
Approval: independent management review required.
