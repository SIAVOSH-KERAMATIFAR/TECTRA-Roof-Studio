"""Independent primary and transfer framing in project metres, plus duplicate checks.
No load sizing, assumed bearing, or modification of existing project elements.
"""
from __future__ import division
import math
from tectra_roof.contracts.geometry import Point, ImmutableContract, finite, difference
from tectra_roof.modules.frame_layout import Member
from tectra_roof.modules.roof_design import EPS

ROLES=('primary_beam','longitudinal_beam','transverse_beam','transfer_beam','edge_beam','support_beam')
def _dot(a,b): return a.x*b.x+a.y*b.y+a.z*b.z
def _bounds(m): return tuple((min(a,b),max(a,b)) for a,b in zip(m.start.xyz(),m.end.xyz()))
def collinear_overlap(a,b,tolerance=EPS):
    """Positive-length coincidence (including partial/reversed overlap), not shared ends."""
    u=difference(a.end,a.start); length=u.magnitude()
    v=difference(b.end,b.start)
    if length<=tolerance or v.magnitude()<=tolerance: raise ValueError('Degenerate member')
    unit=u.normalized()
    def projection(point):
        d=difference(point,a.start); along=_dot(d,unit)
        off=math.sqrt((d.x-along*unit.x)**2+(d.y-along*unit.y)**2+(d.z-along*unit.z)**2)
        return along,off
    x,dx=projection(b.start); y,dy=projection(b.end)
    if max(dx,dy)>tolerance: return False
    return min(length,max(x,y))-max(0.,min(x,y))>tolerance

def verify_distinct(members,tolerance=EPS):
    rows=sorted([(_bounds(m),i,m) for i,m in enumerate(members)],key=lambda x:x[0][0][0]); active=[]
    for box,i,m in rows:
        active=[row for row in active if row[0][0][1]+tolerance>=box[0][0]]
        for other,j,n in active:
            if any(other[k][1]+tolerance<box[k][0] or box[k][1]+tolerance<other[k][0] for k in (1,2)): continue
            if collinear_overlap(m,n,tolerance): raise ValueError('Coincident framing centerlines: %s (%d) and %s (%d)'%(m.role,i+1,n.role,j+1))
        active.append((box,i,m))
    return True

class BeamInput(ImmutableContract):
    __slots__=('member','symbol_uid','rotation')
    def __init__(self,role,start,end,symbol_uid,rotation):
        if role not in ROLES: raise ValueError('Unsupported independent framing role')
        if not symbol_uid: raise ValueError('Select an actual loaded structural framing type')
        rotation=finite(rotation)
        if not -360.<=rotation<=360.: raise ValueError('Rotation outside -360 to 360 degrees')
        self.member=Member(role,Point(*start),Point(*end)); self.symbol_uid=symbol_uid; self.rotation=rotation
        if math.hypot(self.member.end.x-self.member.start.x,self.member.end.y-self.member.start.y)<=EPS:
            raise ValueError('Use a column, not a vertical beam')
    def to_dict(self):
        row=self.member.to_dict(); row.update(symbol_unique_id=self.symbol_uid,rotation_deg=self.rotation); return row

def parse_beams(text,symbols):
    result=[]
    for line in text.splitlines():
        if not line.strip(): continue
        row=[v.strip() for v in line.split(';')]
        if len(row)!=5: raise ValueError('Beam row: role; start XYZ; end XYZ; type number; rotation degrees')
        i=int(row[3])-1
        if not 0<=i<len(symbols): raise ValueError('Beam type number outside loaded list')
        ends=[tuple(float(v) for v in row[j].split(',')) for j in (1,2)]
        if any(len(x)!=3 for x in ends): raise ValueError('Beam endpoints require XYZ in metres')
        result.append(BeamInput(row[0],ends[0],ends[1],symbols[i],float(row[4])))
    if not 1<=len(result)<=400: raise ValueError('Provide 1 to 400 beams')
    verify_distinct([x.member for x in result])
    return tuple(result)
