import unittest, math, copy, tempfile, shutil, json, hashlib, csv
from pathlib import Path
from test_checkpoint02 import g, registry, transactions, FakeDoc, FakeDB, FakeTx, ROOT
from tectra_roof.adapters.revit import RevitAdapter
import verify_release as vr

class GeometryImmutability(unittest.TestCase):
    def setUp(self):
        p=[g.Point(0,0,0),g.Point(1,0,0),g.Point(1,1,0),g.Point(0,1,0)]
        self.lines=[g.Segment(p[i],p[(i+1)%4]) for i in range(4)]
        self.boundary=g.Boundary(self.lines)
    def test_segment_mutation(self):
        with self.assertRaises(AttributeError): self.lines[0].end=self.lines[0].start
        self.assertEqual(self.boundary.segments[0].length(),1)
    def test_boundary_aliasing(self):
        self.lines.clear(); self.assertEqual(len(self.boundary.segments),4)
        with self.assertRaises(AttributeError): self.boundary.segments=()
    def test_arc_parameters_endpoints(self):
        a=g.Arc(g.Point(0,0,0),g.Vector(1,0,0),g.Vector(0,1,0),2,math.pi/2)
        for k,v in [('radius',0),('sweep',0),('end',a.start),('frame',None)]:
            with self.assertRaises(AttributeError): setattr(a,k,v)
        self.assertEqual(a.end.xyz(),a.at(1).xyz())
    def test_frame_mutation(self):
        f=g.Frame(g.Point(0,0,0),g.Vector(1,0,0),g.Vector(0,1,0))
        with self.assertRaises(AttributeError): f.x=f.y
        with self.assertRaises(AttributeError): del f.origin
    def test_surface_and_elevation(self):
        c=g.ElevationConstraint(0,2); s=g.Surface(self.boundary,[0,1,2,1],c)
        with self.assertRaises(AttributeError): s.elevations=(9,)*4
        with self.assertRaises(AttributeError): c.maximum=-1
        with self.assertRaises(ValueError): g.ElevationConstraint(2,1)
        with self.assertRaises(ValueError): g.Surface(self.boundary,[0,1,3,1],c)

class GroupDB(FakeDB):
    def __init__(self,child): self.child=child; self.parent=FakeTx()
    def Transaction(self,d,n): return self.child
    def TransactionGroup(self,d,n): return self.parent

def adapter(doc,db,check=lambda:True): return RevitAdapter(doc,db,context_check=check)
class TransactionCoordination(unittest.TestCase):
    def test_pending_child_parent_recovery(self):
        child=FakeTx(commit='Pending'); db=GroupDB(child); a=adapter(FakeDoc(),db)
        with self.assertRaises(transactions.TransactionPendingError):
            transactions.execute(a.group(),'group',lambda: transactions.execute(a.transaction(),'child',lambda:1))
        child.state='RolledBack'; self.assertEqual(a.release_resolved(),0)
        self.assertEqual(db.parent.events,['start','rollback','dispose'])
    def test_pending_child_commits_still_abort_parent(self):
        child=FakeTx(commit='Pending'); db=GroupDB(child); a=adapter(FakeDoc(),db)
        with self.assertRaises(transactions.TransactionPendingError):
            transactions.execute(a.group(),'group',lambda: transactions.execute(a.transaction(),'child',lambda:1))
        child.state='Committed'; self.assertEqual(a.release_resolved(),0)
        self.assertEqual(db.parent.events,['start','rollback','dispose'])
    def test_same_document_blocks(self):
        doc=FakeDoc(); t=FakeTx(commit='Pending'); a=adapter(doc,FakeDB(t)); second=FakeTx(); b=adapter(doc,FakeDB(second))
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.transaction(),'first',lambda:1)
        with self.assertRaises(RuntimeError): transactions.execute(b.transaction(),'second',lambda:2)
        self.assertEqual(second.events,[]); t.state='RolledBack'; self.assertEqual(b.release_resolved(),0)
        self.assertEqual(transactions.execute(b.transaction(),'second',lambda:2),2)
    def test_different_documents_isolated(self):
        t=FakeTx(commit='Pending'); a=adapter(FakeDoc(),FakeDB(t)); b=adapter(FakeDoc(),FakeDB(FakeTx()))
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.transaction(),'first',lambda:1)
        self.assertEqual(transactions.execute(b.transaction(),'second',lambda:2),2)
        t.state='RolledBack'; a.release_resolved()
    def test_other_adapter_cannot_join_group(self):
        doc=FakeDoc(); db=GroupDB(FakeTx()); a=adapter(doc,db); b=adapter(doc,db)
        def op():
            with self.assertRaises(RuntimeError): transactions.execute(b.transaction(),'other',lambda:1)
        transactions.execute(a.group(),'group',op); self.assertEqual(db.child.events,[])
    def test_missing_context_fails_closed(self):
        t=FakeTx(); a=RevitAdapter(FakeDoc(),FakeDB(t))
        with self.assertRaises(RuntimeError): transactions.execute(a.transaction(),'x',lambda:1)
        self.assertEqual(t.events,[])
    def test_recovery_invalid_context(self):
        allowed=[True]; child=FakeTx(commit='Pending'); db=GroupDB(child); a=adapter(FakeDoc(),db,lambda:allowed[0])
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.group(),'g',lambda:transactions.execute(a.transaction(),'c',lambda:1))
        child.state='RolledBack'; allowed[0]=False
        with self.assertRaises(RuntimeError): a.release_resolved()
        self.assertNotIn('dispose',child.events); self.assertNotIn('rollback',db.parent.events)
        allowed[0]=True; self.assertEqual(a.release_resolved(),0)
    def test_caught_child_failure_aborts_group(self):
        db=GroupDB(FakeTx(commit='RolledBack')); a=adapter(FakeDoc(),db)
        def op():
            with self.assertRaises(RuntimeError): transactions.execute(a.transaction(),'c',lambda:1)
        with self.assertRaises(RuntimeError): transactions.execute(a.group(),'g',op)
        self.assertEqual(db.parent.events,['start','rollback','dispose'])

