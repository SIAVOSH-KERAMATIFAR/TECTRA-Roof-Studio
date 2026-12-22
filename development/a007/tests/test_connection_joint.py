import unittest
from tectra_roof.modules.design_plan import DesignPlan, parse_supports
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.connection_joint import joint_catalog, select_joint, verify_connected_ids

class JointTests(unittest.TestCase):
    def make(self,selection=None):
        p=RoofPatch([(0,0,8),(20,0,12),(20,10,12),(0,10,8)])
        s=parse_supports('1; 1,0,5; 1,10,5\n1; 19,0,5; 19,10,5',1)
        return DesignPlan([p],'roof_and_frames','geometric_solid',.2,supports=s,confirmed=True,connection_joint=selection)
    def test_nodes_from_actual_member_endpoints(self):
        plan=self.make((0,0,0))
        f=plan.frames_by_patch[0][0]
        catalog=joint_catalog(f)
        self.assertEqual(len(catalog),14)
        row=select_joint(plan.frames_by_patch,plan.connection_joint)
        self.assertEqual(row['point'],list(f.top[0].xyz()))
        self.assertIn('top',row['roles']); self.assertIn('vertical',row['roles'])
        self.assertEqual(row['roles'][0],'top')
    def test_invalid_selection(self):
        self.assertRaises(ValueError,self.make,(0,0,99))
        self.assertRaises(ValueError,self.make,(1,0,0))
        self.assertRaises(ValueError,self.make,(-1,0,0))
    def test_native_membership_refusals(self):
        self.assertTrue(verify_connected_ids(['a','b'],['b','a'],True,2))
        for actual,detailed,count in ((['a','c'],True,2),(['a','b'],False,2),(['a','b'],True,0),(['a','a'],True,2)):
            self.assertRaises(ValueError,verify_connected_ids,['a','b'],actual,detailed,count)
