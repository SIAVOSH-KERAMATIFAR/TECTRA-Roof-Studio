import copy
import unittest
from tectra_roof.contracts.project import Component, ProjectRegistry
from tectra_roof.modules.owned_roof import geometry_digest, validate_owned_roof
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.design_plan import DesignPlan

class OwnedRoofTests(unittest.TestCase):
    def setUp(self):
        self.patch=RoofPatch([(0,0,8),(20,0,12),(20,10,12),(0,10,8)])
        self.faces=[[[[0,0,0],[1,0,0]],[[1,0,0],[0,1,0]],[[0,1,0],[0,0,0]]]]
        self.digest=geometry_digest([(1,self.faces)])
        cfg={'representation':'geometric_solid','element_unique_id':'uid','patch':self.patch.to_dict(),'vertical_thickness_m':.2,'geometry_sha256':self.digest}
        c=Component('s','c','M02','0.3.0','o',[],False,cfg)
        reg=ProjectRegistry('s'); reg.add(c)
        self.tag={'schema':1,'kind':'component','component':c.to_dict()}
        self.system={'schema':1,'kind':'system','registry':reg.to_dict(),'elements':['uid'],'duplicate_keys':list(DesignPlan([self.patch],'roof','geometric_solid',.2).duplicate_keys)}
    def read(self,uid='uid',digest=None,systems=None):
        return validate_owned_roof(uid,'tectra-roof-studio','c',self.tag,[self.system] if systems is None else systems,self.digest if digest is None else digest)
    def test_roundtrip(self):
        p,t,s,c=self.read()
        self.assertEqual(p.to_dict(),self.patch.to_dict()); self.assertEqual((t,s,c),(.2,'s','c'))
    def test_separate_framing_key(self):
        p,t,s,c=self.read()
        plan=DesignPlan([p],'frames_existing','geometric_solid',t,supports=[[[[1,0,5],[1,10,5]],[[19,0,5],[19,10,5]]]],confirmed=True)
        self.assertFalse(set(plan.duplicate_keys).intersection(self.system['duplicate_keys']))
        self.assertEqual(plan.member_count,50)
    def test_digest_order_and_change(self):
        self.assertEqual(self.digest,geometry_digest([(1,[list(reversed(self.faces[0]))])]))
        f=copy.deepcopy(self.faces); f[0][0][0][0]=.01
        self.assertNotEqual(self.digest,geometry_digest([(1,f)]))
        self.assertRaises(ValueError,self.read,digest=geometry_digest([(1,f)]))
    def test_foreign_stale_or_ambiguous(self):
        self.assertRaises(ValueError,self.read,uid='copied')
        self.assertRaises(ValueError,self.read,systems=[])
        self.assertRaises(ValueError,self.read,systems=[self.system,self.system])
        self.system['duplicate_keys']=[]
        self.assertRaises(ValueError,self.read)
    def test_manual_and_record_mismatch(self):
        self.tag['component']['manual_modified']=True
        self.assertRaises(ValueError,self.read)
        self.tag['component']['manual_modified']=False
        self.tag['component']['configuration']['vertical_thickness_m']=.3
        self.assertRaises(ValueError,self.read)

if __name__=='__main__': unittest.main()
