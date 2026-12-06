# Cumulative issue register — Phase 01 RC03 / 0.2.4
All details and preserved history in ISSUE_REGISTER.json. Historical unresolved IDs 007–011 retained without inventing mapping.

| ID | Description | Severity | Status | Independent closure |
|---|---|---|---|---|
| ISS-001 | Actual Revit/pyRevit/IronPython/Windows/WPF compatibility | HIGH | runtime verification pending | pending |
| ISS-002 | Mutable in-memory ownership | historical severity not recorded | historical risk retained; related corrections reviewed as scoped | pending |
| ISS-003 | Pending transaction failure state | historical severity not recorded | historical risk retained; related corrections reviewed as scoped | pending |
| ISS-004 | Incomplete config/geometry contracts | historical severity not recorded | historical risk retained; related corrections reviewed as scoped | pending |
| ISS-005 | Windows installer locks and duplicate roots | historical severity not recorded | historical risk retained; related corrections reviewed as scoped | pending |
| ISS-006 | Incomplete traceability and service composition | historical severity not recorded | historical risk retained; related corrections reviewed as scoped | pending |
| ISS-007 | Prior deferred issue; exact ID-to-description mapping not present in RC01 active records | not recorded | open/deferred; exact historical mapping unavailable | pending |
| ISS-008 | Prior deferred issue; exact ID-to-description mapping not present in RC01 active records | not recorded | open/deferred; exact historical mapping unavailable | pending |
| ISS-009 | Prior deferred issue; exact ID-to-description mapping not present in RC01 active records | not recorded | open/deferred; exact historical mapping unavailable | pending |
| ISS-010 | Prior deferred issue; exact ID-to-description mapping not present in RC01 active records | not recorded | open/deferred; exact historical mapping unavailable | pending |
| ISS-011 | Prior deferred issue; exact ID-to-description mapping not present in RC01 active records | not recorded | open/deferred; exact historical mapping unavailable | pending |
| ISS-012 | Parent transaction group recovery | CRITICAL | independently accepted within reviewed foundation scope | accepted within Phase 00 foundation scope; no runtime approval |
| ISS-013 | Document-scoped coordination | CRITICAL | independently accepted within reviewed foundation scope | accepted within Phase 00 foundation scope; no runtime approval |
| ISS-014 | Geometry immutability | HIGH | independently accepted within reviewed foundation scope | accepted within Phase 00 foundation scope; no runtime approval |
| ISS-015 | Management authorization consistency | HIGH | independently accepted within reviewed foundation scope | accepted within Phase 00 foundation scope; no runtime approval |
| ISS-016 | Undeclared service dependencies | HIGH | independently accepted within reviewed foundation scope | accepted within Phase 00 foundation scope; no runtime approval |
| ISS-017 | Revoked phase-entry authorization | HIGH | independently accepted within reviewed foundation scope | accepted within Phase 00 foundation scope; no runtime approval |
| ISS-018 | Windows installer safety/recovery | CRITICAL | partial Windows fixture verification for RC02; RC03 execution pending | pending |
| ISS-019 | Native document identity/lifecycle | MEDIUM | runtime verification pending | pending |
| ISS-020 | Actual UI rendering/usability | MEDIUM | runtime verification pending | pending |
| ISS-021 | Installed diagnostic integrity | HIGH | runtime verification pending | pending |
| ISS-022 | Installed error reporting/fallback | HIGH | runtime verification pending | pending |
| ISS-023 | Component.__init__ can replace registered ownership | HIGH | previously verified within offline regression scope; preserved | offline correction verified within stated scope; no model-write authorization |
| ISS-024 | Insufficient preflight failure details | MEDIUM | source corrected; offline sanitizer tested; actual RC03 Windows behavior pending | pending |
| ISS-025 | Actual Windows File.Replace installation failure | BLOCKER | independently verified within tested Windows report-writing scope; broader installation pending | accepted as resolved within tested Windows report-writing scope; no overall installer/RC03 runtime approval |
| UI-001 | Individual module-specific navigation icons | LOW | open / explicitly deferred | pending |
| UI-002 | DPI, keyboard and accessibility verification | MEDIUM | runtime verification pending | pending |
| ISS-026 | Excessive historical reports, temporary evidence and repeated backups | MEDIUM | source corrected; runtime verification pending; no automatic deletion of unresolved history | pending |
| ISS-027 | PowerShell 5.1 JSON array enumeration in configuration discovery | BLOCKER | source correction complete; blocker remains open pending actual Windows preflight | pending |


