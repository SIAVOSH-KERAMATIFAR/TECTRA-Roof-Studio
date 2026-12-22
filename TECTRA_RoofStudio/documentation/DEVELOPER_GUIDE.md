# Developer guide
Run `python -m unittest discover -s tests -v` from root. Source in extension/lib/tectra_roof. Add tests first, use injected adapters, avoid external runtime dependencies, use SI metres and explicit ownership. Verify release checksums with `python tests/verify_release.py`. Read state and approval before changes. No actual Revit operations without runtime validation.


## Phase 01 C01
UI application contracts are pure Python; actual WPF bindings in ui/window.py and XAML resources. Product version in ui/application.py. Installer PowerShell not executed on this host. Test via `python tests/verify_release.py`; add Windows isolated fixture coverage before RC. Do not edit accepted core without documented necessity.

## Phase 01 C02
Keep core untouched. `ui/inspection.py` checks actual resources; `ui/errors.py` uses approved EventLog; `ui/host.py` defines read-only command scope. `ui/window.py` binds the modal WPF shell. Run CPython tests, separately run actual `tests/test_deploy.ps1` on Windows in private fixtures; `test_powershell_installer.py` skips if executable absent. The release validator replays exact recorded test results; an environment with PowerShell changes the skip outcome, so run metadata-only verification plus independent full tests and report the changed environment, rather than mislabeling the stored CPython evidence. Do not install C02. No Phase 02.

## A-002 and Phase 01 RC01
Read DEVELOPMENT_PROTOCOL.md and complete quality/PRE_SUBMISSION_REVIEW.md each release. Preflight.ps1 and tests/test_deploy.ps1 share the explicit mandatory case names; Python reader verifies the exact set. Change all three together when safety criteria change. Run actual fixtures in isolated environment where available; Windows-specific tests mandatory for user installation, not fake passes. Keep offline archived evidence separate. Core unchanged. Do not skip preflight in live launchers.


## RC02/A-003/A-004
Full independent review required; persistent issue register includes minor/deferred issues. Use clean IronPython command engine, exclusive local command/deployment file lock, marker/application version check and modal lifecycle; no persistent compiled components or forced Revit shutdown. `tests/test_deploy.ps1` and `tests/test_workflow.ps1` execute actual deployment in temporary trees; full workflow probe is mandatory in production, no nested recursion. Separate runtime evidence from offline regression. No model writes or Phase 02.


## RC03
Configuration parser is Read-ConfigRoots / Get-ConfirmedConfigRoots; strict JSON string-array grammar and scalar property extraction, not pipeline array wrapping. Update exact mandatory case lists together in test_deploy.ps1, Preflight.ps1 and ui/errors.py. Generic atomic writer retains backups; production report Compact requires prior verified archive, and exact readback before removing this invocation's stage backup. Preserve safe internal exception allowlist and update matching Python filter. Do not treat static checks as PS5.1 execution. See ADR-0014.
