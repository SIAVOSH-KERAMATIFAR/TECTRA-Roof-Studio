# ADR-0001 execution-engine
Date: 2026-12-04
Status: Proposed; no independent approval.
Problem: Engine compatibility
Alternatives: IronPython-compatible source; CPython-only; compiled .NET
Selected provisional approach: Use conservative Python 2.7-compatible syntax
Reason: keep core testable and phase scope bounded.
Consequences and compatibility: No runtime confirmation; avoid newer syntax
Affected: All
Evidence: CPython suite; IronPython pending
Approval: independent management review required.
