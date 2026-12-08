import unittest
from tectra_roof.modules.design_plan import DesignPlan, parse_supports
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.quantity_preview import quantities

class ColumnLayoutTests(unittest.TestCase):
    def make(self,**kw):
        p=RoofPatch([(0,0,10),(20,0,10),(20,16,10),(0,16,10)])
        s=parse_supports('1; 0,0,5; 0,16,5\n1; 20,0,5; 20,16,5',1)
        return DesignPlan([p],'roof_and_frames','geometric_solid',.2,supports=s,confirmed=True,spacing=8.,**kw)
    def test_explicit(self):
        p=self.make(column_base_z=0,columns_confirmed=True)
        self.assertEqual(p.column_count,4)
        self.assertEqual(quantities(p)['column_centerline_m'],20.)
        for c in p.columns_by_patch[0]:
            self.assertEqual(c.member.end.xyz(),p.frames_by_patch[0][c.frame_index].bottom[c.end_index].xyz())
    def test_no_silent(self):
        self.assertEqual(self.make().column_count,0)
        self.assertRaises(ValueError,self.make,column_base_z=0)
        self.assertRaises(ValueError,self.make,column_base_z=6,columns_confirmed=True)
