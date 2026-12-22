"""Repository-only migration verification. Never replaces production package verification."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "TECTRA_RoofStudio"
INVENTORY = ROOT / "ci" / "migration_inventory.json"

def require(condition, message):
    if not condition:
        raise ValueError(message)

def git_blob(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()

def validate_rel(path):
    p = PurePosixPath(path)
    require(not p.is_absolute() and p.as_posix() == path and ".." not in p.parts
            and "\\" not in path and ":" not in path, "Unsafe inventory path")
    return p

def safe_file(root, relative):
    p = validate_rel(relative)
    current = root
    for part in p.parts:
        current = current / part
        require(not current.is_symlink() and not getattr(current, "is_junction", lambda: False)(),
                "Linked path refused: " + relative)
    require(current.is_file(), "Missing imported file: " + relative)
    return current

def verify(allow_incomplete=False, archive=None):
    data = json.loads(INVENTORY.read_text(encoding="utf-8"))
    require(data["schema"] == 1 and data["baseline"] == "0.2.6", "Unknown baseline")
    public = {row["path"]: row["git_blob_sha1"] for row in data["imported"]}
    external = {row["path"]: row["sha256"] for row in data["external"]}
    require(len(public) == len(data["imported"]) and len(external) == len(data["external"]),
            "Duplicate inventory path")
    require(not set(public) & set(external), "External evidence unexpectedly public")
    for path, digest in public.items():
        require(git_blob(safe_file(PACKAGE, path).read_bytes()) == digest, "Changed imported baseline: " + path)
    for path in external:
        p = validate_rel(path)
        require(not (PACKAGE / p).exists(), "External evidence present in public checkout: " + path)
    actual = {p.relative_to(PACKAGE).as_posix() for p in PACKAGE.rglob("*") if p.is_file()}
    require(actual == set(public), "Uninventoried package paths: " + str(sorted(actual ^ set(public))))
    pending = data["original_package_files"] - len(public) - len(external)
    require(pending == data["unclassified_or_pending"] and pending >= 0, "Inventory count mismatch")
    if archive:
        archive = Path(archive)
        require(hashlib.sha256(archive.read_bytes()).hexdigest() == data["baseline_archive_sha256"],
                "External baseline archive digest mismatch")
        with zipfile.ZipFile(archive) as z:
            require(z.testzip() is None, "External archive corrupt")
            for path, digest in external.items():
                require(hashlib.sha256(z.read("TECTRA_RoofStudio/" + path)).hexdigest() == digest,
                        "External evidence digest mismatch: " + path)
    complete = pending == 0 and data["public_migration_complete"] is True
    print(json.dumps({"imported": len(public), "external_references": len(external),
                      "pending": pending, "public_migration_complete": complete,
                      "external_bytes_verified_this_run": bool(archive)}, sort_keys=True))
    require(complete or allow_incomplete, "Migration incomplete; full release verification not authorized")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="Verify migrated subset only; never certify release completeness")
    parser.add_argument("--external-archive", type=Path)
    args = parser.parse_args()
    try:
        verify(args.allow_incomplete, args.external_archive)
    except (ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
        print("Migration verification FAILED: " + str(exc), file=sys.stderr)
        sys.exit(1)
