import math
import unittest
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.design_plan import DesignPlan, parse_supports
from tectra_roof.modules.quantity_preview import quantities

class QuantityTests(unittest.TestCase):
    def test_sloped_roof(self):
        p=RoofPatch([(0,0,8),(20,0,12),(20,10,12),(0,10,8)])
        q=quantities(DesignPlan([p],'roof','geometric_solid',.2))
        self.assertAlmostEqual(q['plan_area_m2'],200.)
        self.assertAlmostEqual(q['roof_surface_m2'],10*math.sqrt(416.))
        self.assertEqual(q['roles'],{})
    def test_member_roles_and_clerestory(self):
        a=RoofPatch([(0,0,8),(20,0,12),(20,10,12),(0,10,8)])
        b=RoofPatch([(20,0,14),(30,0,10),(30,10,10),(20,10,14)])
        s=parse_supports('1; 1,0,5; 1,10,5\n1; 19,0,5; 19,10,5\n2; 21,0,5; 21,10,5\n2; 29,0,5; 29,10,5',2)
        p=DesignPlan([a,b],'roof_and_frames','geometric_solid',.2,supports=s,confirmed=True,purlin_spacing=3,purlin_rise=.05,clerestory_pairs=[(0,1,1,3)])
        q=quantities(p)
        self.assertEqual(sum(r['count'] for r in q['roles'].values()),p.member_count)
        self.assertAlmostEqual(q['clerestory_face_m2'],17.)
        self.assertGreater(q['roles']['purlin']['centerline_m'],0)
        self.assertGreater(q['total_centerline_m'],0)

if __name__=='__main__': unittest.main()
