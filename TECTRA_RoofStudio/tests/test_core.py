import os, sys, unittest, tempfile, shutil, json
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXT=os.path.join(ROOT,'TECTRA_RoofStudio.extension')
sys.path.insert(0,os.path.join(EXT,'lib'))
class CoreTests(unittest.TestCase):
    def test_geometry(self):
        from tectra_roof.contracts.geometry import Point, metres_to_feet, Segment
        self.assertAlmostEqual(metres_to_feet(0.3048),1)
        self.assertEqual(Segment(Point(0,0,0),Point(3,4,0)).length(),5)
        with self.assertRaises(ValueError): Point(float('nan'),0,0)
        with self.assertRaises(ValueError): Segment(Point(0,0,0),Point(0,0,0))
    def test_registry(self):
        from tectra_roof.core.registry import Registry
        r=Registry.load(os.path.join(EXT,'resources','modules.json'))
        self.assertEqual(len(r.order()),18)
        self.assertLess(r.order().index('M01'),r.order().index('M02'))
        with self.assertRaises(ValueError): Registry([{'id':'A','version':'0.0.0','dependencies':['B'],'status':'planned','min_core':'0.1.0'}])
    def test_cycle(self):
        from tectra_roof.core.registry import Registry
        def m(i,d): return dict(id=i,version='0.0.0',dependencies=d,status='planned',min_core='0.1.0')
        with self.assertRaises(ValueError): Registry([m('A',['B']),m('B',['A'])])
        with self.assertRaises(ValueError): Registry([m('A',[]),m('A',[])])
    def test_version(self):
        from tectra_roof.core.version import compatible
        self.assertTrue(compatible('0.1.0','0.1.0')); self.assertFalse(compatible('0.1.0','0.2.0'))
        with self.assertRaises(ValueError): compatible('invalid','0.1.0')
    def test_config(self):
        from tectra_roof.core.config import load_config, validate_config
        p=load_config(os.path.join(EXT,'resources','presets','famagusta.json'))
        self.assertEqual(p['frame_spacing_m'],8)
        p['frame_spacing_m']=-1
        with self.assertRaises(ValueError): validate_config(p)
    def test_ownership(self):
        from tectra_roof.contracts.project import Component, ProjectRegistry
        r=ProjectRegistry('R1'); c=Component('R1','C1','M05','0.1.0','op1',[],False)
        r.add(c); self.assertTrue(r.can_delete('C1','M05')); self.assertFalse(r.can_delete('C1','M06')); self.assertFalse(r.can_delete('unknown','M05'))
        with self.assertRaises(ValueError): r.add(c)
        r.add(Component('R1','C2','M07','0.1.0','op2',['C1'],False))
        self.assertFalse(r.can_delete('C1','M05')); self.assertEqual(r.affected('C1'),['C2'])
    def test_manual(self):
        from tectra_roof.contracts.project import Component, ProjectRegistry
        r=ProjectRegistry('R1'); r.add(Component('R1','C1','M05','0.1.0','op1',[],True)); self.assertFalse(r.can_delete('C1','M05'))
    def test_transactions(self):
        from tectra_roof.core.transactions import execute
        class Fake(object):
            def __init__(self): self.events=[]
            def begin(self,name): self.events.append('begin')
            def commit(self): self.events.append('commit')
            def rollback(self): self.events.append('rollback')
        f=Fake(); self.assertEqual(execute(f,'x',lambda: 7),7); self.assertEqual(f.events,['begin','commit'])
        def fail(): raise ValueError('failure')
        f=Fake()
        with self.assertRaises(ValueError): execute(f,'x',fail)
        self.assertEqual(f.events,['begin','rollback'])
    def test_resources(self):
        from tectra_roof.core.resources import ResourceManager
        r=ResourceManager(os.path.join(EXT,'resources')); self.assertTrue(os.path.isfile(r.file('presets/famagusta.json')))
        with self.assertRaises(ValueError): r.file('../lib')
        with self.assertRaises(IOError): r.file('absent.rfa')
    def test_log(self):
        from tectra_roof.core.diagnostics import EventLog
        d=tempfile.mkdtemp()
        try:
            p=os.path.join(d,'log.jsonl'); EventLog(p).write('INFO','core','0.1.0','op1','test')
            with open(p) as f: event=json.loads(f.readline())
            self.assertEqual(event['operation'],'op1'); self.assertEqual(event['module'],'core')
        finally: shutil.rmtree(d)
    def test_router(self):
        from tectra_roof.ui.router import Router
        r=Router(); r.register('status',lambda x:x); self.assertEqual(r.run('status',3),3)
        with self.assertRaises(ValueError): r.run('missing',None)
if __name__=='__main__': unittest.main()
