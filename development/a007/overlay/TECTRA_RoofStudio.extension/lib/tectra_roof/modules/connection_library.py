"""Original C01-C17 identities; guarded native steel detail subset.

A native type must be explicitly selected. Centerline compatibility is only
preflight; native connected IDs and detailed subelements must be verified.
Unsupported templates are deliberately refused rather than approximated.
"""
from tectra_roof.modules.connection_joint import select_joint
from tectra_roof.modules.roof_design import EPS, _on
from tectra_roof.contracts.geometry import Point, difference

TEMPLATES={
'C01':('Truss member joint','native'),
'C02':('Truss-to-column','native'),
'C03':('Truss splice','native'),
'C04':('Beam-to-beam','native'),
'C05':('Column base','existing base inspection or rectangular native plate generation; independent command'),
'C06':('Purlin-to-truss','native'),
'C07':('Purlin sleeve or lap','native'),
'C08':('Bracing connection','native'),
'C09':('Perimeter beam connection','native'),
'C10':('Roof covering-to-structure','requires covering/clip detail'),
'C11':('Eaves and gutter','requires gutter/closure geometry'),
'C12':('Clerestory head and sill','requires independent supporting frame and flashing'),
'C13':('Thermal movement and expansion','requires movement joint geometry'),
'C14':('Mezzanine interface','requires actual mezzanine supports'),
'C15':('Primary beam-to-column','selected owned members; independent command'),
'C16':('Transfer beam connection','selected owned members; independent command'),
'C17':('Shared-column roof interface','shared owned column and distinct beam system; independent command')}
VERSION='0.2.0'
BRACES=('roof_brace','vertical_brace','bottom_brace')
CHORDS=('top','bottom')
def incident(plan,selection,offset_purlins=False):
    p,f,j=selection; frame=plan.frames_by_patch[p][f]
    node=Point(*select_joint(plan.frames_by_patch,selection)['point'])
    rows=[]
    def add(group,i,m):
        coincident=any(difference(v,node).magnitude()<=EPS for v in (m.start,m.end))
        if offset_purlins and group=='secondary' and m.role=='purlin':
            rise=plan.secondary_settings[1]
            coincident=any(difference(v,Point(node.x,node.y,node.z+rise)).magnitude()<=EPS for v in (m.start,m.end))
        if coincident: rows.append((group,i,m))
    for i,m in enumerate(frame.members): add('primary',i,m)
    for group,sets in (('secondary',plan.secondary_by_patch),('supplemental',plan.supplemental_by_patch),('column',plan.columns_by_patch)):
        if sets:
            for i,e in enumerate(sets[p]): add(group,i,e.member)
    return node,rows

def opposite_at(a,b,node):
    def other(m): return m.end if difference(m.start,node).magnitude()<=EPS else m.start
    u=difference(other(a),node); v=difference(other(b),node)
    dot=u.x*v.x+u.y*v.y+u.z*v.z
    return dot/(u.magnitude()*v.magnitude()) < -0.99999

def template_members(plan,selection,template):
    if template not in TEMPLATES: raise ValueError('Unknown connection template')
    if TEMPLATES[template][1]!='native': raise ValueError(template+' unsupported: '+TEMPLATES[template][1])
    node,rows=incident(plan,selection,template in ('C06','C07'))
    def role(*names): return [r for r in rows if r[2].role in names]
    primary=[r for r in rows if r[0]=='primary']
    def one(values,label):
        if len(values)!=1: raise ValueError('Select an unambiguous '+label+' joint; found '+str(len(values)))
        return values[0]
    def pair(values,label,at=None):
        at=node if at is None else at
        pairs=[(a,b) for i,a in enumerate(values) for b in values[i+1:] if a[2].role==b[2].role and opposite_at(a[2],b[2],at)]
        return list(one(pairs,label))
    if template=='C01': chosen=primary
    elif template=='C02': chosen=[one(role('column'),'column')]+[r for r in primary if r[2].role in ('bottom','vertical','diagonal')]
    elif template=='C03': chosen=pair(role(*CHORDS),'collinear chord splice')
    elif template=='C04': chosen=[one(role('edge_tie'),'longitudinal beam'),one(role(*CHORDS),'primary chord')]
    elif template=='C06': chosen=[one(role('purlin'),'purlin'),one(role('top'),'top chord')]
    elif template=='C07': chosen=pair(role('purlin'),'collinear purlin splice',Point(node.x,node.y,node.z+plan.secondary_settings[1]))
    elif template=='C08': chosen=[one(role(*BRACES),'brace'),one(role(*CHORDS),'chord')]
    elif template=='C09':
        patch=plan.patches[selection[0]]
        def on_edge(r):
            m=r[2]; a=(m.start.x,m.start.y); b=(m.end.x,m.end.y)
            return any(_on(x,y,a) and _on(x,y,b) for x,y in zip(patch.plan,patch.plan[1:]+patch.plan[:1]))
        chosen=[one([r for r in role('edge_tie') if on_edge(r)],'actual perimeter edge tie'),one(role(*CHORDS),'primary chord')]
    else: raise ValueError('Unsupported native template')
    if len(chosen)<2: raise ValueError('Connection requires at least two actual incident members')
    return {'template':template,'version':VERSION,'point':list(node.xyz()),
            'members':[(r[0],r[1]) for r in chosen],'roles':[r[2].role for r in chosen],
            'requires_native_contact':template=='C06','purlin_rise_m':plan.secondary_settings[1] if template in ('C06','C07') else None}
