# Architecture
Pure contracts and core separated from Revit API. UI router -> application commands (future composition) -> core services -> module contracts -> feature modules (planned) -> adapter -> Revit document. No feature imports Autodesk directly. Core uses Python standard library only. Current source consists of small modules; not a runnable application. Core owns registry, validation, config, logging, resources, version and transactions. Project contract owns component graph and deletion eligibility. Dependency graph is separate from physical connectivity. UI and Revit adapter depend on injected objects. Registry contains only metadata for future modules. Modules must not access another module's internal implementation.

## Decisions and alternatives
Pure Python 2.7-compatible code over Python 3-only syntax or compiled assemblies to minimize engine dependencies; installed engine not verified. File-based manifests over dynamic scanning to allow deterministic validation. In-memory ownership contract now, candidate Revit Extensible Storage/DataStorage persistence later; no RVT writes in Phase 00. Preliminary SI metres for geometry; Revit internal feet at adapter boundary. No model changes, network calls or automatic command execution. Distinct TECTRA Roof Studio.tab identity avoids sharing existing TECTRA.tab.

## C02 amendment
Core version 0.1.1; lifecycle and service registry, 3D geometry contracts, protected component data, layered configuration, log retention and transaction status management now implemented at foundation level. Earlier description records C01 baseline; see updated contracts and ADR-0007. No runtime compatibility claim.

## RC01 amendment
Core version 0.1.2. See ADR-0008 for document-scoped transaction state policy, immutable geometry, service ownership and strict release authorization. No expansion into feature engines or UI implementation. Earlier ADRs remain historical and are superseded only where explicitly described.

## RC02 minor revision
ADR-0009 defines effective decision precedence for release verification only. Core version metadata 0.1.3; no changes to accepted foundation logic or contracts.


## Phase 01 C01 additive UI layer
`ui/application.py` owns read-only presentation services and settings using approved validation; `ui/window.py` binds the modal WPF shell. XAML shared resources; Ribbon entry points pass host UIApplication. No native writes, no changes to accepted public contracts. Deployment scripts separate from plugin. Core version remains 0.1.3; product 0.2.0.
