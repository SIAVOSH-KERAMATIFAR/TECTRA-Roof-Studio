import unittest
from tectra_roof.modules.profile_rules import verify_face_contact,verify_no_interpenetration

class ContactTests(unittest.TestCase):
    def setUp(self):
        self.a=[('a',((0,0,0),(1,1,1)))]; self.b=[('b',((0,0,1),(1,1,2)))]
    def test_contact_area(self):
        e=verify_face_contact(self.a,self.b,lambda a,b:0.,lambda a,b:(2.,10.),lambda a:(1.,6.))
        self.assertEqual(e['contact_area_m2'],1.)
        self.assertFalse(e['engineering_verified'])
    def test_gap_and_intersection_rejected(self):
        for intersection,union in ((0.,(2.,12.)),(.01,(1.99,10.)),(0.,(1.9,10.))):
            self.assertRaises(ValueError,verify_face_contact,self.a,self.b,lambda a,b:intersection,lambda a,b:union,lambda a:(1.,6.))
        self.assertRaises(ValueError,verify_face_contact,self.a,[('b',((0,0,1.05),(1,1,2)))],lambda a,b:0.,lambda a,b:(2.,10.),lambda a:(1.,6.))
    def test_nonincident_bracing(self):
        overlapping=[('b',((0,0,.5),(1,1,2)))]
        self.assertRaises(ValueError,verify_no_interpenetration,self.a,overlapping,lambda a,b:.01)
        self.assertTrue(verify_no_interpenetration(self.a,overlapping,lambda a,b:0.))
