"""Preflight geometric quantities (metres), not fabrication or cost takeoff."""
from __future__ import division
from tectra_roof.contracts.geometry import difference

def quantities(plan):
    area=0.
    for patch in plan.patches:
        for i,j,k in patch.triangles:
            a,b,c=patch.points[i],patch.points[j],patch.points[k]
            u=difference(b,a); v=difference(c,a)
            x=u.y*v.z-u.z*v.y; y=u.z*v.x-u.x*v.z; z=u.x*v.y-u.y*v.x
            area+=(x*x+y*y+z*z)**.5/2.
    roles={}
    members=[m for fs in plan.frames_by_patch for f in fs for m in f.members]
    members.extend(e.member for ms in plan.secondary_by_patch for e in ms)
    members.extend(e.member for ms in plan.supplemental_by_patch for e in ms)
    for m in members:
        row=roles.setdefault(m.role,{'count':0,'centerline_m':0.})
        row['count']+=1
        row['centerline_m']+=difference(m.end,m.start).magnitude()
    if len(members)!=plan.member_count: raise ValueError('Quantity member count mismatch')
    return {'plan_area_m2':sum(p.area for p in plan.patches),'roof_surface_m2':area,
            'clerestory_face_m2':sum(panel.area for panel in plan.panels),
            'column_count':plan.column_count,'column_centerline_m':sum(difference(c.member.end,c.member.start).magnitude() for cs in plan.columns_by_patch for c in cs),
            'assembly_layers':[dict(l.to_dict(),volume_m3=sum(p.area for p in plan.patches)*l.thickness) for l in plan.assembly_layers],
            'roles':roles,'total_centerline_m':sum(r['centerline_m'] for r in roles.values())}
