import unittest
from tectra_roof.contracts.geometry import Point
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.design_plan import DesignPlan, parse_supports
from tectra_roof.modules.secondary_system import purlins,clerestory_panel,verify_below_surface

class SecondaryTests(unittest.TestCase):
    def setUp(self):
        self.a=RoofPatch([(0,0,8),(20,0,12),(20,10,12),(0,10,8)])
        self.b=RoofPatch([(20,0,14),(30,0,10),(30,10,10),(20,10,14)])
        self.supports=parse_supports('1; 1,0,5; 1,10,5\n1; 19,0,5; 19,10,5',1)
    def test_purlins_geometry(self):
        p=DesignPlan([self.a],'roof_and_frames','geometric_solid',.2,supports=self.supports,confirmed=True,purlin_spacing=3,purlin_rise=.05)
        self.assertEqual(len(p.secondary_by_patch[0]),7)
        self.assertEqual(p.member_count,57)
        for e in p.secondary_by_patch[0]:
            self.assertEqual((e.left_frame,e.right_frame),(0,1))
            for v in (e.member.start,e.member.end): self.assertAlmostEqual(v.z,self.a.height(v.x,v.y)-.3)
    def test_purlin_refuses_no_frames(self):
        self.assertRaises(ValueError,DesignPlan,[self.a],'roof','geometric_solid',.2,purlin_spacing=3)
        self.assertRaises(ValueError,DesignPlan,[self.a],'roof_and_frames','geometric_solid',.2,supports=self.supports,confirmed=True,spacing=30,purlin_spacing=3)
    def test_warped_member_surface_crossing(self):
        p=RoofPatch([(0,0,8),(20,0,10),(20,10,8),(0,10,10)])
        # Use the actual triangulation to construct a segment that rises above
        # the surface at an interior break even though endpoints are below.
        q=RoofPatch([(0,0,8),(20,0,10),(20,10,8),(0,10,10)])
        a,b=Point(0,0,7.7),Point(20,10,7.7)
        self.assertTrue(verify_below_surface(q,a,b,.2))
        self.assertRaises(ValueError,verify_below_surface,p,Point(0,0,8),Point(20,10,8),.2)
    def test_clerestory(self):
        panel=clerestory_panel([self.a,self.b],(0,1,1,3),.2,.024,.05)
        self.assertEqual((panel.lower_patch,panel.upper_patch),(0,1))
        self.assertAlmostEqual(panel.area,17.)
        self.assertAlmostEqual(panel.gap[0],1.7)
    def test_clerestory_plan(self):
        p=DesignPlan([self.a,self.b],'roof','geometric_solid',.2,clerestory_pairs=[(0,1,1,3)])
        self.assertEqual(len(p.panels),1)
        self.assertRaises(ValueError,DesignPlan,[self.a,self.b],'roof','geometric_solid',.2,clerestory_pairs=[(0,1,1,3),(1,3,0,1)])
        self.assertRaises(ValueError,clerestory_panel,[self.a,self.b],(0,0,1,3),.2,.024,.05)
        self.assertRaises(ValueError,clerestory_panel,[self.a,self.b],(0,1,1,3),2.,.024,.05)

if __name__=='__main__': unittest.main()
