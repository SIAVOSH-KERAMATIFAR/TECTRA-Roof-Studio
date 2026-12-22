import unittest
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.roof_assembly import layers, parse_layer_rows, layer_patch
from tectra_roof.modules.design_plan import DesignPlan
from tectra_roof.modules.quantity_preview import quantities

class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.p=RoofPatch([(0,0,8),(20,0,12),(20,10,12),(0,10,8)])
        self.rows=parse_layer_rows('Cover; covering; 1; .01\nInsulation; insulation; 2; .18\nLiner; liner; 3; .01',['al','wool','steel'])
    def test_offsets(self):
        l=layers(self.rows,.2)
        self.assertAlmostEqual(l[2].offset,.19)
        self.assertAlmostEqual(layer_patch(self.p,l[1]).points[0].z,7.99)
        self.assertAlmostEqual(sum(x.thickness for x in l),.2)
    def test_quantity(self):
        plan=DesignPlan([self.p],'roof','geometric_solid',.2,assembly_layers=self.rows)
        q=quantities(plan)['assembly_layers']
        self.assertAlmostEqual(sum(x['volume_m3'] for x in q),40)
        self.assertEqual(q[0]['material_uid'],'al')
    def test_invalid(self):
        self.assertRaises(ValueError,layers,self.rows,.21)
        self.assertRaises(ValueError,layers,[('x','other','a',.1),('X','deck','a',.1)],.2)
        self.assertRaises(ValueError,parse_layer_rows,'x;covering;4;.2',['a'])
        self.assertRaises(ValueError,DesignPlan,[self.p],'roof','native_footprint',.2,assembly_layers=self.rows)