class ServiceIsolation(unittest.TestCase):
    def m(self,i,deps): return dict(id=i,version='0.1.0',min_core='0.1.0',status='implemented',dependencies=deps)
    def modules(self,dep):
        class A(registry.Module):
            def initialize(self,s): s.register('a',42)
        class B(registry.Module):
            def initialize(self,s): self.value=s.resolve('a')
        r=registry.Registry([self.m('A',[]),self.m('B',dep)]); b=B(); return r,A(),b
    def test_undeclared_service_denied(self):
        r,a,b=self.modules([]); r.initialize({'A':a,'B':b}); self.assertFalse(r.available('B')); self.assertFalse(hasattr(b,'value'))
    def test_declared_service(self):
        r,a,b=self.modules(['A']); r.initialize({'A':a,'B':b}); self.assertTrue(r.available('B')); self.assertEqual(b.value,42)
    def test_core_service_and_shutdown(self):
        seen=[]
        class M(registry.Module):
            def initialize(self,s): self.s=s; seen.append(s.resolve('core')); s.register('a',1)
            def shutdown(self): seen.append(self.s.resolve('core'))
        r=registry.Registry([self.m('A',[])]); r.services.register('core',9); m=M(); r.initialize({'A':m}); r.shutdown()
        self.assertEqual(seen,[9,9]); self.assertEqual(r.services.resolve('core'),9)
        with self.assertRaises(KeyError): r.services.resolve('a')
        with self.assertRaises(RuntimeError): m.s.resolve('core')
    def test_failed_registration_retry(self):
        class M(registry.Module):
            def initialize(self,s): s.register('a',1); s.register('core',2)
        class Good(registry.Module):
            def initialize(self,s): s.register('a',3)
        r=registry.Registry([self.m('A',[]),self.m('B',['A'])]); r.services.register('core',9)
        r.initialize({'A':M(),'B':Good()}); self.assertFalse(r.available('A')); self.assertFalse(r.available('B'))
        with self.assertRaises(KeyError): r.services.resolve('a')
        r.initialize({'A':Good()}); self.assertTrue(r.available('A')); self.assertEqual(r.services.resolve('a'),3)

class AuthorizationRegression(unittest.TestCase):
    def fixture(self):
        s=dict(current_phase='00',release_version='0.1.2',phase_status='development_incomplete',current_authorized_assignment_id='D',runtime_verification='NOT TESTED',last_approved_release=None,last_approved_phase=None,next_phase_authorized=False)
        m=dict(phase='00',version='0.1.2',status='development_incomplete',approved=False,assignment_id='D',runtime_verification='NOT TESTED',previous_baseline=None,previous_development_version='0.1.1',next_phase_authorized=False)
        a=dict(id='D',phase='00',authorization='continue',release_version='0.1.2',next_phase_authorized=False,authorized_from_release='0.1.1')
        d=[dict(id='D',phase='00',release_version='0.1.1',decision='continue',authority='independent_management',approved=False)]
        return s,m,a,d
    def test_valid_continuation(self): vr.validate_state(*self.fixture())
    def test_missing_decision(self):
        s,m,a,d=self.fixture()
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,[])
    def test_stale_next_contradiction(self):
        s,m,a,d=self.fixture(); s['next_phase_authorized']=True; d.append(dict(id='OLD',phase='00',release_version='0.1.0',decision='authorize_next',authority='independent_management',approved=False))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
    def test_wrong_release(self):
        s,m,a,d=self.fixture(); d[0]['release_version']='0.1.0'
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
    def test_wrong_phase(self):
        s,m,a,d=self.fixture(); d[0]['phase']='01'
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
    def test_unauthorized_advancement(self):
        s,m,a,d=self.fixture(); s['current_phase']=m['phase']=a['phase']=d[0]['phase']='01'
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
    def test_invalid_approval_conditions(self):
        s,m,a,d=self.fixture(); d[0]['approved']=True
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)

