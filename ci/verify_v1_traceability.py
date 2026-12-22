"""Validate all original requirement identities and referenced current paths."""
import csv,hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def main():
    m=json.loads((ROOT/'development/a008/V1_ACCEPTANCE_MATRIX.json').read_text(encoding='utf-8'))
    original=ROOT/m['source']
    if hashlib.sha256(original.read_bytes()).hexdigest()!=m['source_sha256']: raise ValueError('Original requirements matrix changed')
    with original.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    ids=[r['requirement_id'] for r in rows]; current=[r['id'] for r in m['records']]
    if len(ids)!=119 or current!=ids or len(set(current))!=len(current): raise ValueError('Requirement coverage mismatch')
    issues=json.loads((ROOT/'development/a008/V1_ISSUES.json').read_text(encoding='utf-8'))
    valid={x['id'] for x in issues['issues']}
    if m['final_release_approved'] is not False: raise ValueError('Unreviewed release claim')
    for record in m['records']:
        if record['issue'] not in valid or record['acceptance']!='NOT_APPROVED_FOR_V1': raise ValueError('Unreviewed requirement approval')
        for path in record['implementation_source']+record['applicable_test_files']+record['historical_source']:
            if not (ROOT/path).is_file(): raise ValueError('Missing traceable source '+path)
    print('PASS 119/119 original requirement identities; no completion asserted')
if __name__=='__main__': main()
