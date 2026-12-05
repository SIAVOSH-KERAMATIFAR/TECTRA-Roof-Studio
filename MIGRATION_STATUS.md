# RC04 C02 migration — INCOMPLETE; DO NOT MERGE OR INSTALL

Independent management directive: PR #1 comment 7438691536. This is a staged public source migration, not an approved release. The original C02 package contains 196 files. The current inventory records 32 exact imported package files, 34 externally preserved evidence/archive files and 130 pending or unclassified files. The complete C02 archive and original local Git bundle remain preserved; see ci/migration_inventory.json for exact hashes and locations.

All four original installer services and three-case workflow probe source are now present, plus core services, contracts, original core tests and authorization metadata. Do not execute live deployment. The standalone runner smoke check succeeded at 91ab305e6200c4adfa11414b75694c223c6ee3a9, Actions run 47524022223, job 145686372454. This is not full installer or Revit verification. The new CI lane executes the original C02 runner test through the actual installer library and core tests only; full native fixture and workflow execution still requires the remaining source, payload, tests and package inventory.

The repository-only inventory verifier explicitly distinguishes a partial import from complete migration. It preserves original release verification requirements and does not change the production package manifest or safety gates. Original external bytes may be independently verified against the preserved C02 archive. Full release verification requires restoration of exact external files in a private isolated copy, not upload of private historical records.

Phase 01 remains unapproved; Phase 02 unauthorized. No user-side commands or installation requested.