class RecoveryAndLifecycle(unittest.TestCase):
    def test_original_outcome_and_parent_id(self):
        child=FakeTx(commit='Pending'); db=GroupDB(child); a=adapter(FakeDoc(),db)
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.group(),'g',lambda:transactions.execute(a.transaction(),'c',lambda:1))
        group, record=a.operation_history()
        self.assertEqual(record['parent_id'],group['operation_id']); self.assertEqual(record['outcome'],'pending'); self.assertEqual(group['outcome'],'pending')
        child.state='RolledBack'; a.release_resolved(); group, record=a.operation_history()
        self.assertEqual((record['outcome'],record['host_status'],record['recovery']),('pending','RolledBack','resolved'))
        self.assertEqual((group['outcome'],group['host_status'],group['recovery']),('pending','RolledBack','resolved'))
    def test_coordinator_pruned_after_terminal(self):
        from tectra_roof.adapters.revit import DocumentCoordinator
        doc=FakeDoc(); t=FakeTx(); a=adapter(doc,FakeDB(t)); transactions.execute(a.transaction(),'x',lambda:1)
        self.assertNotIn(id(doc),DocumentCoordinator._documents)
    def test_parent_rollback_failure_quarantined(self):
        child=FakeTx(commit='Pending'); db=GroupDB(child); db.parent.rollback='Error'; a=adapter(FakeDoc(),db)
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.group(),'g',lambda:transactions.execute(a.transaction(),'c',lambda:1))
        child.state='RolledBack'; self.assertEqual(a.release_resolved(),1); self.assertEqual(a.recovery_status()[0]['recovery'],'abandoned')
        self.assertNotIn('dispose',db.parent.events)
        with self.assertRaises(RuntimeError): transactions.execute(a.transaction(),'unsafe',lambda:1)
        db.parent.state='RolledBack'; self.assertEqual(a.release_resolved(),0)
    def test_pending_never_rolls_back_until_terminal(self):
        t=FakeTx(commit='Pending'); a=adapter(FakeDoc(),FakeDB(t))
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.transaction(),'x',lambda:1)
        t.state='Started'; self.assertEqual(a.release_resolved(),1); self.assertNotIn('rollback',t.events)
        t.state='RolledBack'; self.assertEqual(a.release_resolved(),0)
    def test_closed_document_retirement_no_api_cleanup(self):
        from tectra_roof.adapters.revit import DocumentCoordinator
        doc=FakeDoc(); t=FakeTx(commit='Pending'); a=adapter(doc,FakeDB(t))
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.transaction(),'x',lambda:1)
        with self.assertRaises(RuntimeError): a.retire_closed_document(lambda:True)
        doc.IsValidObject=False; self.assertEqual(a.retire_closed_document(lambda:True),1)
        self.assertEqual(t.events,['start','commit']); self.assertNotIn(id(doc),DocumentCoordinator._documents)
        self.assertEqual(a.operation_history()[0]['recovery'],'document_closed_unverified')
    def test_explicit_abandonment(self):
        t=FakeTx(); a=adapter(FakeDoc(),FakeDB(t)); backend=a.transaction(); backend.begin('manual'); backend.abandon()
        self.assertEqual(a.release_resolved(),0); self.assertEqual(t.events,['start','rollback','dispose']); self.assertEqual(a.operation_history()[0]['outcome'],'abandoned')
    def test_reverse_shutdown_and_transitive_policy(self):
        seen=[]
        def manifest(i,deps): return dict(id=i,version='0.1.0',min_core='0.1.0',status='implemented',dependencies=deps)
        class M(registry.Module):
            def __init__(self,key,dep=None): self.key,self.dep=key,dep
            def initialize(self,s):
                self.s=s
                if self.dep: s.resolve(self.dep)
                s.register(self.key,self.key)
            def shutdown(self):
                if self.dep: self.s.resolve(self.dep)
                seen.append(self.key)
        r=registry.Registry([manifest('C',['B']),manifest('B',['A']),manifest('A',[])])
        a,b,c=M('a'),M('b','a'),M('c','a'); r.initialize({'A':a,'B':b,'C':c})
        self.assertFalse(r.available('C')); self.assertEqual(r.services.owner('a'),'A'); r.shutdown(); self.assertEqual(seen,['b','a'])
        with self.assertRaises(RuntimeError): b.s.resolve('a')

