"""Phase 04/05 geometric frame layout and adaptive truss member centerlines.
Explicit intended support lines only. Not a structural analysis/design solver.
"""
from __future__ import division
import math
from tectra_roof.contracts.geometry import Point, finite, ImmutableContract, Segment
from tectra_roof.modules.roof_design import RoofPatch, EPS, _point, _dist, contains

MAX_FRAMES=200
MAX_MEMBERS=20000

def _unique(values):
    out=[]
    for v in sorted(values):
        if not out or abs(v-out[-1])>EPS: out.append(v)
    return out

class Axes(ImmutableContract):
    __slots__=('origin','c','s')
    def __init__(self,origin,angle_deg):
        self.origin=origin; a=math.radians(finite(angle_deg)%360.)
        self.c=math.cos(a); self.s=math.sin(a)
    def uv(self,p):
        x,y=p[0]-self.origin[0],p[1]-self.origin[1]
        return x*self.c+y*self.s,-x*self.s+y*self.c
    def xy(self,u,v):
        return self.origin[0]+u*self.c-v*self.s,self.origin[1]+u*self.s+v*self.c

def _edge_hit(a,b,v):
    # Coincident frame/edge is not a unique point; for roof boundary,
    # use endpoint stations and classify each interval by its midpoint.
    if abs(b[1]-a[1])<=EPS:
        return [a[0],b[0]] if abs(v-a[1])<=EPS else []
    t=(v-a[1])/(b[1]-a[1])
    if t< -EPS or t>1+EPS: return []
    return [a[0]+max(0.,min(1.,t))*(b[0]-a[0])]

def spans_at(patch,axes,v):
    poly=tuple(axes.uv(p) for p in patch.plan)
    hits=_unique([u for a,b in zip(poly,poly[1:]+poly[:1]) for u in _edge_hit(a,b,v)])
    spans=[]
    for a,b in zip(hits,hits[1:]):
        if b-a>EPS and contains(patch.plan,axes.xy((a+b)/2.,v),True):
            if spans and abs(spans[-1][1]-a)<=EPS: spans[-1]=(spans[-1][0],b)
            else: spans.append((a,b))
    return spans

def _support_uv(line,axes):
    if len(line)!=2: raise ValueError('Support line requires two XYZ endpoints')
    a,b=map(_point,line); au,av=axes.uv((a.x,a.y)); bu,bv=axes.uv((b.x,b.y))
    if abs(bv-av)<=EPS: raise ValueError('Support line must cross frame direction')
    return (au,av,a.z),(bu,bv,b.z)

def _support_at(line,v):
    a,b=line; t=(v-a[1])/(b[1]-a[1])
    if not -EPS<=t<=1+EPS: raise ValueError('Frame outside intended support line')
    t=max(0.,min(1.,t)); return a[0]+t*(b[0]-a[0]),a[2]+t*(b[2]-a[2])

class Member(ImmutableContract):
    __slots__=('role','start','end')
    def __init__(self,role,start,end):
        Segment(start,end)
        self.role=role; self.start=start; self.end=end
    def to_dict(self):
        return {'role':self.role,'start':list(self.start.xyz()),'end':list(self.end.xyz())}

class Frame(ImmutableContract):
    __slots__=('position','roof_span','support_span','top','bottom','members')
    def __init__(self,position,roof_span,support_span,top,bottom,members):
        self.position=position; self.roof_span=roof_span; self.support_span=support_span
        self.top=tuple(top); self.bottom=tuple(bottom); self.members=tuple(members)

