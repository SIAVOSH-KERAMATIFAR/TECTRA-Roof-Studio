"""Geometry-only physical profile checks; native solid booleans supplied by adapter."""
from __future__ import division
import math
from tectra_roof.contracts.geometry import finite
MIN_INTERSECTION_M3=1e-8
ANGLE_TOL=1e-6

def bounds(points):
    pts=[tuple(finite(v) for v in p) for p in points]
    if not pts or any(len(p)!=3 for p in pts): raise ValueError('Missing actual profile extent')
    return tuple(min(p[i] for p in pts) for i in range(3)),tuple(max(p[i] for p in pts) for i in range(3))

def overlap(a,b):
    # A touching face is not a positive volume overlap.
    return all(min(a[1][i],b[1][i])>max(a[0][i],b[0][i]) for i in range(3))

def same_rotation(actual_rad,requested_deg):
    d=finite(actual_rad)-math.radians(finite(requested_deg))
    return abs(math.atan2(math.sin(d),math.cos(d)))<=ANGLE_TOL

def check_profile(member_solids,roof_solids,minimum_z,intersect_volume):
    """Each solid is (opaque native solid, conservative model-space AABB in m).
    A failed or invalid native boolean is not a pass. No joint or load claim.
    """
    if not member_solids or not roof_solids: raise ValueError('Actual solid geometry missing')
    low=min(row[1][0][2] for row in member_solids)
    if minimum_z is not None and low<finite(minimum_z)-1e-4:
        raise ValueError('Actual framing profile falls below specified minimum elevation')
    count=0
    for member,mb in member_solids:
        for roof,rb in roof_solids:
            if not overlap(mb,rb): continue
            volume=finite(intersect_volume(member,roof))
            if volume<0: raise ValueError('Invalid native intersection volume')
            count+=1
            if volume>MIN_INTERSECTION_M3:
                raise ValueError('Actual framing profile intersects roof material; revise clearance or member type')
    return {'min_z_m':low,'boolean_checks':count}

def touching_bounds(a,b,tolerance=1e-6):
    return all(min(a[1][i],b[1][i])+tolerance>=max(a[0][i],b[0][i]) for i in range(3))

def verify_face_contact(first,second,intersection_volume,union_metrics,metrics):
    """Native solid face-contact evidence. Union area loss is a contact area
    only if intersection volume is negligible and union volume is preserved.
    No bearing resistance, bolt or weld verification. Boolean failure is failure.
    """
    if not first or not second: raise ValueError('Missing actual interface solids')
    contact=0.; checked=0
    for a,ab in first:
        for b,bb in second:
            if not touching_bounds(ab,bb): continue
            av,aa=map(finite,metrics(a)); bv,ba=map(finite,metrics(b))
            iv=finite(intersection_volume(a,b))
            if min(av,aa,bv,ba)<=0 or iv<0 or iv>MIN_INTERSECTION_M3:
                raise ValueError('Physical interface solids interpenetrate or are invalid')
            uv,ua=map(finite,union_metrics(a,b))
            if uv<=0 or ua<=0 or abs(uv-av-bv)>max(MIN_INTERSECTION_M3,(av+bv)*1e-7):
                raise ValueError('Native interface union volume mismatch')
            area=(aa+ba-ua)/2.
            if area < -1e-7 or area>min(aa,ba)+1e-7: raise ValueError('Invalid native interface contact area')
            contact+=max(0.,area); checked+=1
    if contact<=1e-6: raise ValueError('No verified positive-area native face contact; revise profile, offsets or connection geometry')
    return {'native_boolean_pairs':checked,'contact_area_m2':contact,'engineering_verified':False}

def verify_no_interpenetration(first,second,intersection_volume):
    for a,ab in first:
        for b,bb in second:
            if not overlap(ab,bb): continue
            v=finite(intersection_volume(a,b))
            if v<0 or v>MIN_INTERSECTION_M3: raise ValueError('Non-incident bracing solids interpenetrate; explicit crossing detail or offset required')
    return True
