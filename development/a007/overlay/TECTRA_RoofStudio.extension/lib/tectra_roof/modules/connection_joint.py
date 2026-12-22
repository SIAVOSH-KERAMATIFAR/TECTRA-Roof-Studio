"""C01 native detailed connection input; no resistance or fabrication certification.

Reference: Autodesk Revit 2026 API StructuralConnectionHandler.Create,
GetConnectedElementIds, IsDetailed; native 2027 runtime verification required.
https://help.autodesk.com/cloudhelp/2026/ENU/Revit-API-MainReference/files/html/a3fe213c-d8bf-cb9c-c48d-d6eb601aa936.htm
"""
from tectra_roof.contracts.geometry import difference
from tectra_roof.modules.roof_design import EPS

TEMPLATE_ID='C01'
TEMPLATE_VERSION='0.1.0'

def joint_catalog(frame):
    nodes=frame.top+frame.bottom
    result=[]
    for i,point in enumerate(nodes):
        members=[j for j,m in enumerate(frame.members) if any(difference(v,point).magnitude()<=EPS for v in (m.start,m.end))]
        # Primary chord first. Every node has its actual incident members.
        members.sort(key=lambda j:({'top':0,'bottom':1,'vertical':2,'diagonal':3}.get(frame.members[j].role,4),j))
        if len(members)<2: raise ValueError('Isolated truss joint')
        result.append({'node':i,'point':list(point.xyz()),'members':members,
                       'roles':[frame.members[j].role for j in members]})
    return result

def select_joint(frame_sets,selection):
    if not isinstance(selection,(tuple,list)) or len(selection)!=3 or any(type(i) is not int or i<0 for i in selection):
        raise ValueError('Joint selection requires patch,frame,node indices')
    p,f,j=selection
    if p>=len(frame_sets) or f>=len(frame_sets[p]): raise ValueError('Connection patch or frame outside layout')
    catalog=joint_catalog(frame_sets[p][f])
    if j>=len(catalog): raise ValueError('Connection node outside frame')
    return catalog[j]

def verify_connected_ids(expected,actual,detailed,subelement_count):
    expected=list(expected); actual=list(actual)
    if len(expected)<2 or len(set(expected))!=len(expected) or len(actual)!=len(expected) or set(actual)!=set(expected):
        raise ValueError('Native connection membership differs from requested joint')
    if detailed is not True or subelement_count<1:
        raise ValueError('Native connection has no verified detailed subelements')
    return True