def frames(patch,supports,angle_deg,spacing,panels,thickness,clearance,min_bottom,min_depth,kind='Pratt',positions=None):
    if not isinstance(patch,RoofPatch) or len(supports)!=2: raise ValueError('Each patch needs two explicit intended support lines')
    if kind not in ('Pratt','Howe','Warren with verticals'): raise ValueError('Unsupported truss pattern')
    spacing,thickness,clearance,min_bottom,min_depth=map(finite,(spacing,thickness,clearance,min_bottom,min_depth))
    if spacing<=EPS or thickness<=EPS or clearance<0 or min_depth<=EPS: raise ValueError('Invalid spacing, thickness, clearance or depth')
    if type(panels) is not int or not 2<=panels<=64: raise ValueError('Panel count must be 2 to 64')
    axes=Axes(patch.plan[0],angle_deg); lines=tuple(_support_uv(l,axes) for l in supports)
    lo=max(min(a[1],b[1]) for a,b in lines); hi=min(max(a[1],b[1]) for a,b in lines)
    if hi-lo<=EPS: raise ValueError('Support lines have no common frame range')
    d0=_support_at(lines[1],lo)[0]-_support_at(lines[0],lo)[0]
    d1=_support_at(lines[1],hi)[0]-_support_at(lines[0],hi)[0]
    if abs(d0)<=EPS or abs(d1)<=EPS or d0*d1<0: raise ValueError('Support lines cross or coincide within the layout extent')
    # No silent unsupported frames: both ends of each frame must lie in the same valid roof interval.
    if positions is None:
        count=int(math.ceil((hi-lo)/spacing))
        if not 1<=count<=MAX_FRAMES: raise ValueError('Frame count exceeds limit')
        positions=[lo+(i+.5)*(hi-lo)/count for i in range(count)]
    else:
        positions=tuple(finite(v) for v in positions)
        if not 1<=len(positions)<=MAX_FRAMES or len(_unique(positions))!=len(positions) or any(v<lo-EPS or v>hi+EPS for v in positions):
            raise ValueError('Invalid manual frame stations in local cross-frame metres')
        positions=sorted(positions)
    result=[]; total=0
    for v in positions:
        support=sorted(_support_at(line,v) for line in lines); (u0,z0),(u1,z1)=support
        if u1-u0<=EPS: raise ValueError('Coincident or crossed supports')
        intervals=spans_at(patch,axes,v)
        covering=[(a,b) for a,b in intervals if a-EPS<=u0 and u1<=b+EPS]
        if len(covering)!=1: raise ValueError('Unsupported frame or roof opening between intended supports')
        if len(intervals)!=1: raise ValueError('Multiple roof spans require a separate support layout')
        stations=[u0+(u1-u0)*i/panels for i in range(panels+1)]
        # Include surface triangle breaks: no chord bridges over a piecewise-linear kink.
        if not patch.is_planar:
            for tri in patch.triangles:
                p=[axes.uv(patch.plan[i]) for i in tri]
                for a,b in zip(p,p[1:]+p[:1]):
                    stations.extend(u for u in _edge_hit(a,b,v) if u0+EPS<u<u1-EPS)
        stations=_unique(stations)
        if len(stations)>256: raise ValueError('Too many surface breakpoints')
        top=[]; bottom=[]
        for u in stations:
            x,y=axes.xy(u,v); z=patch.height(x,y)-thickness-clearance
            bz=z0+(z1-z0)*(u-u0)/(u1-u0)
            if bz<min_bottom-EPS: raise ValueError('Bottom chord below minimum centerline elevation')
            if z-bz<min_depth-EPS: raise ValueError('Insufficient geometric truss depth')
            top.append(Point(x,y,z)); bottom.append(Point(x,y,bz))
        members=[]
        for role,points in (('top',top),('bottom',bottom)):
            members.extend(Member(role,a,b) for a,b in zip(points,points[1:]))
        members.extend(Member('vertical',a,b) for a,b in zip(bottom,top))
        for i in range(len(top)-1):
            if kind=='Warren with verticals': down=i%2==0
            else:
                down=(stations[i]+stations[i+1])/2.<(u0+u1)/2.
                if kind=='Howe': down=not down
            members.append(Member('diagonal',top[i] if down else bottom[i],bottom[i+1] if down else top[i+1]))
        total+=len(members)
        if total>MAX_MEMBERS: raise ValueError('Member count exceeds operation limit')
        result.append(Frame(v,covering[0],(u0,u1),top,bottom,members))
    return tuple(result)
