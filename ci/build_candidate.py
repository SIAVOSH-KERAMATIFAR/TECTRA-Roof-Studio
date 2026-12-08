"""Build the exact, versioned A007 review candidate. Not an authorization tool.

All distributable bytes are inventoried. Original migrated bytes stay unchanged in
the repository. No release approval can be issued by this program.
"""
import argparse
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from verify_migration import verify, safe_file, git_blob

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'TECTRA_RoofStudio'
DEV=ROOT/'development/a007'
EXT='TECTRA_RoofStudio.extension'
VERSION='0.3.0'
MANIFEST='releases/FILE_MANIFEST.sha256'
AUTH='resources/release_authorization.json'
BUTTON='TECTRA Roof Studio.tab/Roof Studio.panel/Roof and Trusses.pushbutton'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes((json.dumps(value,indent=2,sort_keys=True,ensure_ascii=True)+'\n').encode('ascii'))
def files(root): return sorted((p for p in root.rglob('*') if p.is_file()),key=lambda p:p.relative_to(root).as_posix())
def patch(path,old,new,count=1):
    raw=path.read_bytes(); a=old.encode('utf-8'); b=new.encode('utf-8')
    if raw.count(a)!=count: raise ValueError('Unexpected patch anchor: '+str(path.name)+' '+old[:60])
    path.write_bytes(raw.replace(a,b))
def copy(source,target):
    if source.is_symlink() or not source.is_file(): raise ValueError('Unsafe source')
    target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(source,target)
def source_commit():
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    expected=os.environ.get('EXPECTED_SOURCE_COMMIT')
    if expected and commit!=expected: raise ValueError('Candidate source is not exact expected head')
    if subprocess.check_output(['git','status','--porcelain','--untracked-files=all'],cwd=ROOT,text=True).strip():
        raise ValueError('Modified or untracked candidate inputs')
    return commit

