"""Explicit node-to-node supplemental framing, no structural capacity inference."""
from __future__ import division
from tectra_roof.contracts.geometry import Point, ImmutableContract, difference
from tectra_roof.modules.frame_layout import Member
from tectra_roof.modules.secondary_system import verify_below_surface
from tectra_roof.modules.roof_design import EPS

class ExtraMember(ImmutableContract):
    __slots__=('member','nodes')
    def __init__(self,role,a,b,nodes):
        self.member=Member(role,a,b); self.nodes=tuple(tuple(n) for n in nodes)
    def to_dict(self):
        row=self.member.to_dict(); row['nodes']=[list(n) for n in self.nodes]; return row

def supplemental(patch,frames,thickness,edge_ties=False,roof_bays=(),vertical_bays=(),bottom_bays=()):
    if type(edge_ties) is not bool: raise ValueError('Edge ties must be Boolean')
    if not frames: raise ValueError('Supplemental framing requires actual primary frames')
    out=[]; seen=set()
    def add(role,i,side,k,j,side2,l):
        a=getattr(frames[i],side)[k]; b=getattr(frames[j],side2)[l]
        key=tuple(sorted((tuple(a.xyz()),tuple(b.xyz()))))
        if key in seen: raise ValueError('Duplicate supplemental member')
        seen.add(key); verify_below_surface(patch,a,b,thickness)
        out.append(ExtraMember(role,a,b,((i,side,k),(j,side2,l))))
    def bays(values):
        values=tuple(values)
        if len(set(values))!=len(values) or any(type(i) is not int or not 0<=i<len(frames)-1 for i in values):
            raise ValueError('Bracing bays must be distinct adjacent frame indices')
        return values
    if edge_ties:
        for i in range(len(frames)-1):
            for k in (0,-1):
                add('edge_tie',i,'top',k,i+1,'top',k)
    for i in bays(roof_bays):
        add('roof_brace',i,'top',0,i+1,'top',-1)
        add('roof_brace',i,'top',-1,i+1,'top',0)
    for i in bays(vertical_bays):
        for k in (0,-1):
            add('vertical_brace',i,'top',k,i+1,'bottom',k)
            add('vertical_brace',i,'bottom',k,i+1,'top',k)
    for i in bays(bottom_bays):
        add('bottom_brace',i,'bottom',0,i+1,'bottom',-1)
        add('bottom_brace',i,'bottom',-1,i+1,'bottom',0)
    return tuple(out)

def parse_bays(text,count):
    """Rows: patch; roof|vertical|bottom; one-based adjacent bay indices."""
    result=[{'roof':(), 'vertical':(), 'bottom':()} for i in range(count)]; used=set()
    for line in text.splitlines():
        if not line.strip(): continue
        row=[v.strip() for v in line.split(';')]
        if len(row)!=3: raise ValueError('Bracing row: patch; roof/vertical/bottom; bay indices')
        i=int(row[0])-1; kind=row[1].lower()
        if not 0<=i<count or kind not in result[i] or (i,kind) in used: raise ValueError('Invalid or duplicate bracing row')
        used.add((i,kind)); result[i][kind]=tuple(int(v)-1 for v in row[2].split(','))
    return tuple(result)
