from __future__ import division
import math
import unittest
from tectra_roof.modules.roof_design import RoofPatch, fillet, validate_patches
from tectra_roof.modules.frame_layout import frames, Axes, spans_at

class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.p=RoofPatch([(0,0,8),(20,0,12),(20,10,13),(0,10,9)])
    def test_dual_axis_planarity(self):
        self.assertTrue(self.p.is_planar)
        self.assertAlmostEqual(self.p.height(10,5),10.5)
        self.assertAlmostEqual(self.p.area,200)
    def test_warped(self):
        p=RoofPatch([(0,0,8),(20,0,12),(20,10,14),(0,10,9)])
        self.assertFalse(p.is_planar)
        for v in p.points: self.assertAlmostEqual(p.height(v.x,v.y),v.z)
        self.assertEqual(len(p.triangles),2)
    def test_irregular_concave(self):
        p=RoofPatch([(0,0,8),(20,0,8),(20,5,8),(10,5,8),(10,10,8),(0,10,8)])
        self.assertAlmostEqual(p.area,150)
        self.assertEqual(len(p.triangles),4)
        self.assertRaises(ValueError,p.height,15,7)
    def test_clockwise(self):
        p=RoofPatch(list(reversed([v.xyz() for v in self.p.points])))
        self.assertAlmostEqual(p.height(10,5),10.5)
    def test_invalid(self):
        for rows in (
            [(0,0,0),(2,2,0),(0,2,0),(2,0,0)],
            [(0,0,0),(1,0,0),(0,0,1)],
            [(0,0,0),(1,0,0),(2,0,0)],
            [(0,0,0),(2,0,0),(1,0,0),(1,2,0)],
            [(0,0,0),(1,0,float('nan')),(0,1,1)]):
            self.assertRaises(ValueError,RoofPatch,rows)
    def test_edge_constraints(self):
        p=RoofPatch([v.xyz() for v in self.p.points],[(8,12),(12,13),(13,9),(9,8)])
        self.assertAlmostEqual(p.edge_at(0,.5).z,10)
        self.assertRaises(ValueError,RoofPatch,[v.xyz() for v in self.p.points],[(8,13),(12,13),(13,9),(9,8)])
    def test_virtual_corner(self):
        p=fillet(self.p,0,1,12)
        self.assertTrue(p.is_planar)
        self.assertEqual(len(p.virtual_corners),1)
        self.assertEqual(p.virtual_corners[0][0],(0.,0.,8.))
        self.assertAlmostEqual(p.virtual_corners[0][2],math.pi/2)
        self.assertTrue(199<p.area<200)
        self.assertRaises(ValueError,fillet,self.p,0,30)
    def test_acute_fillet(self):
        p=RoofPatch([(0,0,5),(10,0,5),(3,4,5)])
        f=fillet(p,0,.4)
        self.assertAlmostEqual(f.virtual_corners[0][2],math.atan2(4,3))
        self.assertTrue(f.area<p.area)
    def test_clerestory_patches(self):
        b=RoofPatch([(20,0,15),(30,0,10),(30,10,10),(20,10,15)])
        self.assertEqual(len(validate_patches([self.p,b])),2)
        self.assertRaises(ValueError,validate_patches,[self.p,self.p])

class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.p=RoofPatch([(0,0,8),(20,0,12),(18,10,11.6),(0,10,8)])
        self.supports=[[(1,0,5),(1,10,5)],[(19,0,5),(17,10,5)]]
    def make(self,kind='Pratt',**kw):
        args=dict(angle_deg=0,spacing=4,panels=6,thickness=.2,clearance=.15,min_bottom=4.5,min_depth=.4,kind=kind)
        args.update(kw); return frames(self.p,self.supports,**args)
    def test_adaptive(self):
        f=self.make()
        self.assertEqual(len(f),3)
        self.assertGreater(f[0].support_span[1]-f[0].support_span[0],f[-1].support_span[1]-f[-1].support_span[0])
        self.assertLess(f[1].position-f[0].position,4)
        self.assertEqual(len(f[0].members),25)
        self.assertAlmostEqual(f[0].bottom[0].z,5)
        self.assertGreater(f[0].roof_span[1],f[0].support_span[1])
    def test_patterns(self):
        a,b,c=[self.make(k)[0] for k in ('Pratt','Howe','Warren with verticals')]
        d=lambda f:[m.to_dict() for m in f.members if m.role=='diagonal']
        self.assertNotEqual(d(a),d(b)); self.assertNotEqual(d(b),d(c))
    def test_refusals(self):
        self.assertRaises(ValueError,self.make,min_bottom=6)
        self.assertRaises(ValueError,self.make,min_depth=20)
        self.assertRaises(ValueError,self.make,spacing=0)
        self.assertRaises(ValueError,self.make,panels=1)
        self.assertRaises(ValueError,self.make,positions=[1,1])
    def test_nonplanar_breaks(self):
        p=RoofPatch([(0,0,8),(20,0,8),(20,10,10),(0,10,8)])
        f=frames(p,[[(1,0,5),(1,10,5)],[(19,0,5),(19,10,5)]],0,10,3,.2,.1,4,.4)[0]
        self.assertGreater(len(f.top),4)
        for a,b in zip(f.top,f.top[1:]):
            x=(a.x+b.x)/2.; y=(a.y+b.y)/2.
            self.assertAlmostEqual((a.z+b.z)/2.,p.height(x,y)-.3)
    def test_disconnected_spans(self):
        p=RoofPatch([(0,0,8),(10,0,8),(10,10,8),(7,10,8),(7,3,8),(3,3,8),(3,10,8),(0,10,8)])
        self.assertEqual(len(spans_at(p,Axes(p.plan[0],0),5)),2)
        self.assertRaises(ValueError,frames,p,[[(1,4,5),(1,9,5)],[(9,4,5),(9,9,5)]],0,4,4,.2,.1,4,.5)
    def test_rotated(self):
        p=RoofPatch([(0,0,8),(10,0,8),(10,20,10),(0,20,10)])
        f=frames(p,[[(0,1,5),(10,1,5)],[(0,19,5),(10,19,5)]],90,4,4,.2,.1,4,.5)
        self.assertEqual(len(f),3)
        self.assertAlmostEqual(f[0].bottom[0].x,f[0].bottom[-1].x)
        self.assertAlmostEqual(abs(f[0].bottom[0].y-f[0].bottom[-1].y),18)

if __name__=='__main__': unittest.main()
