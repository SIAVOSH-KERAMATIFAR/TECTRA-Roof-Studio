"""Transform a byte-verified review artifact only on an explicit separate decision.
No approval is inferred from A-007/A-008 or candidate-preparation permission.
The management ledger is a trusted input, not a cryptographic signature.
"""
import argparse
import hashlib
import json
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from build_candidate import VERSION, EXT, AUTH, MANIFEST, dump, sha, files, archive, verify_package

SCOPE='controlled_disposable_project'
PREFIX='TECTRA_RoofStudio/'
URL=r'^https://github.com/SIAVOSH-KERAMATIFAR/TECTRA-Roof-Studio/pull/1#issuecomment-[0-9]+$'

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def decision(ledger,commit,archive_digest,marker_digest):
    if not isinstance(ledger,list): raise ValueError('Management ledger must be a list')
    if any(not isinstance(x,dict) or not isinstance(x.get('id'),str) for x in ledger): raise ValueError('Invalid decision')
    ids=[x['id'] for x in ledger]
    if len(set(ids))!=len(ids): raise ValueError('Duplicate decision identity')
    effective=[x for x in ledger if x.get('release_version')==VERSION and x.get('decision')!='authorize_next']
    if not effective: raise ValueError('No independent installation authorization')
    row=effective[-1]
    if (row.get('authority')!='independent_management' or row.get('phase')!='01' or
        row.get('decision') not in ('review','approve') or row.get('installation_authorized') is not True or
        row.get('conditions',{}).get('no_installation') is not False or row.get('scope')!=SCOPE or
        row.get('source_commit')!=commit or row.get('review_archive_sha256')!=archive_digest or
        row.get('review_marker_sha256')!=marker_digest or not re.fullmatch(URL,row.get('source',''))):
        raise ValueError('Latest independent decision does not authorize this exact reviewed package')
    if not re.fullmatch(r'[a-f0-9]{40}',commit) or any(not re.fullmatch(r'[a-f0-9]{64}',s) for s in (archive_digest,marker_digest)):
        raise ValueError('Malformed review identity')
    return row

def extract_review(path,dest):
    if dest.exists(): raise ValueError('Destination must be new')
    with zipfile.ZipFile(path) as z:
        if len(z.infolist())>1000 or sum(i.file_size for i in z.infolist())>100_000_000: raise ValueError('Review archive exceeds limit')
        seen=set()
        for i in z.infolist():
            n=i.filename
            if not n.startswith(PREFIX): raise ValueError('Unexpected archive root')
            rel=n[len(PREFIX):]; p=PurePosixPath(rel)
            if (not rel or p.as_posix()!=rel or p.is_absolute() or '..' in p.parts or '\\' in rel or ':' in rel or
                any(x.endswith(('.', ' ')) or re.search(r'[<>|?*"]',x) or re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\.|$)',x,re.I) for x in p.parts) or
                rel.lower() in seen or i.is_dir() or (i.external_attr>>16)&0o170000 not in (0,0o100000)):
                raise ValueError('Unsafe archive member')
            seen.add(rel.lower())
        for i in z.infolist():
            target=dest/i.filename[len(PREFIX):]; target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(z.read(i))
    verify_package(dest)

def prepare(review,ledger,dest):
    """Output is a new distribution. Original review bytes and ledger history retained."""
    review_digest=sha(review)
    extract_review(review,dest)
    release_path=dest/'releases/RELEASE_MANIFEST.json'
    assignment_path=dest/'project/CURRENT_ASSIGNMENT.json'
    ledger_path=dest/'project/MANAGEMENT_DECISIONS.json'
    ext=dest/EXT; marker_path=ext/'tectra-install.json'; auth_path=ext/AUTH
    release=read(release_path); original_auth=read(auth_path); previous=read(ledger_path)
    if release.get('version')!=VERSION or release.get('installation_authorized') is not False or release.get('approved') is not False or original_auth.get('installation_authorized') is not False or release.get('status')!='development_incomplete':
        raise ValueError('Only unapproved review candidate input accepted')
    commit=release['source_commit']; review_marker=sha(marker_path)
    if original_auth.get('source_commit')!=commit or not isinstance(previous,list) or ledger[:len(previous)]!=previous:
        raise ValueError('Review identity or management history mismatch')
    row=decision(ledger,commit,review_digest,review_marker)
    auth={'schema':1,'version':VERSION,'source_commit':commit,'installation_authorized':True,
          'authority':'independent_management','decision_id':row['id'],'scope':SCOPE,'decision_url':row['source'],
          'review_archive_sha256':review_digest,'review_marker_sha256':review_marker}
    dump(auth_path,auth); dump(ledger_path,ledger)
    assignment=read(assignment_path)
    assignment.update(id=row['id'],authorization='reviewed_controlled_install',source=row['source'],delivery_status='controlled_disposable_project_only')
    assignment['conditions']['no_installation']=False
    dump(assignment_path,assignment)
    release.update(status='release_candidate',installation_authorized=True,assignment_id=row['id'],
                   archive='TECTRA_RoofStudio_0.3.0_CONTROLLED.zip',scope=SCOPE,
                   review_archive_sha256=review_digest,review_marker_sha256=review_marker,
                   runtime_verification='Controlled disposable-project acceptance only; native Revit not yet verified')
    dump(release_path,release)
    marker=read(marker_path)
    marker['files']=[{'path':p.relative_to(ext).as_posix(),'sha256':sha(p)} for p in files(ext) if p!=marker_path]
    dump(marker_path,marker)
    # No executable payload byte is changed except authorization metadata and inventory.
    (dest/'START_HERE.md').write_text('TECTRA 0.3.0 CONTROLLED ACCEPTANCE ONLY\nIndependent decision: '+row['source']+'\nKeep Revit open; use START_TECTRA.bat, then reload pyRevit only on successful deployment. Disposable project only. Not final V1.\n',encoding='utf-8')
    (dest/MANIFEST).write_bytes(('\n'.join(sha(p)+'  '+p.relative_to(dest).as_posix() for p in files(dest) if p.relative_to(dest).as_posix()!=MANIFEST)+'\n').encode('utf-8'))
    verify_package(dest)
    return auth

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('review',type=Path); parser.add_argument('ledger',type=Path)
    parser.add_argument('destination',type=Path); parser.add_argument('--zip',type=Path,required=True)
    a=parser.parse_args()
    # A separately reviewed ledger must be supplied by management; never auto-generated.
    auth=prepare(a.review.resolve(),read(a.ledger),a.destination.resolve())
    print(json.dumps({'authorization':auth,'archive_sha256':archive(a.destination.resolve(),a.zip.resolve())},sort_keys=True))