def build(dest):
    if dest.exists() or dest.is_relative_to(ROOT): raise ValueError('Use a new directory outside the checkout')
    verify(True)
    inv=json.loads((ROOT/'ci/migration_inventory.json').read_text(encoding='utf-8'))
    auth=json.loads((DEV/'authorization.json').read_text(encoding='utf-8'))
    if auth['installation_authorized'] is not False or auth['release_approved'] is not False:
        raise ValueError('Review builder cannot create approved release')
    commit=source_commit()
    # Strict source inventory, including old tests and documents, with provenance.
    dest.mkdir(parents=True)
    for entry in inv['imported']:
        rel=entry['path']; p=safe_file(BASE,rel)
        if git_blob(p.read_bytes())!=entry['git_blob_sha1']: raise ValueError('Baseline mismatch')
        copy(p,dest/rel)
    ext=dest/EXT
    for p in files(DEV/'overlay'/EXT):
        rel=p.relative_to(DEV/'overlay'/EXT)
        if (ext/rel).exists(): raise ValueError('Overlay would overwrite baseline')
        copy(p,ext/rel)
    copy(DEV/'installer_overlay/installer/Deploy.ps1',dest/'installer/Deploy.ps1')
    for p in files(DEV/'tests'):
        copy(p,dest/'tests/a007'/p.relative_to(DEV/'tests'))
    copy(ROOT/'ci/candidate_tests/test_candidate_manifest.py',dest/'tests/a007/test_candidate_manifest.py')
    copy(ROOT/'ci/test_installer_identity.ps1',dest/'tests/test_installer_identity.ps1')
    copy(ROOT/'ci/migration_inventory.json',dest/'project/ORIGINAL_MIGRATION_INVENTORY.json')
    copy(DEV/'authorization.json',dest/'project/A007_DEVELOPMENT_AUTHORIZATION.json')
    copy(ROOT/'development/a008/authorization.json',dest/'project/A008_DEVELOPMENT_AUTHORIZATION.json')
    copy(ROOT/'development/a008/V1_ACCEPTANCE_MATRIX.json',dest/'project/V1_ACCEPTANCE_MATRIX.json')
    copy(ROOT/'development/a008/V1_ISSUES.json',dest/'quality/V1_ISSUES.json')
    lib=ext/'lib/tectra_roof'
    patch(lib/'ui/application.py',"PRODUCT_VERSION='0.2.6'","PRODUCT_VERSION='0.3.0'")
    patch(lib/'ui/application.py',"Planned feature. No design generation is available in Phase 01.","Use Roof and Trusses on the ribbon for the limited architectural candidate. Remaining workspace functions are planned.")
    patch(lib/'ui/application.py',"No model operations are enabled.","Dashboard is read-only. Roof and Trusses requires reviewed installation; architectural geometry is not engineering certification.")
    patch(lib/'ui/window.py',"Phase 01 / compatibility checkpoint","0.3.0 / architectural candidate")
    patch(lib/'ui/inspection.py',"BUTTONS=('Open Roof Studio','System Manager','Run Diagnostics','Settings')","BUTTONS=('Open Roof Studio','System Manager','Run Diagnostics','Settings','Roof and Trusses')")
    patch(lib/'ui/inspection.py',"BASE=('resources/modules.json',","BASE=('resources/release_authorization.json','resources/architectural_capabilities.json','resources/modules.json',")
    # Keep exported diagnostics compatible with the installer's fixed safe reasons.
    patch(lib/'ui/errors.py',"_FAILURE_REASONS = (","_FAILURE_REASONS = ('Expected tree identity invalid', 'Verified tree identity changed', 'Recovery move identity changed', 'Backup destination occupied unexpectedly', 'Unresolved TECTRA model operation; independent recovery review required', ")
    patch(lib/'ui/errors.py',"_FAILURE_IDS = (","_FAILURE_IDS = ('TREE_IDENTITY_INVALID', 'TREE_IDENTITY_CHANGED', 'RECOVERY_MOVE_IDENTITY_CHANGED', 'BACKUP_DESTINATION_OCCUPIED', 'MODEL_OPERATION_UNRESOLVED', ")
    # Candidate-only correction: keep the original migration bytes unchanged.
    patch(dest/'tests/verify_release.py',"def verify_checksums(root,relative):\n","def verify_checksums(root,relative):\n    root=Path(root).resolve()\n")
    patch(dest/'tests/verify_release.py',"        p=safe_path(root,path); require(path not in listed,'Duplicate manifest entry: '+path)","        p=safe_path(root,path); require(p!=manifest,'Manifest cannot list itself'); require(path not in listed,'Duplicate manifest entry: '+path)")
    # Candidate adds one real command; the original four-command regression remains intact in the migration tree.
    patch(dest/'tests/test_phase01_payload.py',"self.assertEqual(len(buttons),4)","self.assertEqual(len(buttons),5)")
    deploy=dest/'installer/Deploy.ps1'
    patch(deploy,"version='0.2.6'","version='0.3.0'",2)
    # Require the runtime authorization record to agree with the existing independent
    # management ledger, not merely a permissive release flag.
    anchor="    if ($authorized.Count -ne 1 -or !$effective.Count -or $effective[-1].id -cne $assignment.id) {throw 'Independent controlled installation authorization unavailable'}"
    extra="""
    if ($release.version -ceq '0.3.0') {
        $authPath=Join-Path $Root 'TECTRA_RoofStudio.extension/resources/release_authorization.json'
        Assert-PlainPath $authPath
        if (!(Test-Path -LiteralPath $authPath -PathType Leaf) -or (Get-Item -LiteralPath $authPath).Length -gt 16384) {throw 'Candidate authorization missing'}
        $candidate=Get-Content -LiteralPath $authPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($candidate.schema -ne 1 -or $candidate.version -cne $release.version -or $candidate.source_commit -cne $release.source_commit -or $candidate.source_commit -cnotmatch '^[a-f0-9]{40}$' -or $candidate.installation_authorized -isnot [bool] -or !$candidate.installation_authorized -or $candidate.authority -cne 'independent_management' -or $candidate.decision_id -cne $assignment.id -or $candidate.scope -cne 'controlled_disposable_project' -or $authorized[0].source_commit -cne $candidate.source_commit -or $authorized[0].scope -cne $candidate.scope -or $candidate.decision_url -cnotmatch '^https://github.com/SIAVOSH-KERAMATIFAR/TECTRA-Roof-Studio/pull/1#issuecomment-[0-9]+$' -or $authorized[0].source -cne $candidate.decision_url -or $candidate.review_archive_sha256 -cnotmatch '^[a-f0-9]{64}$' -or $candidate.review_marker_sha256 -cnotmatch '^[a-f0-9]{64}$' -or $candidate.review_archive_sha256 -cne $authorized[0].review_archive_sha256 -or $candidate.review_marker_sha256 -cne $authorized[0].review_marker_sha256 -or $candidate.review_archive_sha256 -cne $release.review_archive_sha256 -or $candidate.review_marker_sha256 -cne $release.review_marker_sha256) {throw 'Reviewed candidate authorization mismatch'}
    }
"""
    patch(deploy,anchor,anchor+extra)
    marker=json.loads((ext/'tectra-install.json').read_text(encoding='utf-8-sig'))
    if marker['version']!='0.2.6': raise ValueError('Unexpected original marker')
    marker['version']=VERSION
    release=json.loads((dest/'releases/RELEASE_MANIFEST.json').read_text(encoding='utf-8-sig'))
    release.update(version=VERSION,archive='TECTRA_RoofStudio_0.3.0_REVIEW_ONLY.zip',
                   status='development_incomplete',approved=False,installation_authorized=False,
                   assignment_id='A007-0.3.0-DEVELOPMENT',source_commit=commit,
                   runtime_verification='NOT TESTED IN REVIT; blocked review candidate',
                   candidate_kind='architectural_vertical_slice',next_phase_authorized=True,
                   report='reports/CANDIDATE_REVIEW.md',test_results='quality/CANDIDATE_VERIFICATION_CONTRACT.json')
    dump(dest/'releases/RELEASE_MANIFEST.json',release)
    report=dest/'reports/CANDIDATE_REVIEW.md'
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_bytes((' # TECTRA 0.3.0 review candidate\n\nSource: '+commit+'\n\nInstallation blocked. No Revit runtime or engineering certification. See CANDIDATE_FIRST_USE.md. Original migration remains incomplete; the original archive inventory is in project/ORIGINAL_MIGRATION_INVENTORY.json. CI results must be verified against this source commit and artifact digest.\n').lstrip().encode('utf-8'))
    dump(dest/'quality/CANDIDATE_VERIFICATION_CONTRACT.json',{'source_commit':commit,'status':'execution_evidence_external_to_package','required_windows_cases':45,'additional_identity_cases':4,'offline_suite':'ci/test_integrated_candidate.py','workflow':'.github/workflows/a007-integrated-candidate.yml','native_revit':'not_tested','installation_authorized':False})
    assignment=json.loads((dest/'project/CURRENT_ASSIGNMENT.json').read_text(encoding='utf-8-sig'))
    assignment.update(id=release['assignment_id'],release_version=VERSION,authorization='development_only',
                      delivery_status='review_candidate_installation_blocked',next_phase_authorized=True,
                      source='project/A007_DEVELOPMENT_AUTHORIZATION.json')
    assignment['conditions'].update(no_installation=True,phase_only=False,next_phase_authorized=True)
    dump(dest/'project/CURRENT_ASSIGNMENT.json',assignment)
    # The historic ledger is preserved verbatim. This is a developer record,
    # deliberately NOT an independent management approval.
    dump(ext/AUTH,{'schema':1,'version':VERSION,'source_commit':commit,
                   'installation_authorized':False,'authority':'developer',
                   'decision_id':assignment['id'],'scope':'development_only','decision_url':None})
    caps={'schema':1,'version':VERSION,'source_commit':commit,'runtime':'not_tested',
          'entrypoint':BUTTON+'/script.py','modules':[
          {'id':'M01','status':'partial','source':['modules/roof_design.py']},
          {'id':'M02','status':'partial','depends':['M01','M03'],'source':['modules/design_plan.py','modules/owned_roof.py','adapters/architectural_writer.py']},
          {'id':'M03','status':'partial','depends':['M01'],'source':['modules/roof_design.py']},
          {'id':'M04','status':'partial','depends':['M02'],'source':['modules/frame_layout.py','modules/input_controls.py']},
          {'id':'M05','status':'partial','depends':['M04'],'source':['modules/frame_layout.py','modules/profile_rules.py','adapters/architectural_writer.py']},
          {'id':'M06','status':'partial','source':['modules/independent_beams.py','adapters/architectural_writer.py']},
          {'id':'M07','status':'partial','depends':['M02','M05'],'source':['modules/secondary_system.py']},
          {'id':'M08','status':'partial','depends':['M05'],'source':['modules/supplemental.py','adapters/architectural_writer.py']},
          {'id':'M09','status':'partial','depends':['M05'],'source':['modules/supplemental.py']},
          {'id':'M10','status':'partial','depends':['M04'],'source':['modules/column_layout.py','adapters/architectural_writer.py']},
          {'id':'M11','status':'partial','depends':['M05'],'source':['modules/connection_joint.py','modules/connection_library.py','modules/independent_connections.py','adapters/architectural_writer.py']},
          {'id':'M12','status':'partial','depends':['M02'],'source':['modules/roof_assembly.py','adapters/architectural_writer.py']},
          {'id':'M13','status':'partial','depends':['M02'],'source':['modules/secondary_system.py']},
          {'id':'M15','status':'partial','depends':['M02','M05'],'source':['modules/quantity_preview.py','modules/system_lifecycle.py','adapters/architectural_writer.py']},
          {'id':'M16','status':'partial','depends':['M02','M05'],'source':['modules/system_lifecycle.py','adapters/architectural_writer.py']}]}
    for module in caps['modules']:
        for p in module['source']:
            if not (lib/p).is_file(): raise ValueError('Capability dependency absent')
    dump(ext/'resources/architectural_capabilities.json',caps)
    # Explicitly keep planned lifecycle statuses until actual native module
    # initialization is implemented; the separate capability registry is factual.
    for p in files(ext):
        if p.suffix=='.py': ast.parse(p.read_bytes(),filename=p.name)
    marker['files']=[{'path':p.relative_to(ext).as_posix(),'sha256':sha(p)} for p in files(ext) if p.name!='tectra-install.json']
    dump(ext/'tectra-install.json',marker)
    copy(DEV/'CANDIDATE_FIRST_USE.md',dest/'CANDIDATE_FIRST_USE.md')
    # Historical docs are retained, but this root notice takes precedence.
    (dest/'START_HERE.md').write_bytes(('TECTRA Roof Studio 0.3.0 — REVIEW ONLY / INSTALLATION BLOCKED\nSource commit: '+commit+'\nRead CANDIDATE_FIRST_USE.md. Do not copy extension files manually or bypass release checks.\nHistorical documents describe the original 0.2.6 baseline.\n').encode('utf-8'))
    (dest/MANIFEST).write_bytes(('\n'.join(sha(p)+'  '+p.relative_to(dest).as_posix() for p in files(dest) if p.relative_to(dest).as_posix()!=MANIFEST)+'\n').encode('utf-8'))
    # All actual package files covered, not the earlier CI fixture-only subset.
    verify_package(dest)
    return commit

