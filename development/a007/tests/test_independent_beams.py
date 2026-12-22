import unittest
from tectra_roof.modules.independent_beams import BeamInput, parse_beams, collinear_overlap, verify_distinct

def beam(a,b,role='primary_beam'):
    return BeamInput(role,a,b,'symbol',0).member

class IndependentBeamTests(unittest.TestCase):
    def test_roles_and_native_identity(self):
        entries=parse_beams('transfer_beam;0,0,6;20,0,6;2;30\nedge_beam;20,0,6;20,10,7;1;0',['a','b'])
        self.assertEqual(entries[0].symbol_uid,'b')
        self.assertEqual(entries[0].rotation,30)
        self.assertEqual(entries[1].member.end.z,7)
    def test_overlap_cross_role_reversed_and_partial(self):
        a=beam((0,0,0),(10,0,0)); b=beam((15,0,0),(5,0,0),'transfer_beam')
        self.assertTrue(collinear_overlap(a,b))
        self.assertRaises(ValueError,verify_distinct,[a,b])
    def test_shared_end_and_parallel_offset(self):
        a=beam((0,0,0),(10,0,0))
        self.assertTrue(verify_distinct([a,beam((10,0,0),(20,0,0)),beam((0,0,.01),(10,0,.01))]))
    def test_invalid(self):
        for row in ('primary_beam;0,0,0;0,0,2;1;0','other;0,0,0;2,0,0;1;0','primary_beam;0,0,0;2,0,0;2;0'):
            self.assertRaises(ValueError,parse_beams,row,['a'])
