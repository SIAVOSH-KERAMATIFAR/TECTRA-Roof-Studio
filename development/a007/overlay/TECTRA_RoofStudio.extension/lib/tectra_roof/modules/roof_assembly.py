"""Explicit top-to-bottom roof layer geometry in vertical project metres.
Continuous solids are not standing-seam panel/clip/fastener fabrication details.
"""
from __future__ import division
from tectra_roof.contracts.geometry import ImmutableContract, finite
from tectra_roof.modules.roof_design import RoofPatch, EPS

FUNCTIONS=('covering','insulation','air_control','vapour_control','liner','deck','other')
try: strings=(basestring,)
except NameError: strings=(str,)

class Layer(ImmutableContract):
    __slots__=('name','function','material_uid','thickness','offset')
    def __init__(self,name,function,material_uid,thickness,offset):
        if not isinstance(name,strings) or not name.strip() or len(name)>100: raise ValueError('Invalid layer name')
        if function not in FUNCTIONS or not isinstance(material_uid,strings) or not material_uid: raise ValueError('Layer function and actual material required')
        t=finite(thickness); o=finite(offset)
        if not EPS<t<=5 or o<0 or o+t>5: raise ValueError('Invalid layer thickness or offset')
        self.name=name; self.function=function; self.material_uid=material_uid; self.thickness=t; self.offset=o
    def to_dict(self):
        return {'name':self.name,'function':self.function,'material_uid':self.material_uid,'vertical_thickness_m':self.thickness,'vertical_offset_m':self.offset}

def layers(rows,total):
    if not rows: return ()
    if len(rows)>20: raise ValueError('At most twenty explicit layers')
    result=[]; names=set(); offset=0.
    for row in rows:
        if len(row)!=4: raise ValueError('Layer requires name, function, material, thickness')
        l=Layer(row[0],row[1],row[2],row[3],offset)
        if l.name.lower() in names: raise ValueError('Duplicate layer name')
        names.add(l.name.lower()); result.append(l); offset+=l.thickness
    if abs(offset-finite(total))>EPS: raise ValueError('Sum of vertical layer thicknesses must match total roof thickness')
    return tuple(result)

def parse_layer_rows(text,materials):
    """Material index is 1-based into the displayed loaded material list."""
    result=[]
    for line in text.splitlines():
        if not line.strip(): continue
        row=[v.strip() for v in line.split(';')]
        if len(row)!=4: raise ValueError('Layer row: name; function; material number; vertical thickness (m)')
        i=int(row[2])-1
        if not 0<=i<len(materials): raise ValueError('Layer material number outside loaded list')
        result.append((row[0],row[1],materials[i],float(row[3])))
    return tuple(result)

def layer_patch(patch,layer):
    return RoofPatch([(p.x,p.y,p.z-layer.offset) for p in patch.points])