def verify_package(dest):
    actual={p.relative_to(dest).as_posix():sha(p) for p in files(dest) if p.relative_to(dest).as_posix()!=MANIFEST}
    expected={}
    for line in (dest/MANIFEST).read_text(encoding='utf-8').splitlines():
        digest,name=line.split('  ',1)
        if name in expected: raise ValueError('Duplicate manifest')
        expected[name]=digest
    if actual!=expected: raise ValueError('Full package manifest mismatch')
    ext=dest/EXT
    sys.path.insert(0,str(ext/'lib'))
    try:
        from tectra_roof.ui.inspection import inspect
        from tectra_roof.ui.application import PRODUCT_VERSION
        if PRODUCT_VERSION!=VERSION or inspect(str(ext),VERSION)[0]['status']!='verified':
            raise ValueError('Integrated extension inventory or structure invalid')
    finally: sys.path.pop(0)
    return len(actual)

def archive(dest,path):
    if path.exists() or path.is_relative_to(dest): raise ValueError('Archive path must be new and outside package')
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for p in files(dest):
            info=zipfile.ZipInfo('TECTRA_RoofStudio/'+p.relative_to(dest).as_posix(),(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED; info.external_attr=0o100644<<16
            z.writestr(info,p.read_bytes())
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None: raise ValueError('Archive CRC failed')
        if {n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()}!={'TECTRA_RoofStudio/'+p.relative_to(dest).as_posix():sha(p) for p in files(dest)}:
            raise ValueError('Archive bytes differ from package')
    return sha(path)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('destination',type=Path)
    parser.add_argument('--zip',type=Path,required=True)
    args=parser.parse_args()
    dest=args.destination.resolve(); out=args.zip.resolve()
    commit=build(dest)
    print(json.dumps({'source_commit':commit,'version':VERSION,'archive_sha256':archive(dest,out),'manifest_sha256':sha(dest/MANIFEST),'payload_marker_sha256':sha(dest/EXT/'tectra-install.json'),'installation_authorized':False,'package_files':len(files(dest))},sort_keys=True))
