"""Stage a CI-only package; never alter or authorize the original release."""
import hashlib
import json
import os
from pathlib import Path
import shutil

repo = Path(__file__).resolve().parents[1]
src = repo / "TECTRA_RoofStudio"
fixture = Path(os.environ["RUNNER_TEMP"]) / "tectra-ci-only-package"
assert not fixture.exists()
inventory = json.loads((repo / "ci/migration_inventory.json").read_text(encoding="utf-8"))
original = {entry["path"]: entry["git_blob_sha1"] for entry in inventory["imported"]}
ext = "TECTRA_RoofStudio.extension"
marker = json.loads((src / ext / "tectra-install.json").read_text(encoding="utf-8-sig"))
payload = {ext + "/" + item["path"]: item["sha256"] for item in marker["files"]}
assert len(payload) == len(marker["files"])
assert {p.relative_to(src).as_posix() for p in (src / ext).rglob("*") if p.is_file()} == set(payload) | {ext + "/tectra-install.json"}
release = json.loads((src / "releases/RELEASE_MANIFEST.json").read_text(encoding="utf-8-sig"))
assignment = json.loads((src / "project/CURRENT_ASSIGNMENT.json").read_text(encoding="utf-8-sig"))
assert release["status"] == "development_incomplete" and release["installation_authorized"] is False
assert assignment["conditions"]["no_installation"] is True
assert release["version"] == marker["version"] == assignment["release_version"]
required = set(payload) | {ext + "/tectra-install.json", "installer/Deploy.ps1", "installer/Preflight.ps1", "installer/ProcessRunner.ps1", "installer/ProcessRunner.cs", "tests/test_deploy.ps1", "tests/test_rc04_c02.ps1", "tests/test_process_runner.ps1", "tests/test_workflow.ps1", "releases/RELEASE_MANIFEST.json", "project/CURRENT_ASSIGNMENT.json"}
assert required <= original.keys()
fixture.mkdir()
lines = []
for name in sorted(required):
    source = src / name
    data = source.read_bytes()
    assert hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() == original[name], name
    digest = hashlib.sha256(data).hexdigest()
    if name in payload:
        assert digest == payload[name], name
    target = fixture / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    lines.append(digest + "  " + name)
# A separate fixture-only manifest for the isolated behavioral probe.
# It is not the original distribution inventory and cannot authorize live installation.
(fixture / "releases/FILE_MANIFEST.sha256").write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
print(f"Verified {len(required)} original files, including {len(payload)} payload members. CI-only manifest generated outside checkout. Original distribution remains incomplete; live installation is forbidden.")
