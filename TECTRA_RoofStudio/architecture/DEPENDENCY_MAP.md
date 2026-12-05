# Dependency map
Core version/validation independent; config -> version, validation; registry -> version; project -> version; adapter injected DB; transactions -> backend contract; router -> injected command.

Feature dependency DAG (proposed, all planned):
- M01 Roof Boundary Geometry: none (Phase 02)
- M02 Roof Surface Designer: M01, M03 (Phase 03)
- M03 Fillet and Curved Boundary Engine: M01 (Phase 03)
- M04 Structural Layout: M02 (Phase 04)
- M05 Truss Designer: M04 (Phase 05)
- M06 Primary Beam Designer: M04 (Phase 05)
- M07 Secondary Beam and Purlin Designer: M02, M05, M06 (Phase 06)
- M08 Bracing and Stability Layout: M05, M06, M10 (Phase 06)
- M09 Perimeter Beam Designer: M02, M04 (Phase 06)
- M10 Column Designer: M04 (Phase 05)
- M11 Connection Designer: M05, M06, M07, M08, M09, M10 (Phase 07)
- M12 Roof Assembly Designer: M02, M07 (Phase 08)
- M13 Clerestory Designer: M02, M12 (Phase 08)
- M14 Construction Detail Library: M11, M12, M13 (Phase 09)
- M15 Documentation and Schedules: M14 (Phase 09)
- M16 Editing and Regeneration: M15 (Phase 10)
- M17 Project Diagnostics: none (Phase 01)
- M18 Future Extension Modules: none (Phase 12)

M18 is a future extension placeholder beyond the 00-11 roadmap. Dependencies are proposed, not independently approved; module availability is false until implemented and dependencies available.