class EndToEndReleaseVerification(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'release'; shutil.copytree(ROOT,self.root,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    def write_json(self,path,mutate):
        p=self.root/path; data=json.loads(p.read_text(encoding='utf-8')); mutate(data); p.write_text(json.dumps(data,indent=2),encoding='utf-8')
    def rehash(self):
        p=self.root/'releases/FILE_MANIFEST.sha256'
        p.write_text(''.join(hashlib.sha256(q.read_bytes()).hexdigest()+'  '+q.relative_to(self.root).as_posix()+'\n' for q in sorted(self.root.rglob('*')) if q.is_file() and q!=p),encoding='utf-8')
    def test_metadata_positive(self):
        self.rehash(); vr.verify(self.root,rerun=False)
    def test_stale_assignment_rehashed(self):
        self.write_json('project/CURRENT_ASSIGNMENT.json',lambda d:d.update(authorized_from_release='0.1.0'))
        self.rehash()
        with self.assertRaisesRegex(ValueError,'association|authorization'): vr.verify(self.root,rerun=False)
    def test_contradictory_next_rehashed(self):
        self.write_json('project/PROJECT_STATE.json',lambda d:d.update(next_phase_authorized=True))
        self.rehash()
        with self.assertRaisesRegex(ValueError,'Contradictory'): vr.verify(self.root,rerun=False)
    def test_matrix_tampering_rehashed(self):
        p=self.root/'project/REQUIREMENTS_MATRIX.csv'; p.write_text(p.read_text(encoding='utf-8').replace('Skill activation and operating environment','Altered original requirement'),encoding='utf-8')
        self.rehash()
        with self.assertRaisesRegex(ValueError,'traceability metadata modified'): vr.verify(self.root,rerun=False)
        self.write_json('releases/RELEASE_MANIFEST.json',lambda d:d.update(requirements_matrix_sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
        self.rehash()
        with self.assertRaisesRegex(ValueError,'Previous requirement identity modified'): vr.verify(self.root,rerun=False)
    def test_management_source_tampering_rehashed(self):
        p=self.root/'project/MANAGEMENT_REVIEW_C02.md'; p.write_bytes(p.read_bytes()+b'\nmodified\n'); self.rehash()
        with self.assertRaisesRegex(ValueError,'Management source checksum'): vr.verify(self.root,rerun=False)

class ApprovedReleasePolicy(unittest.TestCase):
    def fixture(self):
        s=dict(current_phase='00',release_version='0.1.2',phase_status='approved',current_authorized_assignment_id='A',runtime_verification='NOT TESTED',last_approved_release='0.1.2',last_approved_phase='00',next_phase_authorized=True)
        m=dict(phase='00',version='0.1.2',status='approved',approved=True,assignment_id='A',runtime_verification='NOT TESTED',previous_baseline=None,next_phase_authorized=True)
        a=dict(id='A',phase='00',authorization='approved',release_version='0.1.2',next_phase_authorized=True,authorized_from_release='0.1.2',next_authorization_id='N')
        d=[dict(id='A',phase='00',release_version='0.1.2',decision='approve',authority='independent_management',approved=True),dict(id='N',phase='00',release_version='0.1.2',decision='authorize_next',authority='independent_management',approved=False,target_phase='01')]
        return s,m,a,d
    def test_approved_next_and_valid_entry(self):
        s,m,a,d=self.fixture(); vr.validate_state(s,m,a,d)
        s.update(current_phase='01',release_version='0.2.0',phase_status='release_candidate',current_authorized_assignment_id='N',next_phase_authorized=False)
        m.update(phase='01',version='0.2.0',status='release_candidate',approved=False,assignment_id='N',previous_baseline='0.1.2',previous_development_version='0.1.2',next_phase_authorized=False)
        a.update(id='N',phase='01',authorization='continue',release_version='0.2.0',next_phase_authorized=False,phase_entry_authorization_id='N'); del a['next_authorization_id']
        vr.validate_state(s,m,a,d)
    def test_stale_next_even_when_flags_match(self):
        s,m,a,d=self.fixture(); d[-1]['release_version']='0.1.1'
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
    def test_approval_runtime_condition_unmet(self):
        s,m,a,d=self.fixture(); d[0]['conditions']={'runtime_verified_required':True}; a['conditions']=d[0]['conditions']
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
    def test_latest_decision_supersedes(self):
        s,m,a,d=self.fixture(); d.append(dict(id='STOP',phase='00',release_version='0.1.2',decision='stop',authority='independent_management',approved=False))
        with self.assertRaises(ValueError): vr.validate_state(s,m,a,d)
