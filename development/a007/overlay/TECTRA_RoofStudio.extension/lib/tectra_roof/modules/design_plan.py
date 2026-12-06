"""Validated immutable command plan and deterministic duplicate keys."""
from __future__ import division
import hashlib
import json
import math
from tectra_roof.contracts.geometry import finite, Point, ImmutableContract, difference
from tectra_roof.modules.roof_design import RoofPatch, validate_patches, EPS, _point
from tectra_roof.modules.frame_layout import frames
from tectra_roof.modules.secondary_system import purlins, clerestory_panel
from tectra_roof.modules.connection_joint import select_joint
from tectra_roof.modules.supplemental import supplemental
from tectra_roof.modules.roof_assembly import layers
from tectra_roof.modules.column_layout import columns_at_bearings
from tectra_roof.modules.connection_library import template_members
from tectra_roof.modules.independent_beams import verify_distinct

MAX_OPERATION_MEMBERS=4000

def chain_lines(lines):
    """Order unordered straight segments. Refuse ambiguous, open or disjoint loops."""
    remaining=[tuple(_point(p) for p in line) for line in lines]
    if not 3<=len(remaining)<=256 or any(len(l)!=2 for l in remaining):
        raise ValueError('Select 3 to 256 straight edges of one closed loop')
    def equal(a,b): return difference(a,b).magnitude()<=EPS
    a,b=remaining.pop(0); points=[a,b]
    while remaining:
        matches=[]
        for i,(p,q) in enumerate(remaining):
            if equal(points[-1],p): matches.append((i,q))
            if equal(points[-1],q): matches.append((i,p))
        if len(matches)!=1: raise ValueError('Open, branching or disconnected edge selection')
        i,p=matches[0]; remaining.pop(i); points.append(p)
        if equal(points[-1],points[0]) and remaining: raise ValueError('Multiple boundary loops')
    if not equal(points[-1],points[0]): raise ValueError('Open boundary')
    return RoofPatch(points[:-1])

def parse_patches(text):
    blocks=[]; block=[]
    for line in text.splitlines():
        if line.strip():
            values=line.split(',')
            if len(values)!=3: raise ValueError('Roof rows must be x,y,z in metres')
            block.append(tuple(float(v.strip()) for v in values))
        elif block: blocks.append(block); block=[]
    if block: blocks.append(block)
    return validate_patches(RoofPatch(b) for b in blocks)

def parse_supports(text,count):
    supports=[[] for i in range(count)]
    for line in text.splitlines():
        if not line.strip(): continue
        row=line.split(';')
        if len(row)!=3: raise ValueError('Support rows must be patch number; x,y,z; x,y,z')
        i=int(row[0])-1
        if not 0<=i<count: raise ValueError('Support patch number outside range')
        supports[i].append(tuple(tuple(float(x) for x in end.split(',')) for end in row[1:]))
    if any(len(s)!=2 for s in supports): raise ValueError('Exactly two confirmed support lines per patch are required')
    return tuple(tuple(tuple(_point(p) for p in line) for line in s) for s in supports)

def native_slope_edge(patch):
    """Single-slope footprint suitability; no silent approximation."""
    if not patch.is_planar: raise ValueError('Native footprint mode requires a planar patch')
    slope=math.hypot(patch.plane[3],patch.plane[4])
    if slope<=1e-9: return None,0.
    z=min(p.z for p in patch.points)
    for i,a in enumerate(patch.points):
        b=patch.points[(i+1)%len(patch.points)]
        if abs(a.z-z)<=EPS and abs(b.z-z)<=EPS and abs(a.z-b.z)<=EPS:
            return i,math.atan(slope)
    raise ValueError('Native single-slope footprint needs a constant-elevation low boundary edge; choose explicit geometric solid mode')

def _canonical(patch):
    values=tuple(tuple(round(v,6) for v in p.xyz()) for p in patch.points)
    rev=tuple(reversed(values))
    return min([values[i:]+values[:i] for i in range(len(values))]+
               [rev[i:]+rev[:i] for i in range(len(rev))])

