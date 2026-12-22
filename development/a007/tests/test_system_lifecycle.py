import unittest
from tectra_roof.contracts.project import Component, ProjectRegistry
from tectra_roof.modules.system_lifecycle import fingerprint, validate_members, deletion_ids, section_box, schedule_csv

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        r=ProjectRegistry('s'); a=Component('s','a','M02','0.3.0','op',[],False,{})
        b=Component('s','b','M05','0.3.0','op',['a'],False,{})
        r.add(a); r.add(b)
        self.obs={'uid-a':{'tag':{'schema':1,'kind':'component','component':a.to_dict()},'fingerprint':'fa'},
                  'uid-b':{'tag':{'schema':1,'kind':'component','component':b.to_dict()},'fingerprint':'fb'}}
        self.record={'schema':1,'kind':'system','registry':r.to_dict(),'elements':['uid-a','uid-b'],'element_fingerprints':{'uid-a':'fa','uid-b':'fb'}}
    def test_exact(self): self.assertEqual(deletion_ids(self.record,self.obs,[]),('uid-a','uid-b'))
    def test_manual(self):
        self.obs['uid-a']['fingerprint']='changed'
        self.assertEqual(validate_members(self.record,self.obs)[0]['status'],'changed')
        self.assertRaises(ValueError,deletion_ids,self.record,self.obs,[])
    def test_legacy_and_external(self):
        self.assertRaises(ValueError,deletion_ids,self.record,self.obs,['other-system'])
        self.record.pop('element_fingerprints')
        self.assertRaises(ValueError,deletion_ids,self.record,self.obs,[])
    def test_copied(self):
        self.obs['uid-copy']=self.obs['uid-a']
        self.assertRaises(ValueError,validate_members,self.record,self.obs)
    def test_section(self):
        origin,basis,lo,hi=section_box([(0,0,0),(35,30,12)],0,.5)
        self.assertEqual(origin,(17.5,15.,6.))
        self.assertEqual(lo,(-18.,-6.5,-15.5)); self.assertEqual(hi,(18.,6.5,15.5))
    def test_csv_and_digest(self):
        self.assertEqual(fingerprint({'b':2,'a':1}),fingerprint({'a':1,'b':2}))
        self.assertIn("'=1+1",schedule_csv([{'role':'=1+1'}]))
