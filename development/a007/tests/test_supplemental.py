import unittest
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.design_plan import DesignPlan, parse_supports
from tectra_roof.modules.supplemental import parse_bays
from tectra_roof.modules.quantity_preview import quantities

class SupplementalTests(unittest.TestCase):
    def make(self,**kw):
        p=RoofPatch([(0,0,10),(20,0,10),(20,16,10),(0,16,10)])
        s=parse_supports('1; 0,0,5; 0,16,5\n1; 20,0,5; 20,16,5',1)
        return DesignPlan([p],'roof_and_frames','geometric_solid',.2,supports=s,confirmed=True,spacing=8.,**kw)
    def test_nodes_and_quantities(self):
        p=self.make(edge_ties=True,bracing_bays=parse_bays('1; roof; 1\n1; vertical; 1\n1; bottom; 1',1))
        ms=p.supplemental_by_patch[0]
        self.assertEqual(len(ms),10)
        for e in ms:
            for node,point in zip(e.nodes,(e.member.start,e.member.end)):
                f,side,index=node
                self.assertEqual(getattr(p.frames_by_patch[0][f],side)[index].xyz(),point.xyz())
        self.assertEqual(sum(r['count'] for r in quantities(p)['roles'].values()),p.member_count)
    def test_duplicate_purlin(self):
        self.assertRaises(ValueError,self.make,edge_ties=True,purlin_spacing=3.)
    def test_invalid_bay(self):
        self.assertRaises(ValueError,self.make,bracing_bays=parse_bays('1; roof; 2',1))
    def test_duplicate_row(self):
        self.assertRaises(ValueError,parse_bays,'1; roof; 1\n1; roof; 2',1)
