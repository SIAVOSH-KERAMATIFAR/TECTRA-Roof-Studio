"""Phase 06/08 geometric purlin and vertical clerestory increment.
No profile sizing, load checks, weatherproofing or connection design.
"""
from __future__ import division
import math
from tectra_roof.contracts.geometry import Point, ImmutableContract, finite, Segment
from tectra_roof.modules.roof_design import EPS, _dist, RoofPatch
from tectra_roof.modules.frame_layout import Member

def _cross(a,b): return a[0]*b[1]-a[1]*b[0]
def _sub(a,b): return (a[0]-b[0],a[1]-b[1])

def _segment_breaks(patch,a,b):
    start=(a.x,a.y); delta=(b.x-a.x,b.y-a.y)
    norm=math.hypot(*delta)
    if norm<=EPS: raise ValueError('Secondary member requires a nonzero plan span')
    params=[0.,1.]
    for tri in patch.triangles:
        points=[patch.plan[i] for i in tri]
        for p,q in zip(points,points[1:]+points[:1]):
            e=_sub(q,p); rel=_sub(p,start); den=_cross(delta,e)
            if abs(den)<=EPS*max(norm,math.hypot(*e)):
                if abs(_cross(rel,delta))<=EPS*norm:
                    for point in (p,q):
                        v=_sub(point,start); t=(v[0]*delta[0]+v[1]*delta[1])/(norm*norm)
                        if 0<t<1: params.append(t)
                continue
            t=_cross(rel,e)/den; u=_cross(rel,delta)/den
            if -EPS/norm<=t<=1+EPS/norm and -EPS<=u<=1+EPS: params.append(max(0.,min(1.,t)))
    out=[]
    for t in sorted(params):
        if not out or (t-out[-1])*norm>EPS: out.append(t)
    return out

def verify_below_surface(patch,a,b,roof_thickness):
    """Check all triangle crossings and interval midpoints, not just endpoints."""
    seg=Segment(a,b)
    ts=_segment_breaks(patch,a,b)
    probes=ts+[(x+y)/2. for x,y in zip(ts,ts[1:])]
    for t in probes:
        p=seg.at(t)
        if p.z>patch.height(p.x,p.y)-roof_thickness+EPS:
            raise ValueError('Straight secondary member crosses the roof underside')
    return True

def _top_at(frame,fraction,rise):
    a=frame.top[0]; b=frame.top[-1]; length=_dist((a.x,a.y),(b.x,b.y)); goal=fraction*length
    for p,q in zip(frame.top,frame.top[1:]):
        dp=_dist((a.x,a.y),(p.x,p.y)); dq=_dist((a.x,a.y),(q.x,q.y))
        if dp-EPS<=goal<=dq+EPS:
            hit=Segment(p,q).at(max(0.,min(1.,(goal-dp)/(dq-dp))))
            return Point(hit.x,hit.y,hit.z+rise)
    raise ValueError('Purlin station outside top chord')

class SecondaryMember(ImmutableContract):
    __slots__=('member','left_frame','right_frame','station')
    def __init__(self,member,left,right,station):
        self.member=member; self.left_frame=left; self.right_frame=right; self.station=station
    def to_dict(self):
        result=self.member.to_dict()
        result.update(left_frame=self.left_frame,right_frame=self.right_frame,station=self.station)
        return result

def purlins(patch,frames,spacing,rise,roof_thickness,top_clearance):
    spacing,rise,roof_thickness,top_clearance=map(finite,(spacing,rise,roof_thickness,top_clearance))
    if len(frames)<2: raise ValueError('Purlins require at least two supported frames per patch')
    if spacing<=EPS or rise<0 or rise>top_clearance+EPS: raise ValueError('Invalid purlin spacing or centerline rise')
    maximum=max(f.support_span[1]-f.support_span[0] for f in frames)
    n=int(math.ceil(maximum/spacing))
    if not 1<=n<=128 or (n+1)*(len(frames)-1)>4000: raise ValueError('Too many secondary members')
    result=[]
    for j,(left,right) in enumerate(zip(frames,frames[1:])):
        for i in range(n+1):
            t=i/n; a=_top_at(left,t,rise); b=_top_at(right,t,rise)
            verify_below_surface(patch,a,b,roof_thickness)
            result.append(SecondaryMember(Member('purlin',a,b),j,j+1,t))
    return tuple(result)

