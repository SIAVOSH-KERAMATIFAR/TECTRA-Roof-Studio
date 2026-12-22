"""Reusable read-only release validator; CPython 3 developer tooling.
Checks artifact consistency and independently executes discovered tests by default.
An approval ledger is evidence of recorded decisions, not cryptographic authentication.
"""
from pathlib import Path
import argparse, csv, hashlib, io, json, re, sys, unittest, zipfile
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
REQUIRED=('START_HERE.md','README.md','project/MASTER_SPECIFICATION.md','project/PROJECT_STATE.json','project/CURRENT_ASSIGNMENT.md','project/CURRENT_ASSIGNMENT.json','project/HANDOFF.md','project/APPROVAL_HISTORY.md','project/MANAGEMENT_DECISIONS.json','project/SESSION_HISTORY.md','project/REQUIREMENTS_MATRIX.csv','project/DEVELOPMENT_PROTOCOL.md','architecture/ARCHITECTURE.md','architecture/decisions/ADR-0001-execution-engine.md','quality/KNOWN_ISSUES.md','quality/RESOLVED_ISSUES.md','quality/RUNTIME_VERIFICATION.md','quality/TEST_RESULTS.json','releases/CHANGELOG.md','releases/RELEASE_MANIFEST.json','reports/PHASE_REPORT.md')
def require(condition,message):
    if not condition: raise ValueError(message)
def safe_path(root,relative):
    root=Path(root).resolve()
    require(isinstance(relative,str) and bool(relative) and '\\' not in relative,'Invalid relative path')
    p=Path(relative); require(not p.is_absolute() and '..' not in p.parts and ':' not in relative,'Unsafe relative path: '+relative)
    target=root/p
    require(target.resolve().is_relative_to(root),'Path escapes root: '+relative)
    require(not any(x.is_symlink() for x in [target,*target.parents] if x!=root and x.is_relative_to(root)),'Symlink not permitted')
    return target

def load(root,relative): return json.loads(safe_path(root,relative).read_text(encoding='utf-8'))
def validate_results(results):
    tests=results['tests']; names=[t['name'] for t in tests]; require(len(names)==len(set(names)) and all(isinstance(n,str) and n for n in names),'Duplicate/invalid test names')
    statuses=Counter(t['status'] for t in tests); require(set(statuses)<= {'PASS','FAIL','ERROR','SKIP','EXPECTED_FAILURE','UNEXPECTED_SUCCESS'},'Unknown test status')
    expected={'passed':statuses['PASS'],'failed':statuses['FAIL']+statuses['ERROR']+statuses['UNEXPECTED_SUCCESS'],'skipped':statuses['SKIP']+statuses['EXPECTED_FAILURE']}
    for key,value in expected.items(): require(type(results[key]) is int and results[key]==value,'Test count mismatch: '+key)
    return expected

def _version(value): return isinstance(value,str) and bool(re.fullmatch(r'\d+\.\d+\.\d+',value))
def _phase(value): return isinstance(value,str) and bool(re.fullmatch(r'\d{2,}',value))
def _conditions(decision):
    conditions=decision.get('conditions',{})
    require(isinstance(conditions,dict),'Invalid management conditions')
    require(set(conditions)<= {'runtime_verified_required','phase_only','no_installation','next_phase_authorized'},'Unknown management condition')
    require(all(type(v) is bool for v in conditions.values()),'Invalid management condition value')
    return conditions

def effective_release_decisions(decisions):
    """Ledger order is precedence; scope is the exact (phase, release) pair.

    Every non-next decision supersedes the prior disposition AND invalidates
    its next permission. Only a fresh approval followed by fresh authorize_next
    can grant advancement. Other release/phase pairs do not interact.
    """
    effective={}
    for d in decisions:
        key=(d['phase'],d['release_version'])
        disposition,permission=effective.get(key,(None,None))
        if d['decision']=='authorize_next':
            permission=d if disposition is not None and disposition['decision']=='approve' else None
        else:
            disposition,permission=d,None
        effective[key]=(disposition,permission)
    return effective

