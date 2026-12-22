# Shared-column host acceptance — prepared, unexecuted

Use a separately authorized disposable Revit 2027 project. Record the Revit build, pyRevit and IronPython versions, family/type names and type UniqueIds from this project. Record actual element UniqueIds in the evidence table at each step. Freshly opened copies must use the same saved document. Project names and local filesystem paths are unnecessary.

## Fixture

Use an owned structural column family with a horizontal top at +4.000 m and an integral, positive-area horizontal ledge at +3.000 m. Use two independently owned horizontal primary steel beams in different systems with flat undersides. Place beam A on the column top and beam B on its lower ledge, each giving a 0.100 m by 0.100 m overlapping patch. Keep all remaining solid volumes disjoint. Use a separate owned transfer beam and primary support for C16 with the same target patch. Load a detailed steel connection type compatible with each ordered pair. Record its exact family/type identifier and subelement count. A type that cuts or changes a protected source is a refusal case.

| Stage | Record before and after |
|---|---|
| C15 and C16 | Column/support UID, carried UID, their system and component IDs, handler UID/type and connected IDs, storage UID, fingerprints, seat elevation and patch. Expected patch 0.0100 m², within fixture measurement precision. |
| C17 creation | Capture C15 evidence and column ownership first. Connect beam B at the lower ledge. Confirm two handler UIDs with the same column UID, distinct carried UIDs and the original C15 fingerprint and membership. |
| Negative interface | Move a copy of the test beam into side-only contact. Expect refusal before commit, with identical handler inventory and source ownership. |
| Save, close and reopen | Resolve all recorded UIDs. Recheck geometry, tags, native membership and storage, including one owner for the shared column. Delete only the C17 system through the command. Confirm removal of its handler/storage and survival of the column, both beams and original C15 handler/storage with unchanged fingerprints. Save and reopen again. |

Capture failures and rollback outcomes separately. A refusal with an incompatible loaded family is not a successful positive case. These checks establish BIM geometry and model ownership only. Load capacity requires independent structural review.
