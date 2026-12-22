import unittest
from tectra_roof.modules.design_plan import DesignPlan, parse_patches, parse_supports, chain_lines, native_slope_edge
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.adapters.architectural_writer import create_with_transaction

class PlanTests(unittest.TestCase):
    def setUp(self):
        self.p=RoofPatch([(0,0,8),(20,0,12),(20,10,12),(0,10,8)])
    def test_native_slope(self):
        edge,angle=native_slope_edge(self.p)
        self.assertEqual(edge,3)
        self.assertGreater(angle,0)
        self.assertRaises(ValueError,native_slope_edge,RoofPatch([(0,0,8),(20,0,12),(20,10,13),(0,10,9)]))
    def test_duplicate_keys_are_winding_independent(self):
        a=DesignPlan([self.p],'roof','geometric_solid',.2)
        b=DesignPlan([RoofPatch(list(reversed([p.xyz() for p in self.p.points])))],'roof','native_footprint',.3)
        self.assertEqual(a.duplicate_keys,b.duplicate_keys)
    def test_confirmed_supports(self):
        supports=parse_supports('1; 1,0,5; 1,10,5\n1; 19,0,5; 19,10,5',1)
        self.assertRaises(ValueError,DesignPlan,[self.p],'roof_and_frames','geometric_solid',.2,supports=supports)
        p=DesignPlan([self.p],'roof_and_frames','geometric_solid',.2,supports=supports,confirmed=True)
        self.assertEqual(p.member_count,50)
        self.assertEqual(len(p.duplicate_keys),2)
    def test_chain(self):
        a,b,c,d=[p.xyz() for p in self.p.points]
        p=chain_lines([(a,b),(d,c),(a,d),(c,b)])
        self.assertAlmostEqual(p.area,200)
        self.assertRaises(ValueError,chain_lines,[(a,b),(b,c),(a,d)])
    def test_multi_patch_parse(self):
        p=parse_patches('0,0,8\n10,0,8\n0,10,8\n\n20,0,9\n30,0,9\n20,10,9')
        self.assertEqual(len(p),2)
    def test_roof_only_no_frames(self):
        p=DesignPlan([self.p],'roof','native_footprint',.2)
        self.assertEqual(p.member_count,0)

class FakeTransaction(object):
    def __init__(self,owner): self.o=owner
    def begin(self,name): self.o.events.append('begin')
    def commit(self): self.o.events.append('commit')
    def rollback(self): self.o.events.append('rollback')
    def close(self): self.o.events.append('close')
class FakeAdapter(object):
    def __init__(self): self.events=[]
    def transaction(self): return FakeTransaction(self)
    def recovery_status(self): return []
    def operation_history(self): return [{'outcome':'success','host_status':'Committed'}] if 'commit' in self.events else []
class TransactionTests(unittest.TestCase):
    def test_success_only_after_commit(self):
        a=FakeAdapter()
        self.assertEqual(create_with_transaction(a,lambda:[123]),[123])
        self.assertEqual(a.events,['begin','commit','close'])
    def test_partial_generation_rollback(self):
        a=FakeAdapter()
        def fail():
            a.events.append('partial')
            raise ValueError('test')
        self.assertRaises(ValueError,create_with_transaction,a,fail)
        self.assertEqual(a.events,['begin','partial','rollback','close'])
    def test_missing_evidence(self):
        a=FakeAdapter(); a.recovery_status=lambda:[{'host_status':'Pending'}]
        self.assertRaises(RuntimeError,create_with_transaction,a,lambda:[123])

if __name__=='__main__': unittest.main()
