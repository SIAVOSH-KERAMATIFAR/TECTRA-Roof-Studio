"""Project-metre slope/edge controls and transparent support/spacing diagnostics."""
from __future__ import division
import math
from tectra_roof.contracts.geometry import finite
from tectra_roof.modules.roof_design import RoofPatch, validate_patches, EPS
from tectra_roof.modules.frame_layout import Axes

def apply_elevations(patches,slope_rows='',edge_rows=''):
    patches=tuple(patches)
    points=[[list(p.xyz()) for p in patch.points] for patch in patches]
    used=set()
    for line in slope_rows.splitlines():
        if not line.strip(): continue
        row=line.split(',')
        if len(row)!=4: raise ValueError('Slope row: patch, base Z (m), signed pitch (%), direction (degrees from +X)')
        i=int(row[0])-1
        if not 0<=i<len(points) or i in used: raise ValueError('Invalid or duplicate slope patch index')
        used.add(i)
        base,pitch,angle=map(lambda x:finite(float(x)),row[1:])
        if abs(pitch)>300: raise ValueError('Slope pitch must be within -300 to +300 percent in this increment')
        angle=math.radians(angle%360.)
        dx,dy=math.cos(angle),math.sin(angle)
        pos=[p[0]*dx+p[1]*dy for p in points[i]]
        lo=min(pos)
        for p,v in zip(points[i],pos): p[2]=base+(v-lo)*pitch/100.
    assigned={}
    for line in edge_rows.splitlines():
        if not line.strip(): continue
        row=line.split(',')
        if len(row)!=4: raise ValueError('Edge row: patch, edge, start Z (m), end Z (m)')
        i,j=int(row[0])-1,int(row[1])-1
        if not 0<=i<len(points) or not 0<=j<len(points[i]): raise ValueError('Invalid edge index')
        for k,z in ((j,finite(float(row[2]))),((j+1)%len(points[i]),finite(float(row[3])))):
            if (i,k) in assigned and abs(assigned[i,k]-z)>EPS: raise ValueError('Conflicting elevation at shared corner')
            assigned[i,k]=z
    for (i,k),z in assigned.items(): points[i][k][2]=z
    return validate_patches(RoofPatch(row) for row in points)

def layout_metrics(plan):
    """Report actual achieved stations and unmodeled extensions. No capacity assertion."""
    data=[]
    for i,fs in enumerate(plan.frames_by_patch):
        if not fs: continue
        patch=plan.patches[i]; axes=Axes(patch.plan[0],plan.settings[0])
        stations=[f.position for f in fs]; gaps=[b-a for a,b in zip(stations,stations[1:])]
        supports=[tuple(axes.uv((p.x,p.y))[1] for p in line) for line in plan.supports[i]]
        lo=max(min(s) for s in supports); hi=min(max(s) for s in supports)
        if any(s<lo-EPS or s>hi+EPS for s in stations): raise ValueError('Frame stations outside common support extent')
        before=max(0.,stations[0]-lo); after=max(0.,hi-stations[-1])
        roof_stations=[axes.uv(p)[1] for p in patch.plan]
        extensions=[(max(0.,f.support_span[0]-f.roof_span[0]),max(0.,f.roof_span[1]-f.support_span[1])) for f in fs]
        side=max(max(e) for e in extensions)
        end=max(0.,lo-min(roof_stations),max(roof_stations)-hi)
        data.append({'patch':i+1,'target_m':plan.settings[1],'frames':len(fs),
                     'between_frames_m':gaps,'max_achieved_m':max(gaps) if gaps else None,
                     'first_support_setback_m':before,'last_support_setback_m':after,
                     'unframed_overhang_along_frame_m':side,'outside_common_support_range_m':end,
                     'requires_overhang_ack':max(side,end)>EPS})
    return data

def require_overhang_ack(plan):
    if any(row['requires_overhang_ack'] for row in layout_metrics(plan)) and plan.overhang_confirmed is not True:
        raise ValueError('Confirm unmodeled roof overhangs explicitly. No cantilever framing or bearing is designed.')
