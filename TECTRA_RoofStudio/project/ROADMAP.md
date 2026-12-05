## 53. Mandatory development roadmap

### PHASE 00 — Core Architecture and Project Continuity

Implement:

- Valid extension skeleton.
- Central core architecture.
- Shared geometry contracts.
- Shared project contracts.
- Module registry.
- Version management.
- Configuration management.
- Central logging.
- Ownership contracts.
- Dependency-management foundations.
- Validation infrastructure.
- Transaction abstraction.
- Revit adapter foundation.
- UI framework contracts.
- Resource management foundations.
- Installation architecture.
- Testing infrastructure.
- Project Continuity System.
- Complete project documentation foundation.

Deliver the actual cumulative Phase 00 ZIP archive and Markdown phase report and direct chat report (A-001).

No user installation.

### PHASE 01 — UI Framework and Installation

Implement:

- Ribbon.
- Command routing.
- Dashboard.
- Shared UI framework.
- Design system.
- Icons.
- Settings workspace.
- Module status workspace.
- Diagnostic command.
- Basic Revit communication.
- Installer.
- Backup and rollback foundation.

This is the first planned user installation.

### PHASE 02 — Roof Boundary Geometry

Implement:

- Point-based boundaries.
- Edge-based boundaries.
- Model-line selection.
- Floor boundary extraction.
- Existing roof input foundation.
- Supported curve extraction.
- Irregular polygon handling.
- Closed-boundary validation.
- Boundary persistence.
- Geometry preview foundation.

No user installation.

### PHASE 03 — Roof Surface and Fillet Engine

Implement:

- Corner elevations.
- Edge elevations.
- Internal control points.
- Planarity detection.
- Surface generation.
- Warped and segmented surfaces.
- Virtual Corner system.
- Fillet calculations.
- Tangent elevation mapping.
- Multiple roof patches.
- Stepped roof geometry.
- Architectural roof generation.
- Roof editing.

No user installation.

### PHASE 04 — Structural Layout

Implement:

- Roof selection.
- Support selection.
- Existing column selection.
- Frame direction.
- Structural frame planes.
- Variable spans.
- Target spacing.
- Roof intersections.
- Support validation.
- Headroom validation.
- Transfer-member requirement detection.

No user installation.

### PHASE 05 — Primary Structure

Implement:

- Warren trusses.
- Pratt trusses.
- Howe trusses.
- Variable-depth trusses.
- Adaptive top chords.
- Configurable bottom chords.
- Structural profiles.
- Primary beams.
- Transfer members.
- Column generation.
- Column materials.
- Column finish layers.
- Structural ownership.

No user installation.

### PHASE 06 — Secondary Structure

Implement:

- Purlins.
- Secondary beams.
- Perimeter beams.
- Curved and segmented edge members.
- Roof bracing.
- Vertical bracing.
- Bottom chord restraints.
- Tie members.
- Member orientation.
- Structural topology validation.

No user installation.

### PHASE 07 — Connection Library

Implement:

- Parametric connection architecture.
- Truss member joints.
- Truss-to-column connections.
- Truss splices.
- Beam connections.
- Column bases.
- Purlin cleats.
- Purlin splices.
- Bracing connections.
- Perimeter connections.
- Connection editing.
- Connection validation.
- Detail representations.

No user installation.

### PHASE 08 — Roof Assembly and Clerestory

Implement:

- Standing-seam roof assembly.
- Insulation.
- Air and vapor layers.
- Liner sheets.
- Roof clips.
- Flashings.
- Eaves.
- Gutters.
- Movement interfaces.
- Clerestory geometry.
- Glazing supports.
- Roof-to-structure connections.
- Editable layer manager.

No user installation.

### PHASE 09 — Documentation and Construction Details

Implement:

- Structural roof plans.
- Structural sections.
- Connection details.
- Roof construction sections.
- Clerestory details.
- Eaves details.
- Column base details.
- Tags.
- Material schedules.
- Member schedules.
- Connection schedules.
- 1:50 documentation.
- 1:20, 1:10, and 1:5 detail support.

No user installation.

### PHASE 10 — Safe Editing and Independent Updates

Complete:

- Existing system editing.
- Dependency-aware regeneration.
- Selected-module updates.
- Manual modification preservation.
- Duplicate prevention.
- Ownership validation.
- Project persistence.
- Configuration migration.
- Advanced backup.
- Rollback.
- Regression protection.

Foundational ownership, transaction safety, and version management must already exist in earlier phases.

No user installation.

### PHASE 11 — Final Integration and Release

Perform:

- Full integration.
- Comprehensive regression testing.
- Architecture review.
- Geometry review.
- Connection review.
- Documentation review.
- UI consistency review.
- Installer review.
- Performance review.
- Compatibility review.
- Diagnostic verification.
- Continuity verification.
- Final packaging.

This is the second planned user installation.

---

## 54. Phase acceptance criteria

| Phase | Principal acceptance criteria |
|---|---|
| 00 | Stable modular core, contracts, registry, continuity system, test infrastructure |
| 01 | Installable core, visible Ribbon, usable dashboard, basic API communication |
| 02 | Correct irregular boundary extraction and definition |
| 03 | Correct elevation mapping, fillets, and supported surface generation |
| 04 | Correct frame placement and actual span detection |
| 05 | Adaptive primary structure with valid support geometry |
| 06 | Coordinated secondary structure and geometric bracing connectivity |
| 07 | Correctly positioned and independently editable connections |
| 08 | Coordinated roof layers, clerestory, and construction interfaces |
| 09 | Traceable and useful architectural structural documentation |
| 10 | Safe regeneration, ownership preservation, duplicate prevention |
| 11 | Integrated installable release with documented verification status |

Every phase must also pass the applicable documentation and project continuity checks.

A phase may receive source-code approval while runtime verification remains pending.

Do not hide that distinction.

---



Actual status: Phase 00 CHECKPOINT 02 incomplete; all later phases unauthorized. No independent approval.