class ClerestoryPanel(ImmutableContract):
    __slots__=('lower_patch','upper_patch','points','normal','thickness','area','gap')
    def __init__(self,lower,upper,points,normal,thickness):
        self.lower_patch=lower; self.upper_patch=upper; self.points=tuple(points)
        self.normal=normal; self.thickness=thickness
        self.gap=(points[3].z-points[0].z,points[2].z-points[1].z)
        self.area=_dist((points[0].x,points[0].y),(points[1].x,points[1].y))*sum(self.gap)/2.
    def to_dict(self):
        return {'lower_patch':self.lower_patch,'upper_patch':self.upper_patch,
                'vertices':[list(p.xyz()) for p in self.points],'normal':list(self.normal),
                'thickness_m':self.thickness,'area_m2':self.area,'clear_panel_heights_m':list(self.gap)}

def clerestory_panel(patches,pair,roof_thickness,panel_thickness,clearance):
    if len(pair)!=4 or any(type(i) is not int for i in pair): raise ValueError('Clerestory requires patch,edge,patch,edge indices')
    ia,ea,ib,eb=pair
    if not 0<=ia<len(patches) or not 0<=ib<len(patches) or ia==ib: raise ValueError('Invalid clerestory patch pair')
    a,b=patches[ia],patches[ib]
    if not a.is_planar or not b.is_planar: raise ValueError('Vertical clerestory increment requires two planar patches')
    if not 0<=ea<len(a.points) or not 0<=eb<len(b.points): raise ValueError('Invalid clerestory edge')
    x,y=a.points[ea],a.points[(ea+1)%len(a.points)]
    z,w=b.points[eb],b.points[(eb+1)%len(b.points)]
    xy=lambda p:(p.x,p.y)
    if _dist(xy(x),xy(w))<=EPS and _dist(xy(y),xy(z))<=EPS: z,w=w,z
    if _dist(xy(x),xy(z))>EPS or _dist(xy(y),xy(w))>EPS:
        raise ValueError('Clerestory edges must coincide in plan')
    roof_thickness,panel_thickness,clearance=map(finite,(roof_thickness,panel_thickness,clearance))
    if roof_thickness<=EPS or not EPS<panel_thickness<=.5 or clearance<=EPS: raise ValueError('Invalid clerestory thickness or clearance')
    if z.z>x.z and w.z>y.z: low,high,lo,hi=(x,y),(z,w),ia,ib
    elif x.z>z.z and y.z>w.z: low,high,lo,hi=(z,w),(x,y),ib,ia
    else: raise ValueError('Crossed or zero clerestory elevation gap')
    length=_dist(xy(low[0]),xy(low[1])); nx=-(low[1].y-low[0].y)/length; ny=(low[1].x-low[0].x)/length
    drift=max(abs(p.plane[3]*nx+p.plane[4]*ny) for p in (a,b))*panel_thickness/2.
    if clearance<=drift+EPS: raise ValueError('Panel clearance insufficient for adjacent roof slopes and thickness')
    bottom=[Point(p.x,p.y,p.z+clearance) for p in low]
    top=[Point(low[i].x,low[i].y,high[i].z-roof_thickness-clearance) for i in (0,1)]
    if any(t.z-b.z<=EPS for t,b in zip(top,bottom)): raise ValueError('Insufficient clerestory clear height')
    return ClerestoryPanel(lo,hi,bottom+list(reversed(top)),(nx,ny,0.),panel_thickness)
