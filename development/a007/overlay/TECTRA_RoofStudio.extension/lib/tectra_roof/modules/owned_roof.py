"""Validate owned geometric roof records before a separate framing operation."""
from __future__ import division
import hashlib
import json
from tectra_roof.contracts.project import Component, ProjectRegistry
from tectra_roof.contracts.geometry import finite
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.design_plan import DesignPlan

def geometry_digest(solids):
    """Order-independent digest of actual planar solid vertices, topology and volume.
    Input consists of (volume in m3, list of faces, each a list of edges of two XYZ points).
    Coordinates quantized to 1 micron; a changed shape must be refused, not silently rebuilt.
    """
    def point(p):
        if len(p)!=3: raise ValueError('Invalid solid vertex')
        return tuple(int(round(finite(v)*1000000.)) for v in p)
    rows=[]
    for volume,faces in solids:
        volume=finite(volume)
        if volume<=0 or not faces: raise ValueError('Empty or invalid owned solid')
        fs=[]
        for face in faces:
            edges=[]
            for edge in face:
                if len(edge)!=2: raise ValueError('Nonlinear owned roof edge')
                a,b=sorted(point(p) for p in edge)
                if a==b: raise ValueError('Degenerate edge')
                edges.append((a,b))
            if len(edges)<3: raise ValueError('Invalid solid face')
            fs.append(tuple(sorted(edges)))
        rows.append((int(round(volume*1000000000.)),tuple(sorted(fs))))
    if not rows: raise ValueError('Owned roof has no actual solids')
    return hashlib.sha256(json.dumps(sorted(rows),separators=(',',':')).encode('ascii')).hexdigest()

def validate_owned_roof(unique_id,app_id,app_data_id,tag,systems,actual_digest):
    if app_id!='tectra-roof-studio' or not isinstance(tag,dict) or tag.get('schema')!=1 or tag.get('kind')!='component':
        raise ValueError('Select a TECTRA-owned geometric roof, not a foreign Generic Model')
    c=Component.from_dict(tag['component'])
    if c.module_id!='M02' or c.manual_modified or c.component_id!=app_data_id:
        raise ValueError('Invalid or manually modified roof ownership')
    cfg=c.configuration
    if cfg.get('representation')!='geometric_solid' or cfg.get('element_unique_id')!=unique_id:
        raise ValueError('Roof identity or representation mismatch')
    if cfg.get('geometry_sha256')!=actual_digest:
        raise ValueError('Owned roof geometry changed or lacks verified geometry evidence')
    matches=[s for s in systems if s.get('schema')==1 and s.get('kind')=='system' and s.get('registry',{}).get('system_id')==c.system_id]
    if len(matches)!=1: raise ValueError('Missing or ambiguous roof system ownership')
    system=matches[0]
    reg=ProjectRegistry.from_dict(system['registry'])
    if unique_id not in system['elements'] or c.component_id not in reg.components or json.dumps(reg.components[c.component_id].to_dict(),sort_keys=True)!=json.dumps(c.to_dict(),sort_keys=True):
        raise ValueError('Roof component and system record disagree')
    saved=cfg['patch']; p=RoofPatch(saved['vertices'],virtual_corners=saved.get('virtual_corners',()))
    if p.to_dict()['triangles']!=saved['triangles'] or p.to_dict()['surface_mode']!=saved['surface_mode']:
        raise ValueError('Stored roof topology mismatch')
    thickness=finite(cfg['vertical_thickness_m'])
    key=DesignPlan([p],'roof','geometric_solid',thickness).duplicate_keys[0]
    if key not in system['duplicate_keys']:
        raise ValueError('Stored roof boundary fingerprint mismatch')
    return p,thickness,c.system_id,c.component_id
