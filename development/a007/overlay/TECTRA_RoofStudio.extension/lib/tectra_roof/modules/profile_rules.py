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
