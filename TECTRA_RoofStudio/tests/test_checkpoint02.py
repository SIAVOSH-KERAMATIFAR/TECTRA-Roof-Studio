import os, sys, unittest, tempfile, shutil, json, math
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0,os.path.join(ROOT,'TECTRA_RoofStudio.extension','lib'))
from tectra_roof.contracts import geometry as g, project as p
from tectra_roof.core import config, registry, diagnostics, transactions
from tectra_roof.adapters.revit import RevitAdapter as _RevitAdapter

def RevitAdapter(document,db,context_check=lambda: True):
    """Legacy mocked tests explicitly authorize their fake API context."""
    return _RevitAdapter(document,db,context_check=context_check)

class GeometryTests(unittest.TestCase):
    def test_transform(self):
        f=g.Frame(g.Point(10,20,30),g.Vector(0,1,0),g.Vector(-1,0,0))
        self.assertEqual(f.to_global(g.Point(2,3,4)).xyz(),(7,22,34))
        self.assertEqual(f.to_local(g.Point(7,22,34)).xyz(),(2,3,4))
    def test_vectors(self):
        self.assertEqual(g.Vector(3,0,0).normalized().xyz(),(1,0,0))
        self.assertEqual(g.Vector(1,0,0).cross(g.Vector(0,1,0)).xyz(),(0,0,1))
        self.assertEqual(g.Vector(1,2,3).dot(g.Vector(2,3,4)),20)
    def test_invalid_geometry(self):
        with self.assertRaises(ValueError): g.Vector(0,0,0).normalized()
        with self.assertRaises(ValueError): g.Frame(g.Point(0,0,0),g.Vector(1,0,0),g.Vector(1,1,0))
        with self.assertRaises(ValueError): g.Boundary([g.Segment(g.Point(0,0,0),g.Point(1,0,0))])
        with self.assertRaises(ValueError): g.metres_to_feet(float('inf'))
    def test_arc(self):
        a=g.Arc(g.Point(0,0,0),g.Vector(1,0,0),g.Vector(0,1,0),2,math.pi/2)
        self.assertAlmostEqual(a.length(),math.pi)
        self.assertAlmostEqual(a.end.y,2)
    def test_boundary_surface(self):
        pts=[g.Point(0,0,0),g.Point(1,0,0),g.Point(1,1,0),g.Point(0,1,0)]
        b=g.Boundary([g.Segment(pts[i],pts[(i+1)%4]) for i in range(4)])
        s=g.Surface(b,[0,1,2,3]); self.assertEqual(s.elevations,(0,1,2,3))
        with self.assertRaises(ValueError): g.Surface(b,[0,1])
        with self.assertRaises(ValueError): g.ElevationConstraint(3,2)
    def test_units(self):
        self.assertAlmostEqual(g.convert_units(100,'cm','m'),1)
        with self.assertRaises(ValueError): g.convert_units(1,'kg','m')

class OwnershipTests(unittest.TestCase):
    def setUp(self):
        self.r=p.ProjectRegistry('R'); self.c=p.Component('R','A','M01','0.1.0','op',[],False,{'nested':[1]}); self.r.add(self.c)
    def test_mutation_regression(self):
        with self.assertRaises(AttributeError): self.c.module_id='M02'
        self.assertFalse(self.r.can_delete('A','M02'))
        self.r.components.clear(); self.assertTrue(self.r.can_delete('A','M01'))
    def test_defensive_copy(self):
        c=self.r.components['A']; c.configuration['nested'].append(2)
        self.assertEqual(self.r.components['A'].configuration,{'nested':[1]})
    def test_dependency_update(self):
        self.r.add(p.Component('R','B','M02','0.1.0','op',['A'],False))
        with self.assertRaises(ValueError): self.r.update_dependencies('A','M01',['B'])
        with self.assertRaises(ValueError): self.r.update_dependencies('B','M01',[])
        self.assertEqual(self.r.affected('A'),['B'])
        self.r.update_dependencies('B','M02',[]); self.assertTrue(self.r.can_delete('A','M01'))
    def test_cross_system(self):
        with self.assertRaises(ValueError): self.r.add(p.Component('X','B','M01','0.1.0','op',[],False))
    def test_serialization(self):
        new=p.ProjectRegistry.from_dict(json.loads(json.dumps(self.r.to_dict())))
        self.assertEqual(new.to_dict(),self.r.to_dict())
        self.r.mark_manual('A'); self.assertFalse(self.r.can_delete('A','M01'))

