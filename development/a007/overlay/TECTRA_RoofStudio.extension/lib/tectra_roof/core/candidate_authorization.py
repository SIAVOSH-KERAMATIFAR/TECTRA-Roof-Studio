"""Read-only installed-candidate gate. Requires reviewed authorization and real deployment evidence."""
import hashlib
import json
import os
import re
from tectra_roof.ui.inspection import inspect

def validate_authorization(record,version,marker_sha,evidence):
    if not isinstance(record,dict) or record.get('schema')!=1 or record.get('version')!=version:
        raise RuntimeError('Invalid candidate authorization')
    if record.get('installation_authorized') is not True or record.get('authority')!='independent_management' or record.get('scope')!='controlled_disposable_project':
        raise RuntimeError('Candidate installation has not been independently authorized')
    if not re.match(r'^[a-f0-9]{40}$',record.get('source_commit') or '') or not record.get('decision_id') or not re.match(r'^https://github.com/SIAVOSH-KERAMATIFAR/TECTRA-Roof-Studio/pull/1#issuecomment-[0-9]+$',record.get('decision_url') or ''):
        raise RuntimeError('Candidate review identity unavailable')
    if any(not re.match(r'^[a-f0-9]{64}$',record.get(k) or '') for k in ('review_archive_sha256','review_marker_sha256')):
        raise RuntimeError('Reviewed package digests missing')
    if evidence.get('status')!='installed' or evidence.get('version')!=version or evidence.get('installed_marker_sha256')!=marker_sha:
        raise RuntimeError('Verified installation evidence does not match candidate payload')

def assert_installed_candidate(extension,version,local):
    from tectra_roof.ui.errors import compatibility_evidence
    if version!='0.3.0' or inspect(extension,version)[0]['status']!='verified':
        raise RuntimeError('Installed candidate payload is incomplete or invalid')
    with open(os.path.join(extension,'resources','release_authorization.json'),'rb') as f:
        record=json.loads(f.read().decode('utf-8'))
    with open(os.path.join(extension,'tectra-install.json'),'rb') as f:
        marker_sha=hashlib.sha256(f.read()).hexdigest()
    validate_authorization(record,version,marker_sha,compatibility_evidence(local))
