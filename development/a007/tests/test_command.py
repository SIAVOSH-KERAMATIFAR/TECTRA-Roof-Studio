import os,tempfile,unittest
from tectra_roof.core.model_operation import OperationGuard,safe_rollback_observed,NAME
from tectra_roof.ui.architectural_command import _fillets,_fit,XAML
from tectra_roof.modules.design_plan import parse_patches
import xml.etree.ElementTree as ET

class GuardTests(unittest.TestCase):
    def test_persistent_guard(self):
        with tempfile.TemporaryDirectory() as d:
            g=OperationGuard(d); g.begin()
            self.assertRaises(RuntimeError,OperationGuard(d).begin)
            g.finish(False); self.assertTrue(os.path.exists(g.path))
            g.finish(True); self.assertFalse(os.path.exists(g.path))
    def test_changed_marker_retained(self):
        with tempfile.TemporaryDirectory() as d:
            g=OperationGuard(d); g.begin()
            with open(g.path,'w') as f: f.write('{}')
            self.assertRaises(RuntimeError,g.finish,True)
            self.assertTrue(os.path.exists(g.path))
    def test_rollback_evidence(self):
        class A:
            def recovery_status(self): return []
            def operation_history(self): return [{'host_status':'RolledBack','recovery':'resolved','outcome':'failed'}]
        self.assertTrue(safe_rollback_observed(A()))
        a=A(); a.operation_history=lambda:[{'host_status':'Committed','recovery':'none','outcome':'success'}]
        self.assertFalse(safe_rollback_observed(a))
        a.recovery_status=lambda:[{}]; self.assertFalse(safe_rollback_observed(a))

class InterfaceTests(unittest.TestCase):
    def test_xaml(self):
        root=ET.fromstring(XAML)
        names={e.get('{http://schemas.microsoft.com/winfx/2006/xaml}Name') for e in root.iter()}
        self.assertTrue({'Vertices','Supports','PreviewButton','GenerateButton','PlanCanvas','SectionCanvas','RoofType','TopType','BottomType','VerticalType','DiagonalType'}<=names)
    def test_fillet_rows(self):
        p=parse_patches('0,0,8\n10,0,8\n10,10,8\n0,10,8')
        q=_fillets(p,'1,1,1,8\n1,3,1,8')
        self.assertEqual(len(q[0].virtual_corners),2)
        self.assertRaises(ValueError,_fillets,p,'1,1,1,8\n1,1,2,8')
    def test_preview_projection(self):
        f=_fit([(0,0),(20,10)],480,270)
        a,b=f((0,0)),f((20,10))
        self.assertGreater(b[0],a[0]); self.assertLess(b[1],a[1])
        self.assertAlmostEqual((b[0]-a[0])/(a[1]-b[1]),2.)

if __name__=='__main__': unittest.main()