## RC04 C01 / 0.2.5 — additional open issues
| ID | Issue | Status |
|---|---|---|
| ISS-028 | Fixture child null exit code | Shared direct .NET process runner replaces Start-Process; explicit null rejection; Windows compile/run pending. |
| ISS-029 | Full workflow child process verification | Same process runner and separate workflow exit/validation evidence; nested process containment and actual native probe pending. |
| ISS-030 | Separate stage-specific child process evidence | Separate fixture/workflow/discovery process records, elapsed time, exit code and validation; launch/parse/reporting failure coverage incomplete. |
| ISS-031 | Sanitized actionable child error evidence | Bounded stream capture, safe category/type/length, separate failure fields, fallback and nested context. More detailed privacy and failure-path tests pending. |
| ISS-032 | Recovery/rollback independent of new payload | Recovery and rollback bypass unrelated new-payload gate, verify local journal and backup; report archive dependency and independent recovery artifact verification remain unresolved. |
| ISS-033 | Deployment outcome separated from reporting | Move verified flag after final tree verification; degraded reporting distinct; further failure injection and report/UI consistency testing pending. |
| ISS-034 | Staging interruption and cleanup | Journal copy_pending before copy; no live rename before verified stage; preserve partial stage rather than delete unknown files. Ownership-validated cleanup and retention incomplete. |
| ISS-035 | Bounded validated retention across storage classes | Not implemented comprehensively. Preserve existing incident evidence and backups; need explicit retention policy and ownership-safe pruning with fault tests. |
| ISS-036 | Destination revalidation after confirmation | Repeat discovery and compare normalized roots, live ownership marker or journal digest. Real CLI/config/manual workflow and race boundary not yet verified. |
ISS-027 has scoped historical RC03 Windows fixture evidence; full process gate was not passed. All independent closures remain as previously recorded.


## Phase 01 RC04 C02 / 0.2.6 — DEVELOPMENT INCOMPLETE; INSTALLATION BLOCKED
- ISS-028: Creation-time Windows Job Object containment, native process handle exit retrieval, fail-closed null exit handling. Native compilation/execution pending.
- ISS-029: Same shared contained process runner; nested job accounting and descendant timeout/argv fixture implemented; native execution pending.
- ISS-030: Distinct native/fixture/workflow/discovery process records, outcome categories, current nonce and exact case inventories; failure-path native checks pending.
- ISS-031: Nested evidence allowlisting, process outcome validation, strict installed evidence, bounded report/export size and fallback overlay implemented. Broader local log privacy and native verification pending.
- ISS-032: Recovery entry skips unrelated preflight and process runner; report archive and write failures degraded; private locked-report test added. Independent recovery distribution/integrity and Windows execution pending.
- ISS-033: Recovery checks expected absence or verified prior/new identity; primary/fallback outcome separation and UI degraded overlay; locked-report recovery tests added. Native verification pending.
- ISS-034: Copy path rechecks and backup identity check before/after move; verified journal snapshot compaction. Partial stage and restore lifecycle still conservative and incomplete.
- ISS-035: Bounded two same-operation verified journal snapshots, preserve unknown/unresolved history, no recursive live cleanup. Other artifact-class retention incomplete.
- ISS-036: Re-discover CLI/config identity and hash plus normalized roots, reuse manual confirmed list only with matching discovery source and reconfirmation; external TOCTOU and native coverage pending.
- ISS-037: Checkpoint readiness guard blocks live install/update before preflight; checks manifest, assignment and version-bound independent controlled authorization, preserves isolated tests and recovery. Windows guard tests pending.
No new independent closure. ISS-025 historical verified closure preserved.