class ConfigTests(unittest.TestCase):
    def setUp(self): self.data=config.load_config(os.path.join(ROOT,'TECTRA_RoofStudio.extension','resources','presets','famagusta.json'))
    def test_invalid_insulation(self):
        for v in ([-10,200],[float('nan'),200],'180',[],[200,180],[True,200]):
            d=dict(self.data,insulation_thickness_mm=v)
            with self.assertRaises(ValueError): config.validate_config(d)
    def test_all_fields(self):
        for k,v in [('schema_version',True),('frame_spacing_m','8'),('reference_clear_heights_m',[]),('truss_depth_ratio',[0,1]),('profiles',[]),('covering',''),('drawing_scales',[0]),('engineering_verified',1),('insulation',None),('name',None),('cover_thickness_mm',float('inf'))]:
            with self.assertRaises(ValueError): config.validate_config(dict(self.data,**{k:v}))
        for k in self.data:
            d=dict(self.data); del d[k]
            with self.assertRaises(ValueError): config.validate_config(d)
    def test_layers(self):
        c=config.LayeredConfig(self.data,{'frame_spacing_m':7},{'M01':{'frame_spacing_m':6}})
        self.assertEqual(c.resolve('M01')['frame_spacing_m'],6)
        self.assertEqual(c.resolve('M02')['frame_spacing_m'],7)
    def test_migration(self):
        self.assertEqual(config.migrate_config(self.data),self.data)
        with self.assertRaises(ValueError): config.migrate_config(dict(self.data,schema_version=99))

class RegistryTests(unittest.TestCase):
    def manifest(self,i,deps): return dict(id=i,version='0.1.0',min_core='0.1.0',status='implemented',dependencies=deps)
    def test_manifest_validation(self):
        with self.assertRaises(ValueError): registry.Registry([self.manifest('A','B')])
    def test_lifecycle(self):
        r=registry.Registry([self.manifest('B',['A']),self.manifest('A',[])])
        class M(registry.Module):
            def initialize(self,services): services.register('a',42)
        class Fail(registry.Module):
            def initialize(self,services): services.register('b',1); raise RuntimeError('failed')
        r.initialize({'A':M(),'B':Fail()})
        self.assertTrue(r.available('A')); self.assertFalse(r.available('B'))
        self.assertEqual(r.services.resolve('a'),42)
        with self.assertRaises(KeyError): r.services.resolve('b')

class Status(object):
    Started='Started'; Committed='Committed'; RolledBack='RolledBack'; Pending='Pending'; Uninitialized='Uninitialized'; Error='Error'
class FakeTx(object):
    def __init__(self,start='Started',commit='Committed',rollback='RolledBack'):
        self.state='Uninitialized'; self.start=start; self.commit=commit; self.rollback=rollback; self.events=[]
    def Start(self): self.events.append('start'); self.state=self.start; return self.state
    def Commit(self): self.events.append('commit'); self.state=self.commit; return self.state
    def RollBack(self): self.events.append('rollback'); self.state=self.rollback; return self.state
    def Assimilate(self): return self.Commit()
    def GetStatus(self): return self.state
    def Dispose(self): self.events.append('dispose')
class FakeDoc(object):
    IsModifiable=False; IsReadOnly=False; IsValidObject=True
class FakeDB(object):
    TransactionStatus=Status
    def __init__(self,tx): self.tx=tx
    def Transaction(self,doc,name): return self.tx
    def TransactionGroup(self,doc,name): return self.tx
