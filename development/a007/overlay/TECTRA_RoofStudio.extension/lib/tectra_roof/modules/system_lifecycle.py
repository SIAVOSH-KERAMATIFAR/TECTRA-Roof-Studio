"""Ownership-safe system audit, delete planning and documentation geometry."""
from __future__ import division
import hashlib
import json
import math
from tectra_roof.contracts.project import Component, ProjectRegistry
from tectra_roof.contracts.geometry import finite

def canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)

def fingerprint(value):
    return hashlib.sha256(canonical(value).encode('ascii')).hexdigest()

def validate_members(record,observations):
    """Validate exact registry/tag/element/geometry correspondence. No writes."""
    if record.get('schema')!=1 or record.get('kind')!='system': raise ValueError('Invalid system storage')
    registry=ProjectRegistry.from_dict(record['registry'])
    expected=record.get('elements')
    if not isinstance(expected,list) or len(expected)!=len(set(expected)) or set(expected)!=set(observations):
        raise ValueError('System element set changed')
    if len(expected)!=len(registry.components): raise ValueError('System registry count mismatch')
    seen=set(); results=[]
    saved=record.get('element_fingerprints',{})
    if not isinstance(saved,dict): raise ValueError('Invalid saved fingerprints')
    for uid in expected:
        row=observations[uid]; tag=row['tag']
        if tag.get('schema')!=1 or tag.get('kind')!='component': raise ValueError('Missing component tag')
        c=Component.from_dict(tag['component'])
        if c.component_id in seen or c.component_id not in registry.components or canonical(c.to_dict())!=canonical(registry.components[c.component_id].to_dict()):
            raise ValueError('Foreign, duplicate or edited ownership record')
        seen.add(c.component_id)
        before=saved.get(uid)
        status='verified' if before and before==row.get('fingerprint') and not c.manual_modified else ('changed' if before and row.get('fingerprint') else 'unverified')
        results.append({'uid':uid,'component_id':c.component_id,'module_id':c.module_id,'status':status})
    return results

def deletion_ids(record,observations,external_refs):
    rows=validate_members(record,observations)
    if external_refs: raise ValueError('External owned systems or documentation depend on this system')
    if any(x['status']!='verified' for x in rows): raise ValueError('Manual changes or unverified component geometry; deletion refused')
    return tuple(x['uid'] for x in rows)

def section_box(points,angle_deg,margin=.5):
    """Project metres; right-handed horizontal-X, vertical-Y, section-depth-Z basis."""
    pts=[tuple(finite(v) for v in p) for p in points]
    if not pts or any(len(p)!=3 for p in pts): raise ValueError('Section needs actual model extents')
    m=finite(margin)
    if not .05<=m<=20: raise ValueError('Section margin outside range')
    angle=math.radians(finite(angle_deg)); c,s=math.cos(angle),math.sin(angle)
    basis=((c,s,0.),(0.,0.,1.),(s,-c,0.))
    origin=tuple((min(p[i] for p in pts)+max(p[i] for p in pts))/2. for i in range(3))
    uvw=[tuple(sum((p[i]-origin[i])*v[i] for i in range(3)) for v in basis) for p in pts]
    lo=tuple(min(p[i] for p in uvw)-m for i in range(3))
    hi=tuple(max(p[i] for p in uvw)+m for i in range(3))
    return origin,basis,lo,hi

def csv_cell(value):
    try: text=unicode(value)
    except NameError: text=str(value)
    if text.lstrip().startswith(('=','+','-','@')): text="'"+text
    return '"'+text.replace('"','""')+'"'

def schedule_csv(rows):
    headings=('system','component','module','role','actual_type','location_length_m','audit_status')
    return u'\r\n'.join([u','.join(csv_cell(k) for k in headings)]+[u','.join(csv_cell(row.get(k,'')) for k in headings) for row in rows])+u'\r\n'
