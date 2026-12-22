import math
import unittest
from tectra_roof.modules.profile_rules import bounds, overlap, same_rotation, check_profile

class PhysicalRuleTests(unittest.TestCase):
    def setUp(self):
        self.member=[('beam',bounds([(0,0,4),(2,1,6)]))]
        self.roof=[('roof',bounds([(0,0,5),(3,2,7)]))]
    def test_bounds_and_rotation(self):
        self.assertTrue(overlap(self.member[0][1],self.roof[0][1]))
        self.assertTrue(same_rotation(2*math.pi,0))
        self.assertTrue(same_rotation(math.pi/4,45))
        self.assertFalse(same_rotation(math.pi/4,0))
        self.assertFalse(overlap(bounds([(0,0,0),(1,1,1)]),bounds([(1,0,0),(2,1,1)])))
    def test_actual_minimum(self):
        self.assertRaises(ValueError,check_profile,self.member,self.roof,4.1,lambda a,b:0)
        self.assertEqual(check_profile(self.member,self.roof,3.9,lambda a,b:0)['min_z_m'],4.)
    def test_native_intersection(self):
        self.assertRaises(ValueError,check_profile,self.member,self.roof,None,lambda a,b:.0001)
        self.assertEqual(check_profile(self.member,self.roof,None,lambda a,b:0)['boolean_checks'],1)
        self.assertRaises(ValueError,check_profile,self.member,self.roof,None,lambda a,b:float('nan'))
    def test_missing_and_failed_geometry(self):
        self.assertRaises(ValueError,check_profile,[],self.roof,None,lambda a,b:0)
        def unavailable(a,b): raise RuntimeError('native boolean failed')
        self.assertRaises(RuntimeError,check_profile,self.member,self.roof,None,unavailable)
    def test_non_intersecting_bounds_do_not_call_native(self):
        distant=[('roof',bounds([(0,0,8),(2,1,9)]))]
        def bad(a,b): raise AssertionError('unnecessary boolean')
        self.assertEqual(check_profile(self.member,distant,None,bad)['boolean_checks'],0)
