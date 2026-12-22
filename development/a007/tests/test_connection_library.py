import unittest
from tectra_roof.modules.design_plan import DesignPlan, parse_supports
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.connection_library import TEMPLATES, template_members

class ConnectionLibraryTests(unittest.TestCase):
    def make(self,template='C01',joint=(0,0,0),**kw):
        p=RoofPatch([(0,0,10),(20,0,10),(20,16,10),(0,16,10)])
        s=parse_supports('1; 0,0,5; 0,16,5\n1; 20,0,5; 20,16,5',1)
        return DesignPlan([p],'roof_and_frames','geometric_solid',.2,supports=s,confirmed=True,spacing=kw.pop('spacing',8.),connection_joint=joint,connection_template=template,**kw)
    def test_all_original_ids(self): self.assertEqual(sorted(TEMPLATES),['C%02d'%i for i in range(1,18)])
    def test_column_joint(self):
        p=self.make('C02',(0,0,7),column_base_z=0,columns_confirmed=True)
        self.assertIn('column',template_members(p,p.connection_joint,'C02')['roles'])
        self.assertRaises(ValueError,self.make,'C02',(0,0,7))
    def test_splice(self):
        p=self.make('C03',(0,0,1))
        self.assertEqual(template_members(p,p.connection_joint,'C03')['roles'],['top','top'])
        self.assertRaises(ValueError,self.make,'C03',(0,0,0))
    def test_purlin_node(self):
        p=self.make('C06',(0,0,0),purlin_spacing=5.,purlin_rise=0.)
        self.assertEqual(template_members(p,p.connection_joint,'C06')['roles'],['purlin','top'])
        offset=self.make('C06',(0,0,0),purlin_spacing=5.,purlin_rise=.05)
        info=template_members(offset,offset.connection_joint,'C06')
        self.assertEqual(info['purlin_rise_m'],.05)
        self.assertTrue(info['requires_native_contact'])
        self.assertRaises(ValueError,self.make,'C06',(0,0,0))
    def test_edge_beam(self):
        for k in ('C04','C09'):
            p=self.make(k,(0,0,0),edge_ties=True)
            self.assertEqual(template_members(p,p.connection_joint,k)['roles'],['edge_tie','top'])
            self.assertRaises(ValueError,self.make,k,(0,0,0))
    def test_brace(self):
        p=self.make('C08',(0,0,0),bracing_bays=({'roof':(0,), 'vertical':(), 'bottom':()},))
        self.assertEqual(template_members(p,p.connection_joint,'C08')['roles'],['roof_brace','top'])
        self.assertRaises(ValueError,self.make,'C08',(0,0,0))
    def test_splice_offset(self):
        p=self.make('C07',(0,1,0),purlin_spacing=5.,purlin_rise=.05,spacing=5.)
        self.assertEqual(template_members(p,p.connection_joint,'C07')['roles'],['purlin','purlin'])
        self.assertRaises(ValueError,self.make,'C07',(0,0,0),purlin_spacing=5.)
    def test_unsupported(self):
        for k in ('C05','C10','C11','C12','C13','C14','C15','C16','C17'): self.assertRaises(ValueError,self.make,k)
