"""Explicit vertical column layout at intended bearing nodes, no bearing adequacy."""
from tectra_roof.contracts.geometry import Point, ImmutableContract, finite
from tectra_roof.modules.frame_layout import Member
from tectra_roof.modules.roof_design import EPS

class Column(ImmutableContract):
    __slots__=('member','frame_index','end_index')
    def __init__(self,a,b,frame_index,end_index):
        self.member=Member('column',a,b); self.frame_index=frame_index; self.end_index=end_index
    def to_dict(self):
        row=self.member.to_dict(); row.update(frame_index=self.frame_index,end_index=self.end_index); return row

def columns_at_bearings(frames,base_z,confirmed):
    if confirmed is not True: raise ValueError('Explicit column generation confirmation required')
    if not frames: raise ValueError('Bearing nodes require primary frames')
    base=finite(base_z); out=[]; seen=[]
    for i,f in enumerate(frames):
        for j in (0,-1):
            top=f.bottom[j]
            if top.z-base<=EPS: raise ValueError('Column base must be below bearing centerline')
            if any(abs(top.x-x)<=EPS and abs(top.y-y)<=EPS for x,y in seen):
                raise ValueError('Coincident column locations require independent shared-column design')
            seen.append((top.x,top.y))
            out.append(Column(Point(top.x,top.y,base),top,i,j))
    return tuple(out)
