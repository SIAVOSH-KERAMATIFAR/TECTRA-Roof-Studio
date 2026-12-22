import unittest
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.design_plan import DesignPlan, parse_supports
from tectra_roof.modules.input_controls import apply_elevations, layout_metrics, require_overhang_ack

class ControlsTests(unittest.TestCase):
    def setUp(self):
        self.p=RoofPatch([(0,0,8),(35,0,8),(35,30,8),(0,30,8)])
        self.supports=parse_supports('1; 1,0,5; 1,30,5\n1; 34,0,5; 34,30,5',1)
    def test_slope_and_edge(self):
        p=apply_elevations([self.p],'1,8,20,0')[0]
        self.assertAlmostEqual(p.points[1].z,15.)
        self.assertAlmostEqual(p.points[3].z,8.)
        q=apply_elevations([p],'','1,2,15,16')[0]
        self.assertAlmostEqual(q.points[2].z,16.)
        self.assertFalse(q.is_planar)
    def test_shared_corner_conflict(self):
        self.assertRaises(ValueError,apply_elevations,[self.p],'','1,1,8,9\n1,2,10,11')
    def test_project_8m_target(self):
        p=DesignPlan([self.p],'roof_and_frames','geometric_solid',.2,supports=self.supports,confirmed=True,spacing=8.)
        row=layout_metrics(p)[0]
        self.assertEqual(row['frames'],4); self.assertAlmostEqual(row['max_achieved_m'],7.5)
        self.assertAlmostEqual(row['unframed_overhang_along_frame_m'],1.)
        self.assertRaises(ValueError,require_overhang_ack,p)
        q=DesignPlan([self.p],'roof_and_frames','geometric_solid',.2,supports=self.supports,confirmed=True,spacing=8.,overhang_confirmed=True)
        require_overhang_ack(q)
    def test_crossed_supports(self):
        s=parse_supports('1; 1,0,5; 34,30,5\n1; 34,0,5; 1,30,5',1)
        self.assertRaises(ValueError,DesignPlan,[self.p],'roof_and_frames','geometric_solid',.2,supports=s,confirmed=True,spacing=8.)
    def test_rotation_validates(self):
        self.assertRaises(ValueError,DesignPlan,[self.p],'roof','geometric_solid',.2,section_rotation_deg=400)