class TransactionTests(unittest.TestCase):
    def run_tx(self,tx,fn=lambda:1): return transactions.execute(RevitAdapter(FakeDoc(),FakeDB(tx)).transaction(),'test',fn)
    def test_commit_dispose(self):
        tx=FakeTx(); self.assertEqual(self.run_tx(tx),1); self.assertEqual(tx.events,['start','commit','dispose'])
    def test_pending_no_rollback(self):
        tx=FakeTx(commit='Pending')
        with self.assertRaises(transactions.TransactionPendingError): self.run_tx(tx)
        self.assertEqual(tx.events,['start','commit'])
    def test_commit_rolled_back(self):
        tx=FakeTx(commit='RolledBack')
        with self.assertRaises(RuntimeError): self.run_tx(tx)
        self.assertEqual(tx.events,['start','commit','dispose'])
    def test_start_failure(self):
        tx=FakeTx(start='Error')
        with self.assertRaises(RuntimeError): self.run_tx(tx)
        self.assertNotIn('rollback',tx.events)
    def test_rollback_failure(self):
        tx=FakeTx(rollback='Error')
        def fail(): raise ValueError('bad')
        with self.assertRaises(transactions.TransactionRecoveryError): self.run_tx(tx,fail)
    def test_group(self):
        tx=FakeTx(); a=RevitAdapter(FakeDoc(),FakeDB(tx)); self.assertEqual(transactions.execute(a.group(),'group',lambda:2),2)
        self.assertEqual(tx.events,['start','commit','dispose'])
    def test_readonly(self):
        d=FakeDoc(); d.IsReadOnly=True; tx=FakeTx()
        with self.assertRaises(RuntimeError): transactions.execute(RevitAdapter(d,FakeDB(tx)).transaction(),'x',lambda:1)
        self.assertEqual(tx.events,[])

class LoggingTests(unittest.TestCase):
    def test_debug_and_redaction(self):
        d=tempfile.mkdtemp()
        try:
            path=os.path.join(d,'log'); log=diagnostics.EventLog(path); log.write('DEBUG','core','0.1.0','op','token=secret')
            with open(path) as f: self.assertNotIn('secret',f.read())
        finally: shutil.rmtree(d)
    def test_logging_failure(self):
        d=tempfile.mkdtemp()
        try:
            log=diagnostics.EventLog(os.path.join(d,'missing','log'))
            with self.assertRaises(IOError): log.write('INFO','core','0.1.0','op','test')
        finally: shutil.rmtree(d)

