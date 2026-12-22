"""Phase 02/03 development slice: simple polygon roofs in project metres.
No Autodesk dependency. Straight plan edges, independent vertex elevations,
deterministic piecewise-linear interpolation, and convex planar fillets.
"""
from __future__ import division
import math
from tectra_roof.contracts.geometry import Point, Segment, Boundary, Surface, ImmutableContract, finite, TOLERANCE_M

EPS = TOLERANCE_M
MAX_VERTICES = 256
MAX_COORD = 100000.0

def _xy(p):
    return p.x, p.y

def _dist(a,b):
    return math.hypot(a[0]-b[0], a[1]-b[1])

def _cross(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

def _orient(a,b,c):
    d = _cross(a,b,c)
    tol = EPS * max(_dist(a,b), _dist(a,c), EPS)
    return 1 if d > tol else (-1 if d < -tol else 0)

def _on(a,b,p):
    return (_orient(a,b,p) == 0 and min(a[0],b[0])-EPS <= p[0] <= max(a[0],b[0])+EPS
            and min(a[1],b[1])-EPS <= p[1] <= max(a[1],b[1])+EPS)

def _intersects(a,b,c,d):
    x,y,z,w = _orient(a,b,c),_orient(a,b,d),_orient(c,d,a),_orient(c,d,b)
    return (x*y < 0 and z*w < 0) or (x==0 and _on(a,b,c)) or (y==0 and _on(a,b,d)) or (z==0 and _on(c,d,a)) or (w==0 and _on(c,d,b))

def _area(poly):
    a=poly[0]
    return sum(_cross(a,poly[i],poly[i+1]) for i in range(1,len(poly)-1))/2.

def _inside_triangle(p,a,b,c):
    return min(_orient(a,b,p),_orient(b,c,p),_orient(c,a,p)) >= 0

def _triangulate(poly):
    # All triangles are CCW in plan, irrespective of input winding.
    indices=list(range(len(poly)))
    if _area(poly)<0: indices.reverse()
    triangles=[]
    while len(indices)>3:
        for i,k in enumerate(indices):
            a,b,c=indices[i-1],k,indices[(i+1)%len(indices)]
            if _orient(poly[a],poly[b],poly[c]) != 1: continue
            if any(_inside_triangle(poly[j],poly[a],poly[b],poly[c])
                   for j in indices if j not in (a,b,c)): continue
            triangles.append((a,b,c)); del indices[i]; break
        else: raise ValueError('Boundary cannot be triangulated at the configured tolerance')
    if _orient(*(poly[i] for i in indices)) != 1: raise ValueError('Degenerate final triangle')
    triangles.append(tuple(indices))
    area=sum(_cross(*(poly[i] for i in t))/2. for t in triangles)
    if abs(area-abs(_area(poly))) > max(EPS*EPS,abs(area)*1e-9):
        raise ValueError('Triangulation area mismatch')
    return tuple(triangles)

def _point(row):
    if type(row) is Point: p=row
    else:
        if not isinstance(row,(tuple,list)) or len(row)!=3: raise ValueError('Expected x,y,z')
        p=Point(*row)
    if max(abs(x) for x in p.xyz())>MAX_COORD: raise ValueError('Coordinates exceed supported project range')
    return p

def contains(poly,p,strict=False):
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if _on(a,b,p): return not strict
    inside=False
    for a,b in zip(poly,poly[1:]+poly[:1]):
        if (a[1]>p[1])!=(b[1]>p[1]):
            if p[0]<a[0]+(p[1]-a[1])*(b[0]-a[0])/(b[1]-a[1]): inside=not inside
    return inside

class RoofPatch(ImmutableContract):
    __slots__=('points','plan','triangles','surface','area','is_planar','plane','virtual_corners')
    def __init__(self,vertices,edge_elevations=None,virtual_corners=()):
        pts=tuple(_point(row) for row in vertices)
        if not 3<=len(pts)<=MAX_VERTICES: raise ValueError('Roof requires 3 to 256 distinct corners')
        poly=tuple(_xy(p) for p in pts); n=len(poly)
        for i in range(n):
            for j in range(i):
                if _dist(poly[i],poly[j])<=EPS: raise ValueError('Duplicate or zero-length plan vertex')
        for i in range(n):
            a,b,c=poly[i-1],poly[i],poly[(i+1)%n]
            if _orient(a,b,c)==0 and ((a[0]-b[0])*(c[0]-b[0])+(a[1]-b[1])*(c[1]-b[1]))>0:
                raise ValueError('Overlapping adjacent edges')
            for j in range(i+1,n):
                if j==i+1 or (i==0 and j==n-1): continue
                if _intersects(poly[i],poly[(i+1)%n],poly[j],poly[(j+1)%n]):
                    raise ValueError('Self-intersecting or touching nonadjacent edges')
        area=abs(_area(poly))
        if area<=EPS*EPS: raise ValueError('Degenerate plan area')
        if edge_elevations is not None:
            rows=tuple(edge_elevations)
            if len(rows)!=n: raise ValueError('One start/end elevation pair per edge')
            for i,row in enumerate(rows):
                if len(row)!=2 or abs(finite(row[0])-pts[i].z)>EPS or abs(finite(row[1])-pts[(i+1)%n].z)>EPS:
                    raise ValueError('Conflicting corner and edge elevations')
        triangles=_triangulate(poly)
        a,b,c=[pts[i] for i in triangles[0]]
        den=_cross(_xy(a),_xy(b),_xy(c))
        sx=((b.z-a.z)*(c.y-a.y)-(c.z-a.z)*(b.y-a.y))/den
        sy=((b.x-a.x)*(c.z-a.z)-(c.x-a.x)*(b.z-a.z))/den
        plane=(a.x,a.y,a.z,finite(sx),finite(sy))
        planar=all(abs(p.z-(a.z+sx*(p.x-a.x)+sy*(p.y-a.y)))<=EPS for p in pts)
        self.points=pts; self.plan=poly; self.triangles=triangles; self.area=area
        self.is_planar=planar; self.plane=plane
        self.surface=Surface(Boundary(tuple(Segment(p,q) for p,q in zip(pts,pts[1:]+pts[:1]))),tuple(p.z for p in pts))
        self.virtual_corners=tuple(virtual_corners)
    def height(self,x,y):
        p=(finite(x),finite(y))
        for t in self.triangles:
            a,b,c=[self.plan[i] for i in t]
            if not _inside_triangle(p,a,b,c): continue
            den=_cross(a,b,c); wa=_cross(b,c,p)/den; wb=_cross(c,a,p)/den
            return finite(wa*self.points[t[0]].z+wb*self.points[t[1]].z+(1-wa-wb)*self.points[t[2]].z)
        raise ValueError('Point lies outside roof surface')
    def edge_at(self,index,t):
        if not 0<=index<len(self.points): raise ValueError('Invalid edge index')
        return self.surface.boundary.segments[index].at(t)
    def to_dict(self):
        return {'vertices':[list(p.xyz()) for p in self.points],
                'triangles':[list(t) for t in self.triangles],
                'surface_mode':'planar' if self.is_planar else 'segmented',
                'virtual_corners':[list(v) for v in self.virtual_corners]}

def fillet(patch,index,radius,segments=12):
    """Preserve virtual vertex, angle, tangent points and tangent elevations.
    Planar convex straight-edge corner only; sampled arc, not a native 3D arc.
    """
    if not isinstance(patch,RoofPatch) or not patch.is_planar: raise ValueError('Planar patch required for this fillet mode')
    n=len(patch.points)
    if type(index) is not int or not 0<=index<n or type(segments) is not int or not 2<=segments<=64:
        raise ValueError('Invalid corner or segmentation')
    radius=finite(radius)
    if radius<=EPS: raise ValueError('Positive fillet radius required')
    a,b,c=patch.plan[index-1],patch.plan[index],patch.plan[(index+1)%n]
    direction=1 if _area(patch.plan)>0 else -1
    if _orient(a,b,c)!=direction: raise ValueError('Only convex, non-collinear corners supported')
    l1,l2=_dist(a,b),_dist(c,b)
    u=((a[0]-b[0])/l1,(a[1]-b[1])/l1); v=((c[0]-b[0])/l2,(c[1]-b[1])/l2)
    theta=math.acos(max(-1.,min(1.,u[0]*v[0]+u[1]*v[1])))
    d=radius/math.tan(theta/2.)
    if d<=EPS or d>=min(l1,l2)-EPS: raise ValueError('Fillet does not fit adjacent edges')
    t1=(b[0]+d*u[0],b[1]+d*u[1]); t2=(b[0]+d*v[0],b[1]+d*v[1])
    bis=(u[0]+v[0],u[1]+v[1]); norm=math.hypot(*bis)
    center_dist=radius/math.sin(theta/2.)
    center=(b[0]+center_dist*bis[0]/norm,b[1]+center_dist*bis[1]/norm)
    start=math.atan2(t1[1]-center[1],t1[0]-center[0])
    sweep=direction*(math.pi-theta)
    samples=[t1]+[(center[0]+radius*math.cos(start+sweep*i/segments),
                   center[1]+radius*math.sin(start+sweep*i/segments)) for i in range(1,segments)]+[t2]
    arc=tuple(Point(x,y,patch.height(x,y)) for x,y in samples)
    record=(patch.points[index].xyz(),radius,theta,arc[0].xyz(),arc[-1].xyz(),sweep,
            radius*abs(sweep),radius*(1-math.cos(abs(sweep)/(2*segments))))
    return RoofPatch(patch.points[:index]+arc+patch.points[index+1:],
                     virtual_corners=patch.virtual_corners+(record,))

def validate_patches(patches):
    """Adjacent patches may share a boundary; overlapping XY interiors refused."""
    patches=tuple(patches)
    if not 1<=len(patches)<=16 or any(not isinstance(p,RoofPatch) for p in patches): raise ValueError('Expected 1 to 16 roof patches')
    for i,a in enumerate(patches):
        for b in patches[:i]:
            for p,q in zip(a.plan,a.plan[1:]+a.plan[:1]):
                for s,t in zip(b.plan,b.plan[1:]+b.plan[:1]):
                    if _orient(p,q,s)*_orient(p,q,t)<0 and _orient(s,t,p)*_orient(s,t,q)<0:
                        raise ValueError('Roof patch interiors cross')
            for left,right in ((a,b),(b,a)):
                if any(contains(right.plan,p,True) for p in left.plan): raise ValueError('Roof patch interiors overlap')
                # Triangle centroids and edge midpoints catch coincident and shared-edge overlap.
                probes=[tuple(sum(left.plan[k][axis] for k in tri)/3. for axis in (0,1)) for tri in left.triangles]
                probes += [((p[0]+q[0])/2.,(p[1]+q[1])/2.) for p,q in zip(left.plan,left.plan[1:]+left.plan[:1])]
                if any(contains(right.plan,p,True) for p in probes): raise ValueError('Roof patch interiors overlap')
    return patches