class DesignPlan(ImmutableContract):
    __slots__=('patches','mode','representation','thickness','clearance','frames_by_patch','supports','settings','duplicate_keys','member_count','secondary_by_patch','panels','secondary_settings','overhang_confirmed','section_rotation_deg','physical_min_z','connection_joint','supplemental_by_patch','edge_ties','bracing_bays','assembly_layers','columns_by_patch','column_count','column_base_z','connection_template')
    def __init__(self,patches,mode,representation,thickness,clearance=0.15,supports=(),
                 confirmed=False,angle=0.,spacing=5.,panels=6,minimum_bottom=0.,minimum_depth=.3,kind='Pratt',
                 purlin_spacing=None,purlin_rise=0.,clerestory_pairs=(),panel_thickness=.024,panel_clearance=.05,
                 overhang_confirmed=False,section_rotation_deg=0.,physical_min_z=None,connection_joint=None,edge_ties=False,bracing_bays=(),assembly_layers=(),column_base_z=None,columns_confirmed=False,connection_template='C01'):
        patches=validate_patches(patches)
        if mode not in ('roof','roof_and_frames','frames_existing'): raise ValueError('Unsupported generation mode')
        if representation not in ('geometric_solid','native_footprint'): raise ValueError('Unsupported roof representation')
        thickness=finite(thickness); clearance=finite(clearance)
        if thickness<=EPS or thickness>5 or clearance<0 or clearance>10: raise ValueError('Invalid vertical roof thickness or top-chord clearance')
        if assembly_layers and (mode=='frames_existing' or representation!='geometric_solid'): raise ValueError('Explicit layers require a new geometric roof; native roof types retain their own compound structure')
        self.assembly_layers=layers(assembly_layers,thickness)
        if mode!='frames_existing' and representation=='native_footprint':
            for p in patches: native_slope_edge(p)
        if mode=='frames_existing' and len(patches)!=1: raise ValueError('Select one supported existing roof face')
        frame_sets=()
        if mode!='roof':
            if confirmed is not True: raise ValueError('Confirm the intended support lines explicitly')
            if len(supports)!=len(patches): raise ValueError('Support layout required for every patch')
            supports=tuple(tuple(tuple(_point(v) for v in line) for line in support) for support in supports)
            frame_sets=tuple(frames(p,s,angle,spacing,panels,thickness,clearance,minimum_bottom,minimum_depth,kind)
                             for p,s in zip(patches,supports))
        else: supports=()
        secondary=()
        if purlin_spacing is not None:
            if mode=='roof': raise ValueError('Purlins require primary framing')
            secondary=tuple(purlins(p,fs,purlin_spacing,purlin_rise,thickness,clearance) for p,fs in zip(patches,frame_sets))
        if mode=='frames_existing' and clerestory_pairs: raise ValueError('Clerestory generation requires new roof patches')
        closures=[]; seen_edges=set()
        for pair in clerestory_pairs:
            if len(pair)!=4: raise ValueError('Invalid clerestory edge pair')
            edges={(pair[0],pair[1]),(pair[2],pair[3])}
            if len(edges)!=2 or seen_edges.intersection(edges): raise ValueError('Duplicate clerestory edge')
            closures.append(clerestory_panel(patches,pair,thickness,panel_thickness,panel_clearance))
            seen_edges.update(edges)
        extra=()
        if edge_ties or bracing_bays:
            if mode=='roof': raise ValueError('Supplemental members require primary frames')
            if not bracing_bays: bracing_bays=tuple({'roof':(), 'vertical':(), 'bottom':()} for p in patches)
            if len(bracing_bays)!=len(patches): raise ValueError('Bracing rows required for each patch')
            extra=tuple(supplemental(p,fs,thickness,edge_ties,b['roof'],b['vertical'],b['bottom']) for p,fs,b in zip(patches,frame_sets,bracing_bays))
        # End purlins and edge ties share centerlines when rise is zero. Refuse duplicates.
        for i,ms in enumerate(extra):
            if secondary:
                existing=set(tuple(sorted((m.member.start.xyz(),m.member.end.xyz()))) for m in secondary[i])
                if any(tuple(sorted((m.member.start.xyz(),m.member.end.xyz()))) in existing for m in ms): raise ValueError('Supplemental member duplicates a purlin')
        self.supplemental_by_patch=extra; self.edge_ties=edge_ties
        if column_base_z is not None and mode=='roof': raise ValueError('Bearing column generation requires primary frames')
        self.column_base_z=None if column_base_z is None else finite(column_base_z)
        self.columns_by_patch=() if column_base_z is None else tuple(columns_at_bearings(fs,self.column_base_z,columns_confirmed) for fs in frame_sets)
        self.column_count=sum(len(cs) for cs in self.columns_by_patch)
        positions=[(c.member.start.x,c.member.start.y) for cs in self.columns_by_patch for c in cs]
        if len(set(positions))!=len(positions): raise ValueError('Shared column geometry requires an independent design')
        if self.column_count>400: raise ValueError('Too many explicit bearing columns')
        self.bracing_bays=tuple(tuple((k,tuple(b[k])) for k in sorted(b)) for b in bracing_bays)
        count=sum(len(ms) for ms in extra)+sum(len(f.members) for fs in frame_sets for f in fs)+sum(len(ms) for ms in secondary)
        if count>MAX_OPERATION_MEMBERS: raise ValueError('Operation exceeds 4000 framing members; subdivide the work')
        verify_distinct([m for fs in frame_sets for f in fs for m in f.members]+[e.member for groups in (secondary,extra,self.columns_by_patch) for ms in groups for e in ms])
        keys=[]
        for p in patches:
            digest=hashlib.sha256(json.dumps(_canonical(p),separators=(',',':')).encode('ascii')).hexdigest()
            if mode!='frames_existing': keys.append('roof:'+digest)
            if mode!='roof': keys.append('framing:'+digest)
        if len(set(keys))!=len(keys): raise ValueError('Duplicate patch')
        if type(overhang_confirmed) is not bool: raise ValueError('Overhang acknowledgement must be Boolean')
        rotation=finite(section_rotation_deg)
        if not -360.<=rotation<=360.: raise ValueError('Section rotation must be between -360 and 360 degrees')
        self.overhang_confirmed=overhang_confirmed; self.section_rotation_deg=rotation
        self.physical_min_z=None if physical_min_z is None else finite(physical_min_z)
        if connection_joint is not None: select_joint(frame_sets,connection_joint)
        self.connection_joint=None if connection_joint is None else tuple(connection_joint)
        self.patches=patches; self.mode=mode; self.representation=representation
        self.thickness=thickness; self.clearance=clearance; self.frames_by_patch=frame_sets
        self.supports=supports; self.settings=(finite(angle),finite(spacing),panels,finite(minimum_bottom),finite(minimum_depth),kind)
        self.duplicate_keys=tuple(sorted(keys)); self.member_count=count
        self.secondary_by_patch=secondary; self.panels=tuple(closures)
        self.secondary_settings=(None if purlin_spacing is None else finite(purlin_spacing),finite(purlin_rise),finite(panel_thickness),finite(panel_clearance))
        self.connection_template=connection_template if self.connection_joint is not None else None
        if self.connection_joint is not None: template_members(self,self.connection_joint,self.connection_template)
    def to_dict(self):
        return {'patches':[p.to_dict() for p in self.patches],'mode':self.mode,'representation':self.representation,
                'vertical_thickness_m':self.thickness,'top_centerline_clearance_m':self.clearance,
                'support_lines':[[[list(p.xyz()) for p in l] for l in s] for s in self.supports],
                'layout':list(self.settings),'duplicate_keys':list(self.duplicate_keys),
                'secondary_settings':list(self.secondary_settings),
                'overhang_confirmed':self.overhang_confirmed,'section_rotation_deg':self.section_rotation_deg,'physical_min_z':self.physical_min_z,'connection_joint':self.connection_joint,'connection_template':self.connection_template,
                'assembly_layers':[l.to_dict() for l in self.assembly_layers],
                'column_base_z':self.column_base_z,'columns':[[c.to_dict() for c in cs] for cs in self.columns_by_patch],
                'edge_ties':self.edge_ties,'bracing_bays':self.bracing_bays,'supplemental':[[m.to_dict() for m in ms] for ms in self.supplemental_by_patch],
                'purlins':[[m.to_dict() for m in ms] for ms in self.secondary_by_patch],
                'clerestory_panels':[p.to_dict() for p in self.panels]}