class AdditionalTests(unittest.TestCase):
    def test_start_setup_failure(self):
        class Tx(FakeTx):
            def GetFailureHandlingOptions(self): raise RuntimeError('options failed')
        tx=Tx(); a=RevitAdapter(FakeDoc(),FakeDB(tx))
        with self.assertRaises(RuntimeError): transactions.execute(a.transaction(),'setup',lambda:1)
        self.assertEqual(tx.events,['start','rollback','dispose'])
    def test_pending_blocks_followup(self):
        tx=FakeTx(commit='Pending'); a=RevitAdapter(FakeDoc(),FakeDB(tx))
        with self.assertRaises(transactions.TransactionPendingError): transactions.execute(a.transaction(),'pending',lambda:1)
        with self.assertRaises(RuntimeError): transactions.execute(a.transaction(),'second',lambda:2)
        self.assertEqual(tx.events,['start','commit'])
        tx.state='RolledBack'; a.release_resolved()
        self.assertEqual(tx.events,['start','commit','dispose'])
    def test_group_reverses_prior_commit(self):
        class DB(FakeDB):
            def __init__(self): self.group=FakeTx(); self.children=[FakeTx(),FakeTx(commit='RolledBack')]
            def TransactionGroup(self,d,n): return self.group
            def Transaction(self,d,n): return self.children.pop(0)
        db=DB(); a=RevitAdapter(FakeDoc(),db)
        def operation():
            transactions.execute(a.transaction(),'first',lambda:1)
            transactions.execute(a.transaction(),'second',lambda:2)
        with self.assertRaises(RuntimeError): transactions.execute(a.group(),'group',operation)
        self.assertEqual(db.group.events,['start','rollback','dispose'])
    def test_migration_chain(self):
        d=config.load_config(os.path.join(ROOT,'TECTRA_RoofStudio.extension','resources','presets','famagusta.json')); d['schema_version']=0
        self.assertEqual(config.migrate_config(d,{0:lambda x:dict(x,schema_version=1)})['schema_version'],1)
        self.assertEqual(d['schema_version'],0)
        with self.assertRaises(ValueError): config.migrate_config(d,{0:lambda x:x})
    def test_invalid_layers(self):
        d=config.load_config(os.path.join(ROOT,'TECTRA_RoofStudio.extension','resources','presets','famagusta.json'))
        with self.assertRaises(ValueError): config.LayeredConfig(d,[])
    def test_log_retention(self):
        d=tempfile.mkdtemp()
        try:
            path=os.path.join(d,'log'); log=diagnostics.EventLog(path,1,2)
            for i in range(5): log.write('INFO','core','0.1.0','op','test')
            self.assertEqual(sorted(os.listdir(d)),['log','log.1','log.2'])
        finally: shutil.rmtree(d)
    def test_release_counts(self):
        import verify_release as vr
        vr.validate_results({'passed':2,'failed':0,'skipped':1,'tests':[{'name':'a','status':'PASS'},{'name':'b','status':'PASS'},{'name':'c','status':'SKIP'}]})
        with self.assertRaises(ValueError): vr.validate_results({'passed':99,'failed':0,'skipped':0,'tests':[{'name':'a','status':'PASS'}]})
    def test_release_approval_consistency(self):
        import verify_release as vr
        state={'current_phase':'03','release_version':'1.2.3','phase_status':'release_candidate','current_authorized_assignment_id':'X','runtime_verification':'NOT TESTED','last_approved_release':'1.2.1','last_approved_phase':'02','next_phase_authorized':False}
        manifest={'phase':'03','version':'1.2.3','status':'release_candidate','approved':False,'assignment_id':'X','runtime_verification':'NOT TESTED','previous_baseline':'1.2.1','previous_development_version':'1.2.2','next_phase_authorized':False}
        assignment={'id':'X','phase':'03','authorization':'continue','release_version':'1.2.3','authorized_from_release':'1.2.2','next_phase_authorized':False,'phase_entry_authorization_id':'N'}
        ledger=[{'id':'P','phase':'02','release_version':'1.2.1','decision':'approve','authority':'independent_management','approved':True},
                {'id':'N','phase':'02','release_version':'1.2.1','decision':'authorize_next','target_phase':'03','authority':'independent_management','approved':False},
                {'id':'X','phase':'03','release_version':'1.2.2','decision':'continue','authority':'independent_management','approved':False}]
        vr.validate_state(state,manifest,assignment,ledger)
        with self.assertRaises(ValueError): vr.validate_state(state,dict(manifest,approved=True),assignment,ledger)
    def test_release_checksum_path(self):
        import verify_release as vr
        with self.assertRaises(ValueError): vr.safe_path(ROOT,'../outside')
    def test_release_document_consistency(self):
        import verify_release as vr
        from pathlib import Path
        root=Path(ROOT)
        vr.verify_specification(root)
    def test_checksum_tampering(self):
        import verify_release as vr, hashlib
        from pathlib import Path
        root=Path(tempfile.mkdtemp())
        try:
            (root/'a.txt').write_text('good'); digest=hashlib.sha256((root/'a.txt').read_bytes()).hexdigest()
            (root/'manifest').write_text(digest+'  a.txt\n'); self.assertEqual(vr.verify_checksums(root,'manifest'),1)
            (root/'a.txt').write_text('bad')
            with self.assertRaises(ValueError): vr.verify_checksums(root,'manifest')
        finally: shutil.rmtree(str(root))