def require_effective_next(decision,effective):
    disposition,permission=effective.get((decision['phase'],decision['release_version']),(None,None))
    require(disposition is not None and disposition['decision']=='approve','Phase-entry baseline lacks effective approval')
    require(permission is not None and permission['id']==decision['id'],'Superseded or revoked next-phase authorization')
    conditions=_conditions(decision)
    require(not conditions.get('phase_only') and conditions.get('next_phase_authorized',True),'Next-phase decision conditions prohibit advancement')
    approval_conditions=_conditions(disposition)
    require(not approval_conditions.get('phase_only') and approval_conditions.get('next_phase_authorized',True),'Baseline approval conditions prohibit advancement')
    return disposition

def validate_state(state,manifest,assignment,decisions):
    for k,j in [('current_phase','phase'),('release_version','version'),('phase_status','status'),('current_authorized_assignment_id','assignment_id'),('runtime_verification','runtime_verification')]: require(state[k]==manifest[j],'State/manifest mismatch: '+k)
    phase,version=manifest['phase'],manifest['version']
    require(_version(version) and _phase(phase),'Invalid version or phase')
    require(manifest['status'] in ('development_incomplete','release_candidate','approved','rejected'),'Invalid release status')
    require(type(manifest['approved']) is bool and manifest['approved']==(manifest['status']=='approved'),'Approval flag mismatch')
    require(assignment['id']==manifest['assignment_id'] and assignment['phase']==phase and assignment['release_version']==version,'Assignment mismatch')
    next_flag=state['next_phase_authorized']
    require(type(next_flag) is bool and assignment.get('next_phase_authorized') is next_flag and manifest.get('next_phase_authorized') is next_flag,'Contradictory next-phase authorization')
    require(isinstance(decisions,list) and all(isinstance(d,dict) for d in decisions),'Invalid decision ledger')
    ids=[d.get('id') for d in decisions]
    require(all(isinstance(x,str) and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',x)) for x in ids) and len(ids)==len(set(ids)),'Invalid/duplicate decision ID')
    by_id={d['id']:d for d in decisions}
    for d in decisions:
        require(d.get('authority')=='independent_management' and _phase(d.get('phase')) and _version(d.get('release_version')),'Invalid decision authority or association')
        require(d.get('decision') in ('continue','revise','review','approve','reject','stop','authorize_next'),'Invalid decision type')
        require(type(d.get('approved')) is bool and d['approved']==(d['decision']=='approve'),'Invalid approval flag in decision')
        conditions=_conditions(d)
        if d['decision']=='approve' and conditions.get('runtime_verified_required'):
            if d['phase']==phase and d['release_version']==version: require(manifest['runtime_verification'].startswith('VERIFIED'),'Approval runtime condition not satisfied')
            else: require(str(d.get('runtime_verification','')).startswith('VERIFIED'),'Historical approval runtime condition not documented')
        if d['decision']=='authorize_next': require(_phase(d.get('target_phase')) and int(d['target_phase'])==int(d['phase'])+1,'Invalid target phase')
    effective=effective_release_decisions(decisions)
    active=by_id.get(assignment['id']); require(active is not None,'Missing management authorization')
    kind=active['decision']; allowed={'continue':('continue','revise','authorize_next'),'review':('review',),'approved':('approve',),'stop':('reject','stop')}
    require(kind in allowed.get(assignment['authorization'],()),'Decision type does not authorize assignment')
    require((manifest['status']=='rejected')==(kind in ('reject','stop')),'Release rejection status inconsistent')
    if kind=='authorize_next':
        require_effective_next(active,effective)
    else:
        disposition,_=effective[(active['phase'],active['release_version'])]
        require(disposition is not None and disposition['id']==active['id'],'Superseded management decision')
    require(assignment.get('conditions',{})==_conditions(active),'Assignment conditions differ from decision')
    conditions=_conditions(active)
    if conditions.get('phase_only'): require(not next_flag and kind!='authorize_next','Phase-only restriction violated')
    if 'next_phase_authorized' in conditions and kind!='authorize_next': require(conditions['next_phase_authorized'] is next_flag,'Next-phase condition violated')
    if conditions.get('runtime_verified_required'): require(manifest['runtime_verification'].startswith('VERIFIED'),'Runtime condition not satisfied')
    if conditions.get('no_installation'): require(state.get('initial_installation')=='not_performed' and state.get('final_installation')=='not_performed','Installation condition violated')
    current_disposition,_=effective.get((phase,version),(None,None))
    if current_disposition is not None and current_disposition['decision'] in ('stop','reject'):
        require(active['id']==current_disposition['id'],'Current release has been stopped or rejected')
    approvals=[d for d,_ in effective.values() if d is not None and d['decision']=='approve']
    approved=[d for d in approvals if d['phase']==phase and d['release_version']==version]
    require(bool(approved)==manifest['approved'],'Independent approval record mismatch')
    last_phase,last_release=state['last_approved_phase'],state['last_approved_release']
    require((last_phase is None)==(last_release is None),'Incomplete approved baseline')
    if last_release is not None:
        require(any(d['release_version']==last_release and d['phase']==last_phase for d in approvals),'Approved baseline not recorded')
    if manifest['approved']:
        require(kind=='approve' and last_phase==phase and last_release==version,'Latest approved state mismatch')
    else:
        require(manifest.get('previous_baseline')==last_release,'Previous baseline mismatch')
        require(kind!='approve','Unapproved release cannot use approval assignment')
    source=assignment.get('authorized_from_release')
    if kind=='authorize_next':
        require(active['target_phase']==phase and active['phase']==last_phase and active['release_version']==last_release and source==last_release,'Invalid phase-entry authorization association')
        require(manifest.get('previous_development_version')==source,'Phase entry baseline mismatch')
    else:
        require(active['phase']==phase and source==active['release_version'],'Incorrect authorization association')
        if kind in ('continue','revise'):
            require(source==manifest.get('previous_development_version') and _version(source) and tuple(map(int,source.split('.')))<tuple(map(int,version.split('.'))),'Stale continuation authorization')
        else: require(source==version,'Stale release decision')
    if int(phase)>0:
        entry=by_id.get(assignment.get('phase_entry_authorization_id'))
        require(entry is not None and entry['decision']=='authorize_next' and entry.get('target_phase')==phase,'Missing phase-entry authorization')
        require_effective_next(entry,effective)
        if kind=='authorize_next': require(entry['id']==active['id'],'Phase-entry authorization reference differs from assignment')
        if last_phase==entry['phase']: require(last_release==entry['release_version'],'Stale phase-entry baseline')
        if not manifest['approved']: require(last_phase in (entry['phase'],phase),'Incoherent prior approved baseline')
    if next_flag:
        require(manifest['approved'] and last_phase==phase and last_release==version,'Next phase requires current approved baseline')
        next_decision=by_id.get(assignment.get('next_authorization_id'))
        require(next_decision is not None and next_decision['decision']=='authorize_next' and next_decision['phase']==phase and next_decision['release_version']==version,'Stale or missing next-phase authorization')
        require_effective_next(next_decision,effective)
        next_conditions=_conditions(next_decision)
        require(not next_conditions.get('phase_only') and next_conditions.get('next_phase_authorized',True),'Next-phase decision conditions prohibit advancement')
        if next_conditions.get('runtime_verified_required'): require(manifest['runtime_verification'].startswith('VERIFIED'),'Next-phase runtime condition not satisfied')
        if next_conditions.get('no_installation'): require(state.get('initial_installation')=='not_performed' and state.get('final_installation')=='not_performed','Next-phase installation condition violated')
    else: require(not assignment.get('next_authorization_id'),'Unexpected next-phase authorization reference')

def verify_checksums(root,relative):
    manifest=safe_path(root,relative); listed=set()
    for line in manifest.read_text(encoding='utf-8').splitlines():
        digest,path=line.split('  ',1); require(bool(re.fullmatch(r'[0-9a-f]{64}',digest)),'Invalid digest')
        p=safe_path(root,path); require(path not in listed,'Duplicate manifest entry: '+path)
        require(p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==digest,'Checksum mismatch: '+path); listed.add(path)
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc' and p!=manifest}
    require(actual==listed,'Manifest inventory mismatch: '+str(sorted(actual^listed)))
    return len(listed)

class RecordingResult(unittest.TextTestResult):
    def __init__(self,*args,**kwargs): super().__init__(*args,**kwargs); self.records=[]
    def _record(self,test,status): self.records.append({'name':test.id(),'status':status})
    def addSuccess(self,test): super().addSuccess(test); self._record(test,'PASS')
    def addFailure(self,test,err): super().addFailure(test,err); self._record(test,'FAIL')
    def addError(self,test,err): super().addError(test,err); self._record(test,'ERROR')
    def addSkip(self,test,reason): super().addSkip(test,reason); self._record(test,'SKIP')
    def addExpectedFailure(self,test,err): super().addExpectedFailure(test,err); self._record(test,'EXPECTED_FAILURE')
    def addUnexpectedSuccess(self,test): super().addUnexpectedSuccess(test); self._record(test,'UNEXPECTED_SUCCESS')
    def addSubTest(self,test,subtest,err):
        super().addSubTest(test,subtest,err)
        if err is not None: self._record(subtest,'FAIL' if issubclass(err[0],test.failureException) else 'ERROR')
def run_tests(root):
    stream=io.StringIO(); suite=unittest.TestLoader().discover(str(root/'tests'))
    result=unittest.TextTestRunner(stream=stream,verbosity=2,resultclass=RecordingResult).run(suite)
    records=sorted(result.records,key=lambda t:t['name']); status=Counter(t['status'] for t in records)
    data={'passed':status['PASS'],'failed':status['FAIL']+status['ERROR']+status['UNEXPECTED_SUCCESS'],'skipped':status['SKIP']+status['EXPECTED_FAILURE'],'tests':records}
    return data,stream.getvalue(),result.wasSuccessful()

def verify_specification(root):
    info=load(root,'project/SPECIFICATION_AMENDMENTS.json')
    raw=safe_path(root,'project/MASTER_SPECIFICATION.md').read_bytes()
    n=info['original_bytes']
    require(type(n) is int and 0<n<=len(raw),'Invalid original specification length')
    require(hashlib.sha256(raw[:n]).hexdigest()==info['original_sha256'],'Original specification changed')
    for amendment in info['amendments']:
        require(amendment['id'].encode() in raw[n:],'Amendment missing from specification')
    return True

def verify_continuation(root,manifest,rows):
    info=manifest.get('continuation_archive')
    if info is None:
        require(not manifest.get('previous_development_version'),'Continuation baseline archive not recorded')
        return
    p=safe_path(root,info['path'])
    require(p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==info['sha256'],'Continuation archive checksum mismatch')
    with zipfile.ZipFile(p) as z:
        require(z.testzip() is None,'Corrupt continuation archive')
        paths=[n for n in z.namelist() if n.endswith('/releases/RELEASE_MANIFEST.json')]
        require(len(paths)==1,'Ambiguous continuation manifest')
        old=json.loads(z.read(paths[0])); prefix=paths[0][:-len('releases/RELEASE_MANIFEST.json')]
        require(old['version']==manifest['previous_development_version']==info['version'] and old['phase']==info['phase'],'Continuation version/phase mismatch')
        previous=list(csv.DictReader(io.StringIO(z.read(prefix+'project/REQUIREMENTS_MATRIX.csv').decode('utf-8'))))
        new={r['requirement_id']:r for r in rows}
        for r in previous:
            require(r['requirement_id'] in new,'Previous requirement deleted')
            for k in ('description','responsible_module','phase'):
                require(r[k]==new[r['requirement_id']][k],'Previous requirement identity modified: '+r['requirement_id'])

def verify(root=ROOT,rerun=True):
    root=Path(root).resolve()
    for p in REQUIRED: require(safe_path(root,p).is_file() and safe_path(root,p).stat().st_size>0,'Missing/empty documentation: '+p)
    if (root/'project/SPECIFICATION_AMENDMENTS.json').exists(): verify_specification(root)
    state=load(root,'project/PROJECT_STATE.json'); manifest=load(root,'releases/RELEASE_MANIFEST.json'); assignment=load(root,'project/CURRENT_ASSIGNMENT.json'); ledger=load(root,'project/MANAGEMENT_DECISIONS.json')
    validate_state(state,manifest,assignment,ledger)
    for decision in ledger:
        if 'source' in decision:
            source=safe_path(root,decision['source']); require(source.is_file(),'Missing management decision source')
            if 'source_sha256' in decision: require(hashlib.sha256(source.read_bytes()).hexdigest()==decision['source_sha256'],'Management source checksum mismatch')
    if manifest['approved']: require(assignment['authorization']=='approved','Approved release assignment inconsistent')
    for p in ('START_HERE.md','project/HANDOFF.md','project/CURRENT_ASSIGNMENT.md','reports/PHASE_REPORT.md'):
        content=safe_path(root,p).read_text(encoding='utf-8'); require('Phase '+manifest['phase'] in content and manifest['version'] in content,'Stale release reference: '+p)
    if manifest['runtime_verification'].startswith('VERIFIED'):
        evidence=load(root,manifest['runtime_evidence']); require(evidence.get('environment') and evidence.get('tests') and evidence.get('result')=='PASS','Missing runtime evidence')
    else: require(manifest['runtime_verification'].startswith(('NOT TESTED','PARTIAL','FAILED')),'Unknown runtime verification')
    require((root/'architecture/MODULE_REGISTRY.json').read_bytes()==(root/'TECTRA_RoofStudio.extension/resources/modules.json').read_bytes(),'Module manifests differ')
    matrix=root/'project/REQUIREMENTS_MATRIX.csv'
    require(hashlib.sha256(matrix.read_bytes()).hexdigest()==manifest.get('requirements_matrix_sha256'),'Requirement traceability metadata modified')
    with matrix.open(encoding='utf-8',newline='') as f: rows=list(csv.DictReader(f))
    ids=[x['requirement_id'] for x in rows]; require(len(set(ids))==len(ids) and all(ids),'Duplicate/empty requirement ID')
    required_ids=manifest.get('required_requirement_ids',[]); require(required_ids and len(required_ids)==len(set(required_ids)) and set(required_ids)==set(ids),'Requirement traceability ID mismatch')
    for row in rows:
        require(_phase(row['phase']) and row['implementation_status'] in ('IMPLEMENTED','IN DEVELOPMENT','PLANNED','DEFERRED') and row['acceptance_status'] in ('NOT APPROVED','APPROVED'),'Invalid requirement metadata')
        require(all(row[k] for k in ('description','responsible_module','phase','implementation_status','source_files','verification_status','acceptance_status')),'Incomplete requirement '+row['requirement_id'])
        for p in row['source_files'].split(';'): require(safe_path(root,p.strip()).is_file(),'Missing source for '+row['requirement_id'])
        if row['acceptance_status']=='APPROVED': require(any(d is not None and d['decision']=='approve' and d['phase']==row['phase'] for d,_ in effective_release_decisions(ledger).values()),'Unapproved requirement marked approved')
    verify_continuation(root,manifest,rows)
    results=load(root,manifest['test_results']); validate_results(results)
    if manifest['approved'] or manifest['status']=='release_candidate': require(results['failed']==0,'Candidate or approved release has failures')
    if rerun:
        fresh,log,ok=run_tests(root)
        require(fresh=={k:results[k] for k in fresh},'Fresh tests differ from stored result:\n'+log)
        require(ok or manifest['status']=='development_incomplete','Fresh tests failed')
    count=verify_checksums(root,manifest['checksum_file'])
    return {'files':count,'requirements':len(rows),'tests_rerun':rerun,'test_counts':{k:results[k] for k in ('passed','failed','skipped')}}
if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',type=Path,default=ROOT); parser.add_argument('--metadata-only',action='store_true'); args=parser.parse_args()
    try: print('Release verification PASSED: '+json.dumps(verify(args.root,not args.metadata_only),sort_keys=True))
    except (ValueError,KeyError,OSError,TypeError) as e: print('Release verification FAILED: '+str(e),file=sys.stderr); sys.exit(1)
