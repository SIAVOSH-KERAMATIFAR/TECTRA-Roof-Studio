"""Revit API adapter for A007. No Autodesk imports until native command invocation.
Model output: verified native footprint roof or explicit geometric DirectShape;
real Structural Framing family instances; persistent per-component ownership.
"""
from __future__ import division
import json
import math
import uuid
from tectra_roof.contracts.geometry import Point, metres_to_feet, feet_to_metres, difference
from tectra_roof.contracts.project import Component, ProjectRegistry
from tectra_roof.modules.design_plan import native_slope_edge, chain_lines
from tectra_roof.modules.roof_design import RoofPatch
from tectra_roof.modules.owned_roof import geometry_digest, validate_owned_roof
from tectra_roof.modules.input_controls import require_overhang_ack
from tectra_roof.modules.roof_assembly import layer_patch
from tectra_roof.modules.system_lifecycle import fingerprint, validate_members, deletion_ids, section_box
from tectra_roof.modules.connection_library import template_members
from tectra_roof.modules.independent_beams import verify_distinct, collinear_overlap
from tectra_roof.modules.independent_connections import validate_sources, referenced_system, verify_sources_unchanged, validate_connection_record
from tectra_roof.modules.profile_rules import bounds, same_rotation, check_profile, verify_face_contact, verify_no_interpenetration
from tectra_roof.modules.connection_joint import select_joint, verify_connected_ids, TEMPLATE_ID, TEMPLATE_VERSION
from tectra_roof.core.transactions import execute
from tectra_roof.adapters.revit import RevitAdapter

VERSION='0.3.0'
SCHEMA_GUID='f3d9b40a-9c31-43fa-b81e-d3c34f164eb0'
SCHEMA_NAME='TECTRARoofStudioOwnershipV1'
APP_ID='tectra-roof-studio'
VERIFY_M=0.0001

def from_xyz(x):
    return Point(feet_to_metres(x.X),feet_to_metres(x.Y),feet_to_metres(x.Z))

def patch_from_face(db,face):
    if not isinstance(face,db.PlanarFace) or face.FaceNormal.Z<=1e-6:
        raise ValueError('Select one upward planar face')
    loops=list(face.GetEdgesAsCurveLoops())
    if len(loops)!=1: raise ValueError('Holes or multiple face loops are not supported in this increment')
    lines=[]
    for c in loops[0]:
        if not isinstance(c,db.Line): raise ValueError('Curved face boundaries require the later native curve adapter')
        lines.append((from_xyz(c.GetEndPoint(0)),from_xyz(c.GetEndPoint(1))))
    return chain_lines(lines)

def _same_points(a,b,xy=False):
    if len(a)!=len(b): return False
    remaining=list(b)
    for p in a:
        matches=[i for i,q in enumerate(remaining) if
                 (math.hypot(p.x-q.x,p.y-q.y) if xy else difference(p,q).magnitude())<=VERIFY_M]
        if len(matches)!=1: return False
        remaining.pop(matches[0])
    return not remaining

def _face_plane_z(face,x,y):
    n,o=face.FaceNormal,face.Origin
    if abs(n.Z)<=1e-6: raise ValueError('Horizontal projection of a vertical face is unsupported')
    return feet_to_metres(o.Z-(n.X*(metres_to_feet(x)-o.X)+n.Y*(metres_to_feet(y)-o.Y))/n.Z)

def roof_vertical_thickness(db,roof,patch):
    refs=list(db.HostObjectUtils.GetBottomFaces(roof))
    if len(refs)!=1: raise ValueError('Existing roof underside must have one planar face in this increment')
    face=roof.GetGeometryObjectFromReference(refs[0])
    if not isinstance(face,db.PlanarFace) or face.FaceNormal.Z>=-1e-6: raise ValueError('Unsupported roof underside')
    values=[p.z-_face_plane_z(face,p.x,p.y) for p in patch.points]
    if min(values)<=VERIFY_M or max(values)-min(values)>VERIFY_M: raise ValueError('Roof vertical thickness is not constant')
    return values[0]

def create_with_transaction(adapter,operation):
    result=execute(adapter.transaction(),'TECTRA Roof + Structure',operation)
    history=adapter.operation_history()
    if adapter.recovery_status() or not history or history[-1]['outcome']!='success' or history[-1]['host_status']!='Committed':
        raise RuntimeError('Model transaction not conclusively committed')
    return result

class RevitWriter(object):
    def __init__(self,doc,db,context_check):
        import clr
        from System import Guid, String
        from System.Collections.Generic import List
        from Autodesk.Revit.DB.ExtensibleStorage import Schema, SchemaBuilder, Entity, AccessLevel, DataStorage, ExtensibleStorageFilter
        self.doc=doc; self.db=db; self.context_check=context_check; self.adapter=RevitAdapter(doc,db,context_check)
        self.clr=clr; self.String=String; self.List=List
        self.guid=Guid(SCHEMA_GUID); self.Schema=Schema; self.SchemaBuilder=SchemaBuilder
        self.Entity=Entity; self.AccessLevel=AccessLevel; self.DataStorage=DataStorage; self.ExtensibleStorageFilter=ExtensibleStorageFilter
        self.schema=None
    def _authorize(self):
        self.adapter._authorize()
        if self.doc.IsFamilyDocument or self.doc.IsReadOnly or self.doc.IsModifiable:
            raise RuntimeError('A writable project document without an open transaction is required')
        if str(self.doc.Application.VersionNumber)!='2027': raise RuntimeError('This development adapter targets Revit 2027 only')
    def xyz(self,p):
        return self.db.XYZ(*(metres_to_feet(v) for v in p.xyz()))
    def _curve(self,a,b):
        aa,bb=self.xyz(a),self.xyz(b)
        if aa.DistanceTo(bb)<=self.doc.Application.ShortCurveTolerance:
            raise ValueError('Member or boundary below native Revit short-curve tolerance')
        return self.db.Line.CreateBound(aa,bb)
    def _schema(self,create=False):
        schema=self.Schema.Lookup(self.guid)
        if schema is None and create:
            builder=self.SchemaBuilder(self.guid); builder.SetSchemaName(SCHEMA_NAME)
            builder.SetReadAccessLevel(self.AccessLevel.Public); builder.SetWriteAccessLevel(self.AccessLevel.Public)
            builder.AddSimpleField('Payload',self.clr.GetClrType(self.String))
            schema=builder.Finish()
        if schema is not None:
            field=schema.GetField('Payload')
            if schema.SchemaName!=SCHEMA_NAME or field is None or str(field.ValueType.FullName)!='System.String':
                raise RuntimeError('Existing ownership schema conflicts with TECTRA')
        return schema
    def _tag(self,element,payload):
        entity=self.Entity(self.schema)
        raw=json.dumps(payload,ensure_ascii=True,sort_keys=True,allow_nan=False)
        if len(raw)>2000000: raise ValueError('Ownership metadata exceeds operation limit')
        entity.Set[self.String](self.schema.GetField('Payload'),raw)
        element.SetEntity(entity)
        verify=self._read(element,self.schema)
        if verify!=json.loads(raw): raise RuntimeError('Ownership storage readback mismatch')
    def _read(self,element,schema):
        ent=element.GetEntity(schema)
        if not ent.IsValid(): return None
        return json.loads(ent.Get[self.String](schema.GetField('Payload')))
    def _geometry_digest(self,element):
        db=self.db; solids=[]
        for g in element.get_Geometry(db.Options()):
            if not isinstance(g,db.Solid) or g.Volume<=0:
                raise ValueError('Unsupported geometry in owned roof')
            faces=[]
            for f in g.Faces:
                if not isinstance(f,db.PlanarFace): raise ValueError('Nonplanar owned roof face')
                edges=[]
                for loop in f.GetEdgesAsCurveLoops():
                    for curve in loop:
                        if not isinstance(curve,db.Line): raise ValueError('Nonlinear owned roof edge')
                        edges.append(tuple(from_xyz(curve.GetEndPoint(i)).xyz() for i in (0,1)))
                faces.append(edges)
            solids.append((g.Volume*(0.3048**3),faces))
        return geometry_digest(solids)
    def read_owned_roof(self,element):
        self._authorize()
        if not isinstance(element,self.db.DirectShape) or not element.IsValidObject or not element.Document.Equals(self.doc):
            raise ValueError('Select an owned TECTRA geometric roof')
        schema=self._schema()
        if schema is None: raise ValueError('No TECTRA ownership schema in this project')
        systems=[]
        for e in self.db.FilteredElementCollector(self.doc).OfClass(self.DataStorage):
            row=self._read(e,schema)
            if row is not None: systems.append(row)
        return validate_owned_roof(element.UniqueId,element.ApplicationId,element.ApplicationDataId,
                                   self._read(element,schema),systems,self._geometry_digest(element))
    def _fingerprint(self,element):
        # Actual instance geometry and readable parameters, not just stored centerlines.
        # Tessellation/parameter instability may cause conservative refusal; never
        # substitute a metadata-only pass. No raw parameter values exported.
        db=self.db; options=db.Options(); options.DetailLevel=db.ViewDetailLevel.Fine
        faces=[]
        def walk(geometry,depth):
            if geometry is None or depth>8: raise ValueError('Geometry unavailable')
            for g in geometry:
                if isinstance(g,db.GeometryInstance): walk(g.GetInstanceGeometry(),depth+1)
                elif isinstance(g,db.Solid) and g.Volume>1e-12:
                    for face in g.Faces:
                        mesh=face.Triangulate()
                        if mesh is None or mesh.NumTriangles<1: raise ValueError('Face triangulation unavailable')
                        triangles=[]
                        for i in range(mesh.NumTriangles):
                            tri=mesh.get_Triangle(i)
                            triangles.append(sorted(tuple(int(round(v*1000000.)) for v in from_xyz(tri.get_Vertex(j)).xyz()) for j in range(3)))
                        faces.append((str(face.MaterialElementId),sorted(triangles)))
                elif isinstance(g,db.Mesh): raise ValueError('Mesh-only geometry cannot be verified')
        walk(element.get_Geometry(options),0)
        if not faces: raise ValueError('No verified physical geometry')
        parameters=[]
        for parameter in element.GetOrderedParameters():
            if parameter.IsReadOnly or not parameter.HasValue: continue
            storage=parameter.StorageType
            if storage==db.StorageType.Double: value=round(parameter.AsDouble(),9)
            elif storage==db.StorageType.Integer: value=parameter.AsInteger()
            elif storage==db.StorageType.String: value=parameter.AsString()
            elif storage==db.StorageType.ElementId: value=str(parameter.AsElementId())
            else: continue
            parameters.append((str(parameter.Id),str(storage),value))
        return fingerprint({'type':str(element.GetTypeId()),'pinned':bool(element.Pinned),'faces':sorted(faces),'parameters':sorted(parameters,key=lambda x:(x[0],x[1]))})
    def _try_fingerprint(self,element):
        try: return self._fingerprint(element)
        except Exception: return None
    def _system_audit(self,element):
        self._authorize()
        return self._read_system_audit(element)

    def _read_system_audit(self,element):
        # Read-only audit used both by authorized entry points and by their
        # active transaction before commit. Opening a new transaction here
        # would reject a valid Modifiable document on the real host.
        schema=self._schema()
        if schema is None: raise ValueError('No TECTRA ownership records')
        tag=self._read(element,schema)
        if not tag or tag.get('kind')!='component': raise ValueError('Select an owned generated component')
        comp=Component.from_dict(tag['component']); sid=comp.system_id
        records=[]
        for e in self.db.FilteredElementCollector(self.doc).OfClass(self.DataStorage):
            row=self._read(e,schema)
            if row is not None: records.append((e,row))
        matches=[(e,row) for e,row in records if row.get('kind')=='system' and row.get('registry',{}).get('system_id')==sid]
        if len(matches)!=1: raise ValueError('Missing or ambiguous system registry')
        storage,record=matches[0]
        if element.UniqueId not in record['elements']: raise ValueError('Selected element is a copied or foreign tag')
        elements={}; observations={}
        for uid in record['elements']:
            e=self.doc.GetElement(uid)
            if e is None or not e.IsValidObject: raise ValueError('Owned element missing')
            data=self._read(e,schema)
            if not isinstance(data,dict): raise ValueError('Ownership tag missing')
            observations[uid]={'tag':data,'fingerprint':self._try_fingerprint(e)}
            elements[uid]=e
        # Detect copied/extra tagged components without treating them as ours.
        tagged=self.db.FilteredElementCollector(self.doc).WherePasses(self.ExtensibleStorageFilter(self.guid)).WhereElementIsNotElementType()
        refs=[]
        handlers={}
        for e in tagged:
            data=self._read(e,schema)
            if not data: continue
            if data.get('kind')=='component' and data.get('component',{}).get('system_id')==sid and e.UniqueId not in elements:
                raise ValueError('Extra or copied ownership tag detected')
            component=data.get('component',{})
            if (component.get('configuration') or {}).get('role')=='independent_connection':
                owner=component.get('system_id')
                if owner in handlers: raise ValueError('Ambiguous independent handler ownership')
                handlers[owner]=e
            if data.get('kind')=='documentation' and data.get('source_system_id')==sid: refs.append(e.UniqueId)
        checked=set()
        for e,row in records:
            owner=(row.get('registry') or {}).get('system_id')
            independent=(owner in handlers or 'connection_sources' in row or 'connection_template' in row
                         or (row.get('plan') or {}).get('mode')=='independent_connection')
            if independent:
                handler=handlers.get(owner)
                if owner in checked or handler is None or row.get('elements')!=[handler.UniqueId]:
                    raise ValueError('Missing or ambiguous independent connection registry or handler')
                checked.add(owner)
                tag=self._read(handler,schema)
                component=Component.from_dict(tag['component'])
                if component.module_id!='M11' or not isinstance(handler,self.db.Structure.StructuralConnectionHandler):
                    raise ValueError('Invalid independent connection handler')
                validate_connection_record(row,component.configuration)
                audit=validate_members(row,{handler.UniqueId:{'tag':tag,'fingerprint':self._try_fingerprint(handler)}})
                if audit[0]['status']!='verified': raise ValueError('Independent handler has changed')
                sources=self._verify_independent_sources(row,schema)
                verify_connected_ids([str(self.doc.GetElement(r['uid']).Id) for r in sources],
                                     [str(i) for i in handler.GetConnectedElementIds()],
                                     bool(handler.IsDetailed()),len(list(handler.GetSubelements())))
            if e.Id.Equals(storage.Id): continue
            if row.get('source_unique_id') in elements or (row.get('source_ownership') or {}).get('system_id')==sid or referenced_system(row,sid,elements): refs.append(e.UniqueId)
        if set(handlers)!=checked: raise ValueError('Independent connection storage missing')
        # A native handler can outlive both its tag and its storage record.
        # Guard foreign dependencies too, without claiming ownership of them.
        member_ids=set(str(e.Id) for e in elements.values())
        known=set(h.UniqueId for h in handlers.values())
        for handler in self.db.FilteredElementCollector(self.doc).OfClass(self.db.Structure.StructuralConnectionHandler):
            if handler.UniqueId in known or handler.UniqueId in elements: continue
            if member_ids.intersection(str(i) for i in handler.GetConnectedElementIds()):
                refs.append(handler.UniqueId)
        rows=validate_members(record,observations)
        return storage,record,elements,observations,rows,refs
    def audit_schedule(self,element):
        storage,record,elements,observations,rows,refs=self._system_audit(element)
        result=[]
        for row in rows:
            e=elements[row['uid']]
            c=Component.from_dict(observations[row['uid']]['tag']['component'])
            typ=self.doc.GetElement(e.GetTypeId())
            length=''
            if isinstance(e.Location,self.db.LocationCurve):
                length='%.6f'%feet_to_metres(e.Location.Curve.Length)
            result.append({'system':c.system_id,'component':c.component_id,'module':c.module_id,
                           'role':c.configuration.get('role',''),'actual_type':typ.Name if typ is not None else '',
                           'location_length_m':length,'audit_status':row['status']})
        return result,len(refs)
    def delete_system(self,element):
        storage,record,elements,observations,rows,refs=self._system_audit(element)
        ids=deletion_ids(record,observations,refs)
        expected=set(str(elements[uid].Id) for uid in ids); expected.add(str(storage.Id))
        native=self.List[self.db.ElementId]()
        for uid in ids: native.Add(elements[uid].Id)
        native.Add(storage.Id)
        column_uid=next((r['uid'] for r in record.get('connection_sources',[]) if r['role']=='column'),None)
        previous=self._column_connections(column_uid,self._schema(),element.UniqueId) if column_uid else {}
        def write():
            deleted=set(str(i) for i in self.doc.Delete(native))
            # Revit may delete hosting, sketches, tags or external dependents.
            # Refuse the entire transaction if anything unexpected is included.
            if deleted!=expected: raise ValueError('Deletion would affect other or unexpected elements; rolled back')
            if any(self.doc.GetElement(uid) is not None for uid in ids): raise RuntimeError('Owned element deletion incomplete')
            if 'connection_sources' in record:
                self.doc.Regenerate()
                sources=self._verify_independent_sources(record,self._schema())
                for source in sources:
                    self._verified_system(self.doc.GetElement(source['uid']))
                if column_uid and previous!=self._column_connections(column_uid,self._schema()):
                    raise ValueError('Deleting this joint changed a surviving column connection')
            return len(ids)
        return create_with_transaction(self.adapter,write)
    def create_system_section(self,element,scale):
        if scale not in (50,20,10,5): raise ValueError('Supported drawing scales are 1:50, 1:20, 1:10 and 1:5')
        storage,record,elements,observations,rows,refs=self._read_system_audit(element)
        if any(row['status']!='verified' for row in rows): raise ValueError('Section requires verified current system geometry')
        db=self.db; points=[]
        for e in elements.values():
            box=e.get_BoundingBox(None)
            if box is None: raise ValueError('Actual component bounds unavailable')
            points.extend(from_xyz(box.Transform.OfPoint(db.XYZ(x,y,z))).xyz()
                          for x in (box.Min.X,box.Max.X) for y in (box.Min.Y,box.Max.Y) for z in (box.Min.Z,box.Max.Z))
        angle=record['plan']['layout'][0]
        origin,basis,lo,hi=section_box(points,angle)
        sid=record['registry']['system_id']; key='section:'+sid+':'+str(scale)
        schema=self._schema()
        for v in db.FilteredElementCollector(self.doc).OfClass(db.ViewSection):
            tag=self._read(v,schema)
            if tag and tag.get('documentation_key')==key: raise ValueError('This system section already exists at the requested scale')
        types=[t for t in db.FilteredElementCollector(self.doc).OfClass(db.ViewFamilyType) if t.ViewFamily==db.ViewFamily.Section]
        if not types: raise ValueError('No loaded Section view family type')
        transform=db.Transform.Identity
        transform.Origin=self.xyz(Point(*origin))
        transform.BasisX=db.XYZ(*basis[0]); transform.BasisY=db.XYZ(*basis[1]); transform.BasisZ=db.XYZ(*basis[2])
        box=db.BoundingBoxXYZ(); box.Transform=transform
        box.Min=self.xyz(Point(*lo)); box.Max=self.xyz(Point(*hi))
        box.Enabled=True
        def write():
            self.schema=schema
            view=db.ViewSection.CreateSection(self.doc,types[0].Id,box)
            if view is None: raise RuntimeError('Native section creation failed')
            view.Scale=scale
            view.Name='TECTRA '+sid[-8:]+' SECTION 1-'+str(scale)+' (UNVERIFIED DESIGN)'
            if view.Scale!=scale: raise RuntimeError('Native view scale readback failed')
            self._tag(view,{'schema':1,'kind':'documentation','source_system_id':sid,'documentation_key':key,
                            'scale':scale,'engineering_verified':False})
            return view.Id
        return create_with_transaction(self.adapter,write)
    def _independent_source(self,e,schema):
        db=self.db
        if not isinstance(e,db.FamilyInstance) or not e.IsValidObject or not e.Document.Equals(self.doc) or e.Category is None:
            raise ValueError('Select a native structural family instance in the active document')
        tag=self._read(e,schema)
        if not isinstance(tag,dict) or tag.get('kind')!='component' or tag.get('schema')!=1: raise ValueError('Select a TECTRA-owned source member')
        c=Component.from_dict(tag['component']); role=c.configuration.get('role')
        category=db.BuiltInCategory.OST_StructuralColumns if role=='column' else db.BuiltInCategory.OST_StructuralFraming
        if not e.Category.Id.Equals(db.ElementId(category)) or e.Pinned or c.manual_modified: raise ValueError('Invalid or manually protected structural source')
        return {'uid':e.UniqueId,'system_id':c.system_id,'component_id':c.component_id,'module_id':c.module_id,
                'role':role,'fingerprint':self._fingerprint(e)}
    def _verify_independent_sources(self,record,schema):
        template=record['connection_template']
        expected=validate_sources(template,record['connection_sources'])
        actual=[self._independent_source(self.doc.GetElement(r['uid']),schema) for r in expected]
        verify_sources_unchanged(expected,actual,template)
        return actual
    def _verified_system(self,element):
        storage,record,elements,observations,rows,refs=self._read_system_audit(element)
        if any(row['status']!='verified' for row in rows):
            raise ValueError('Source system has changed or unverified components')
        return storage,record

    def _column_connections(self,column_uid,schema,exclude=None):
        """Capture immutable live evidence for every older joint on this column."""
        result={}
        for storage in self.db.FilteredElementCollector(self.doc).OfClass(self.DataStorage):
            record=self._read(storage,schema)
            if not record or 'connection_sources' not in record: continue
            sources=validate_sources(record['connection_template'],record['connection_sources'])
            if sources[0]['uid']!=column_uid: continue
            uid,=record['elements']
            if uid==exclude: continue
            handler=self.doc.GetElement(uid)
            if handler is None: raise ValueError('Shared column handler missing')
            self._verified_system(handler)
            owners=[]
            for source in sources:
                member=self.doc.GetElement(source['uid'])
                owner,owner_record=self._verified_system(member)
                owners.append((owner.UniqueId,fingerprint(owner_record),self._independent_source(member,schema)))
            result[uid]=fingerprint([storage.UniqueId,record,self._fingerprint(handler),
                                     sorted(str(i) for i in handler.GetConnectedElementIds()),owners])
        return result

    def inspect_column_base(self,column,plate,foundation):
        """Read an existing C05 assembly without taking ownership of supports."""
        self._authorize()
        db=self.db
        ids=set()
        for element,category in ((column,db.BuiltInCategory.OST_StructuralColumns),
                                 (plate,db.BuiltInCategory.OST_StructConnectionPlates),
                                 (foundation,db.BuiltInCategory.OST_StructuralFoundation)):
            if (element is None or not element.IsValidObject or not element.Document.Equals(self.doc)
                    or element.Category is None or not element.Category.Id.Equals(db.ElementId(category))):
                raise ValueError('Select the column, a native steel plate and a structural foundation in the active project')
            ids.add(element.UniqueId)
        if len(ids)!=3: raise ValueError('Column base requires three distinct physical elements')
        self._verified_system(column)
        owner=self._independent_source(column,self._schema())
        if owner['module_id']!='M10' or owner['role']!='column': raise ValueError('Select an owned structural column')
        bottom=self._verify_bearing(foundation,plate)
        top=self._verify_bearing(plate,column)
        thickness=top['seat_elevation_m']-bottom['seat_elevation_m']
        if thickness<=0: raise ValueError('Base plate has no positive seated thickness')
        return dict(column=owner,plate_uid=plate.UniqueId,foundation_uid=foundation.UniqueId,
                    lower_seat=bottom,upper_seat=top,plate_thickness_m=thickness,engineering_verified=False)

    def _detail_source(self,plate):
        db=self.db
        if (plate is None or not plate.IsValidObject or not plate.Document.Equals(self.doc)
                or self.doc.GetElement(plate.UniqueId) is None):
            raise ValueError('C05 detail source plate is missing from the active document')
        if plate.Category is None or not plate.Category.Id.Equals(db.ElementId(db.BuiltInCategory.OST_StructConnectionPlates)):
            raise ValueError('Select a generated C05 steel plate')
        storage,record=self._verified_system(plate)
        if record.get('plan',{}).get('mode')!='column_base' or record.get('elements')!=[plate.UniqueId]:
            raise ValueError('C05 plate ownership is missing or changed')
        comp=Component.from_dict(self._read(plate,self._schema())['component'])
        cfg=comp.configuration
        if comp.module_id!='M11' or cfg.get('role')!='base_plate': raise ValueError('Invalid base plate ownership')
        column=self.doc.GetElement(cfg['column_uid'])
        foundation=self.doc.GetElement(cfg['foundation_uid'])
        if (column is None or foundation is None or record.get('source_unique_id')!=foundation.UniqueId
                or self._independent_source(column,self._schema())!=record.get('source_ownership')):
            raise ValueError('C05 column or foundation identity changed')
        self._verified_system(column)
        lo,hi=self._plate_extent(plate,True)
        size=[hi[k]-lo[k] for k in range(3)]
        saved=cfg.get('dimensions_m',[])
        if len(saved)!=3 or max(abs(x-y) for x,y in zip(size,saved))>1e-7 or abs(lo[2]-cfg['elevation_m'])>1e-7:
            raise ValueError('C05 plate dimensions or elevation changed')
        return dict(plate_uid=plate.UniqueId,column_uid=column.UniqueId,foundation_uid=foundation.UniqueId,
                    storage_uid=storage.UniqueId,system=comp.system_id,lo=list(lo),hi=list(hi),size=size,
                    plate_digest=self._fingerprint(plate),foundation_digest=self._fingerprint(foundation))

    def _draw_base_detail(self,source,scale,name):
        db=self.db
        types=[t for t in db.FilteredElementCollector(self.doc).OfClass(db.ViewFamilyType)
               if t.ViewFamily==db.ViewFamily.Detail]
        if not types: raise ValueError('No Detail view family type in this project')
        lo,hi=source['lo'],source['hi']
        x,y,t=source['size']
        # Model coordinates in metres. Leave 65 mm of paper space for the legend.
        margin=0.01*scale
        frame=db.Transform.Identity
        frame.Origin=self.xyz(Point(lo[0],lo[1],hi[2]))
        frame.BasisX=db.XYZ.BasisX.Negate()
        frame.BasisY=db.XYZ.BasisY
        frame.BasisZ=db.XYZ.BasisZ.Negate()
        box=db.BoundingBoxXYZ()
        box.Transform=frame
        box.Min=self.xyz(Point(-x-margin-0.065*scale,-margin,-margin))
        box.Max=self.xyz(Point(margin,y+margin,t+margin))
        view=db.ViewSection.CreateDetail(self.doc,types[0].Id,box)
        view.Scale=scale
        view.Name=name
        anchor=self.xyz(Point(hi[0]+margin,hi[1],hi[2]))
        lines=['C05 base plate','Width %.3f mm'%(x*1000),'Length %.3f mm'%(y*1000),
               'Thickness %.3f mm'%(t*1000),'Bottom elevation %.6f m'%lo[2]]
        label='\r'.join(lines)
        style=self.doc.GetDefaultElementTypeId(db.ElementTypeGroup.TextNoteType)
        note=db.TextNote.Create(self.doc,view.Id,anchor,label,style)
        return view,note,label

    def _detail_placement(self,view,note):
        box=view.CropBox
        transform=box.Transform
        vectors=[box.Min,box.Max,transform.Origin,transform.BasisX,transform.BasisY,transform.BasisZ,note.Coord]
        return [bool(view.CropBoxActive)]+[[round(p.X,8),round(p.Y,8),round(p.Z,8)] for p in vectors]

    def _check_base_detail(self,view,tag,source,scale,name):
        note=self.doc.GetElement(tag.get('note_uid'))
        if (tag.get('view_uid')!=view.UniqueId or tag.get('source')!=source or tag.get('scale')!=scale
                or view.Scale!=scale or view.IsTemplate or view.Name!=name or note is None
                or self._detail_placement(view,note)!=tag.get('placement')
                or not note.OwnerViewId.Equals(view.Id) or note.Text.splitlines()!=tag['label'].splitlines()
                or not any(e.Id.Equals(self.doc.GetElement(source['plate_uid']).Id) for e in
                           self.db.FilteredElementCollector(self.doc,view.Id).OfCategory(
                               self.db.BuiltInCategory.OST_StructConnectionPlates).WhereElementIsNotElementType())):
            raise ValueError('C05 detail view or source is stale; review its ownership, visibility and measurements')

    def create_base_detail(self,plate,scale):
        self._authorize()
        if scale not in (5,10): raise ValueError('C05 detail scale must be 1:5 or 1:10')
        source=self._detail_source(plate)
        key='base-detail:'+plate.UniqueId+':'+str(scale)
        name='TECTRA C05 '+plate.UniqueId+' 1-'+str(scale)
        schema=self._schema()
        matches=[]
        for view in self.db.FilteredElementCollector(self.doc).OfClass(self.db.ViewSection):
            tag=self._read(view,schema)
            if (tag or {}).get('documentation_key')==key or view.Name==name:
                if (tag or {}).get('documentation_key')!=key: raise ValueError('C05 detail name already occupied')
                matches.append((view,tag))
        if len(matches)>1: raise ValueError('Ambiguous duplicate C05 detail views')
        if matches:
            view,tag=matches[0]
            self._check_base_detail(view,tag,source,scale,name)
            return view.Id
        def write():
            self.schema=schema
            view,note,label=self._draw_base_detail(source,scale,name)
            self.doc.Regenerate()
            tag=dict(schema=1,kind='documentation',placement=self._detail_placement(view,note),source_system_id=source['system'],documentation_key=key,
                     view_uid=view.UniqueId,note_uid=note.UniqueId,source=source,label=label,scale=scale)
            self._tag(view,tag)
            self.doc.Regenerate()
            if self._detail_source(plate)!=source: raise ValueError('C05 plate or source changed while creating detail')
            self._check_base_detail(view,self._read(view,schema),source,scale,name)
            return view.Id
        return create_with_transaction(self.adapter,write)

    def _plate_extent(self,element,rectangular=False):
        solids=self._physical_solids(element)
        pts=[from_xyz(v).xyz() for solid,_ in solids for face in solid.Faces
             for v in face.Triangulate().Vertices]
        lo,hi=bounds(pts)
        if rectangular:
            volume=(hi[0]-lo[0])*(hi[1]-lo[1])*(hi[2]-lo[2])
            if (len(solids)!=1 or volume<=0 or
                    abs(solids[0][0].Volume*0.3048**3-volume)>volume*1e-7):
                raise ValueError('C05 requires a solid, unperforated rectangular plate aligned to project axes')
        return lo,hi

    def _base_layout(self,column,foundation,pattern):
        db=self.db
        for element,category in ((column,db.BuiltInCategory.OST_StructuralColumns),
                                 (foundation,db.BuiltInCategory.OST_StructuralFoundation),
                                 (pattern,db.BuiltInCategory.OST_StructConnectionPlates)):
            if (element is None or not element.IsValidObject or not element.Document.Equals(self.doc)
                    or element.Category is None or not element.Category.Id.Equals(db.ElementId(category))):
                raise ValueError('C05 needs a project column, foundation and native reference plate')
        schema=self._schema()
        self._verified_system(column)
        owner=self._independent_source(column,schema)
        if owner['role']!='column' or owner['module_id']!='M10': raise ValueError('Select an owned M10 column')
        plo,phi=self._plate_extent(pattern,True)
        clo,chi=self._plate_extent(column)
        flo,fhi=self._plate_extent(foundation)
        size=[phi[k]-plo[k] for k in range(3)]
        if abs(clo[2]-fhi[2]-size[2])>1e-7*0.3048:
            raise ValueError('Clear vertical gap must equal the reference plate thickness')
        lo=[(clo[k]+chi[k]-size[k])/2 for k in (0,1)]+[fhi[2]]
        hi=[lo[k]+size[k] for k in range(3)]
        if any(lo[k]<flo[k]-1e-7 or hi[k]>fhi[k]+1e-7 or
               lo[k]>clo[k]+1e-7 or hi[k]<chi[k]-1e-7 for k in (0,1)):
            raise ValueError('Insufficient horizontal room for full plate and column footprint')
        materials=sorted(str(x) for x in pattern.GetMaterialIds(False))
        if not materials: raise ValueError('Reference plate material identity is unavailable')
        return dict(column=owner,foundation=foundation.UniqueId,foundation_digest=self._fingerprint(foundation),
                    pattern=pattern.UniqueId,pattern_digest=self._fingerprint(pattern),
                    materials=materials,
                    size=size,lo=lo,hi=hi,shift=[lo[k]-plo[k] for k in range(3)])

    def _base_matches(self,layout,column,foundation):
        db=self.db
        # Search the open interior, excluding mere contact with the two seats.
        low=self.xyz(Point(*layout['lo'])); high=self.xyz(Point(*layout['hi']))
        box=db.Outline(low,high)
        filt=db.BoundingBoxIntersectsFilter(box,-1e-8)
        matches=[]
        for e in db.FilteredElementCollector(self.doc).WherePasses(filt).WhereElementIsNotElementType():
            if e.UniqueId in (column.UniqueId,foundation.UniqueId) or e.ViewSpecific or e.Category is None: continue
            if e.Category.CategoryType!=db.CategoryType.Model: continue
            if not e.Category.Id.Equals(db.ElementId(db.BuiltInCategory.OST_StructConnectionPlates)):
                raise ValueError('Insufficient installation space: model bounds occupy the plate location')
            lo,hi=self._plate_extent(e,True)
            if (any(abs(actual-expected)>1e-7 for actual,expected in zip(tuple(lo)+tuple(hi),layout['lo']+layout['hi']))
                    or sorted(str(x) for x in e.GetMaterialIds(False))!=layout['materials']):
                raise ValueError('An incompatible plate occupies the requested base')
            lower=self._verify_bearing(foundation,e)
            self._verify_bearing(e,column)
            area=layout['size'][0]*layout['size'][1]
            if abs(lower['seat_patch_m2']-area)>area*1e-6:
                raise ValueError('Foundation does not support the complete plate footprint')
            matches.append(e)
        if len(matches)>1: raise ValueError('Multiple plates occupy the same base')
        return matches

    def preview_base_plate(self,column,foundation,pattern):
        self._authorize()
        layout=self._base_layout(column,foundation,pattern)
        matches=self._base_matches(layout,column,foundation)
        existing=matches[0] if matches else None
        key='C05:'+column.UniqueId
        for storage in self.db.FilteredElementCollector(self.doc).OfClass(self.DataStorage):
            record=self._read(storage,self._schema())
            if record and key in record.get('duplicate_keys',[]):
                if existing is None or record.get('elements')!=[existing.UniqueId] or record.get('source_unique_id')!=foundation.UniqueId:
                    raise ValueError('Existing owned base has moved or its support record disagrees')
                self._verified_system(existing)
        if existing is not None and self._read(existing,self._schema()) is not None:
            _,record=self._verified_system(existing)
            if key not in record.get('duplicate_keys',[]): raise ValueError('Base plate belongs to another system')
        layout['existing']=existing.UniqueId if existing is not None else None
        return layout

    def generate_base_plate(self,column,foundation,pattern,preview):
        layout=self.preview_base_plate(column,foundation,pattern)
        if layout!=preview: raise ValueError('Base plate preview changed; inspect the current site')
        if layout['existing']: return layout['existing']
        schema=self._schema()
        if self._read(pattern,schema) is not None or list(pattern.GetEntitySchemaGuids()):
            raise ValueError('Use a standalone reference plate without ownership or custom records')
        if list(pattern.GetDependentElements(None)):
            raise ValueError('Reference plate has dependent elements; select an isolated plate')
        if pattern.Pinned or not pattern.GroupId.Equals(self.db.ElementId.InvalidElementId):
            raise ValueError('Reference plate must be unpinned and ungrouped')
        def write():
            self.schema=schema
            ids=list(self.db.ElementTransformUtils.CopyElement(self.doc,pattern.Id,self.xyz(Point(*layout['shift']))))
            if len(ids)!=1: raise ValueError('Native copy did not create exactly one plate')
            self.doc.Regenerate()
            plate=self.doc.GetElement(ids[0])
            if plate is None or plate.UniqueId==pattern.UniqueId or list(plate.GetEntitySchemaGuids()):
                raise ValueError('Native copy identity could not be verified')
            if self._base_layout(column,foundation,pattern)!=dict((k,v) for k,v in layout.items() if k!='existing'):
                raise ValueError('Column, foundation or reference plate changed during generation')
            matches=self._base_matches(layout,column,foundation)
            if len(matches)!=1 or matches[0].UniqueId!=plate.UniqueId: raise ValueError('Final seat or plate identity mismatch')
            sid='base-'+uuid.uuid4().hex
            cfg=dict(role='base_plate',foundation_uid=foundation.UniqueId,column_uid=column.UniqueId,
                     dimensions_m=layout['size'],elevation_m=layout['lo'][2],engineering_verified=False)
            component=Component(sid,'plate','M11',VERSION,uuid.uuid4().hex,[],False,cfg)
            registry=ProjectRegistry(sid)
            registry.add(component)
            self._tag(plate,dict(schema=1,kind='component',component=component.to_dict()))
            storage=self.DataStorage.Create(self.doc)
            self._tag(storage,dict(schema=1,kind='system',registry=registry.to_dict(),
                      duplicate_keys=['C05:'+column.UniqueId],source_unique_id=foundation.UniqueId,
                      source_ownership=layout['column'],plan=dict(mode='column_base',layout=[0.]),
                      elements=[plate.UniqueId],element_fingerprints={plate.UniqueId:self._fingerprint(plate)}))
            self._verified_system(plate)
            return plate.UniqueId
        return create_with_transaction(self.adapter,write)

    def preview_independent_connection(self,template,first,second):
        self._authorize()
        schema=self._schema()
        if schema is None: raise ValueError('No verified TECTRA source systems')
        rows=[]
        for e in (first,second):
            _,record,elements,observations,audit,refs=self._system_audit(e)
            if any(x['status']!='verified' for x in audit): raise ValueError('Source system has changed or unverified components')
            rows.append(self._independent_source(e,schema))
        rows=validate_sources(template,rows)
        a,b=[self.doc.GetElement(r['uid']) for r in rows]
        if template=='C17':
            # A first connection establishes the single column owner. A shared
            # interface adds a distinct beam system to this same native column.
            prior=False
            for storage in self.db.FilteredElementCollector(self.doc).OfClass(self.DataStorage):
                record=self._read(storage,schema)
                if not record or 'connection_sources' not in record: continue
                sources=validate_sources(record['connection_template'],record['connection_sources'])
                if (sources[0]==rows[0] and sources[1]['system_id']!=rows[1]['system_id']
                        and sources[1]['uid']!=rows[1]['uid']):
                    prior=True
            if not prior: raise ValueError('C17 requires an audited connection to another system on this column')
        return rows,self._verify_bearing(a,b,template)
    def create_independent_connection(self,template,first,second,connection_type,preview):
        self._authorize(); db=self.db
        if not isinstance(connection_type,db.Structure.StructuralConnectionHandlerType) or not connection_type.IsValidObject or not connection_type.Document.Equals(self.doc) or not connection_type.IsDetailed():
            raise ValueError('Select a loaded detailed structural connection type')
        rows,contact=self.preview_independent_connection(template,first,second)
        verify_sources_unchanged(preview,rows,template)
        native_members=[self.doc.GetElement(r['uid']) for r in rows]
        expected_ids=set(str(e.Id) for e in native_members)
        # Native connection types may change source members. This first safe
        # cross-system implementation refuses such types instead of silently
        # rewriting independent system geometry or ownership.
        for handler in db.FilteredElementCollector(self.doc).OfClass(db.Structure.StructuralConnectionHandler):
            if expected_ids.issubset(set(str(i) for i in handler.GetConnectedElementIds())):
                raise ValueError('A native connection already relates these two members')
        sid='connection-'+uuid.uuid4().hex; cid='joint-'+uuid.uuid4().hex
        registry=ProjectRegistry(sid); schema=self._schema()
        def write():
            self.schema=schema
            previous=self._column_connections(rows[0]['uid'],schema) if template=='C17' else {}
            if template=='C17' and not previous: raise ValueError('Shared column connection missing before creation')
            native_ids=self.List[db.ElementId]()
            # Supporting member first, carried member second.
            for e in native_members: native_ids.Add(e.Id)
            handler=db.Structure.StructuralConnectionHandler.Create(self.doc,native_ids,connection_type.Id)
            if handler is None: raise RuntimeError('Native detailed connection creation failed')
            self.doc.Regenerate()
            if not handler.GetTypeId().Equals(connection_type.Id): raise ValueError('Native connection type was changed')
            verify_connected_ids([str(e.Id) for e in native_members],[str(i) for i in handler.GetConnectedElementIds()],bool(handler.IsDetailed()),len(list(handler.GetSubelements())))
            meta={'connection_template':template,'connection_sources':rows}
            self._verify_independent_sources(meta,schema)
            # Check contact again on the regenerated native solids.
            contact_after=self._verify_bearing(native_members[0],native_members[1],template)
            evidence={'role':'independent_connection','template':template,'type_unique_id':connection_type.UniqueId,
                      'sources':rows,'pre_contact':contact,'post_contact':contact_after,
                      'native_detailed':True,'subelements':len(list(handler.GetSubelements())),
                      'engineering_verified':False}
            comp=Component(sid,cid,'M11',VERSION,uuid.uuid4().hex,[],False,evidence); registry.add(comp)
            self._tag(handler,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
            storage=self.DataStorage.Create(self.doc)
            meta.update(schema=1,kind='system',duplicate_keys=[],plan={'mode':'independent_connection','layout':[0.]},
                        source_unique_id=None,source_ownership=None,registry=json.loads(json.dumps(registry.to_dict())),
                        elements=[handler.UniqueId],element_fingerprints={handler.UniqueId:self._fingerprint(handler)})
            self._tag(storage,meta)
            if template=='C17':
                self.doc.Regenerate()
                self._verified_system(handler)
                if previous!=self._column_connections(rows[0]['uid'],schema,handler.UniqueId):
                    raise ValueError('Creating this joint changed a prior shared column connection')
            return handler.Id
        return create_with_transaction(self.adapter,write)
    def _check_existing_beams(self,entries,exclude=()):
        db=self.db; exclude=set(exclude)
        for e in db.FilteredElementCollector(self.doc).OfCategory(db.BuiltInCategory.OST_StructuralFraming).WhereElementIsNotElementType():
            if e.UniqueId in exclude: continue
            loc=e.Location
            if not isinstance(loc,db.LocationCurve) or not isinstance(loc.Curve,db.Line): continue
            from tectra_roof.modules.frame_layout import Member
            m=Member('existing',from_xyz(loc.Curve.GetEndPoint(0)),from_xyz(loc.Curve.GetEndPoint(1)))
            if any(collinear_overlap(m,b.member,VERIFY_M) for b in entries): raise ValueError('Requested beam overlaps an existing structural framing centerline')
    def generate_independent_beams(self,entries,level):
        self._authorize(); db=self.db
        if not isinstance(level,db.Level) or not level.IsValidObject or not level.Document.Equals(self.doc): raise ValueError('Select an active project level')
        verify_distinct([b.member for b in entries]); self._check_existing_beams(entries)
        symbols={}
        for entry in entries:
            sym=self.doc.GetElement(entry.symbol_uid)
            if not isinstance(sym,db.FamilySymbol) or not sym.IsValidObject or sym.Category is None or not sym.Category.Id.Equals(db.ElementId(db.BuiltInCategory.OST_StructuralFraming)):
                raise ValueError('Independent beam family unavailable')
            symbols[entry.symbol_uid]=sym
        sid='beams-'+uuid.uuid4().hex; operation=uuid.uuid4().hex
        registry=ProjectRegistry(sid); output=[]
        def write():
            self.schema=self._schema(True)
            for sym in symbols.values():
                if not sym.IsActive: sym.Activate()
            self.doc.Regenerate()
            for entry in entries:
                e=self._beam(entry.member,symbols[entry.symbol_uid],level,entry.rotation)
                key='beam-'+uuid.uuid4().hex
                comp=Component(sid,key,'M06',VERSION,operation,[],False,entry.to_dict()); registry.add(comp)
                self._tag(e,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                output.append(e)
            self.doc.Regenerate()
            for e,entry in zip(output,entries):
                self._verify_beam(e,entry.member,entry.rotation); self._physical_solids(e)
            storage=self.DataStorage.Create(self.doc)
            meta={'schema':1,'kind':'system','duplicate_keys':[],'plan':{'mode':'independent_beams','layout':[0.],'beams':[b.to_dict() for b in entries]},
                  'source_unique_id':None,'source_ownership':None,'registry':json.loads(json.dumps(registry.to_dict())),
                  'elements':[e.UniqueId for e in output],'element_fingerprints':dict((e.UniqueId,self._fingerprint(e)) for e in output)}
            self._tag(storage,meta)
            return tuple(e.Id for e in output)
        return create_with_transaction(self.adapter,write)
    def edit_independent_beams(self,element,entries):
        # Keep actual native IDs and component IDs. Refuse any manual change,
        # external owned dependency or count/type change; never delete/recreate.
        storage,record,elements,observations,rows,refs=self._system_audit(element)
        if record.get('plan',{}).get('mode')!='independent_beams': raise ValueError('This edit command requires an independent beam system')
        ids=deletion_ids(record,observations,refs)
        if len(ids)!=len(entries): raise ValueError('In-place editing requires the original member count')
        verify_distinct([b.member for b in entries]); self._check_existing_beams(entries,ids)
        db=self.db; registry=ProjectRegistry(record['registry']['system_id']); operation=uuid.uuid4().hex
        for uid,entry in zip(ids,entries):
            prior=Component.from_dict(observations[uid]['tag']['component'])
            if prior.configuration.get('role')!=entry.member.role or prior.configuration.get('symbol_unique_id')!=entry.symbol_uid:
                raise ValueError('In-place edit preserves existing member roles and family types')
            if elements[uid].Pinned: raise ValueError('Pinned beam cannot be edited')
            if not isinstance(elements[uid].Location,db.LocationCurve): raise ValueError('Native beam location unavailable')
        def write():
            self.schema=self._schema()
            for uid,entry in zip(ids,entries):
                e=elements[uid]; old=Component.from_dict(observations[uid]['tag']['component'])
                e.Location.Curve=self._curve(entry.member.start,entry.member.end)
                p=e.get_Parameter(db.BuiltInParameter.STRUCTURAL_BEND_DIR_ANGLE)
                if p is None or (not same_rotation(p.AsDouble(),entry.rotation) and (p.IsReadOnly or not p.Set(math.radians(entry.rotation)))): raise ValueError('Beam rotation cannot be updated')
                comp=Component(old.system_id,old.component_id,old.module_id,VERSION,operation,list(old.dependencies),False,entry.to_dict()); registry.add(comp)
                self._tag(e,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
            self.doc.Regenerate()
            for uid,entry in zip(ids,entries):
                self._verify_beam(elements[uid],entry.member,entry.rotation); self._physical_solids(elements[uid])
            record['registry']=json.loads(json.dumps(registry.to_dict()))
            record['plan']['beams']=[entry.to_dict() for entry in entries]
            record['element_fingerprints']=dict((uid,self._fingerprint(elements[uid])) for uid in ids)
            self._tag(storage,record)
            return len(ids)
        return create_with_transaction(self.adapter,write)
    def _check_duplicate(self,keys):
        schema=self._schema()
        if schema is None: return
        for e in self.db.FilteredElementCollector(self.doc).OfClass(self.DataStorage):
            record=self._read(e,schema)
            if record is None: continue
            if record.get('schema')!=1 or record.get('kind')!='system' or not isinstance(record.get('duplicate_keys'),list):
                raise RuntimeError('Existing TECTRA ownership record needs review')
            if set(record['duplicate_keys']).intersection(keys):
                raise ValueError('An owned roof or framing system with this boundary already exists; editing is not enabled yet')
    def _solids(self,patch,thickness,material_id):
        db=self.db; result=self.List[db.GeometryObject]()
        polygons=[patch.points] if patch.is_planar else [tuple(patch.points[i] for i in t) for t in patch.triangles]
        for poly in polygons:
            loop=db.CurveLoop()
            for a,b in zip(poly,poly[1:]+poly[:1]): loop.Append(self._curve(a,b))
            loops=self.List[db.CurveLoop](); loops.Add(loop)
            options=db.SolidOptions(material_id,db.ElementId.InvalidElementId)
            solid=db.GeometryCreationUtilities.CreateExtrusionGeometry(loops,db.XYZ(0,0,-1),metres_to_feet(thickness),options)
            if solid is None or solid.Volume<=0: raise RuntimeError('Native roof solid creation failed')
            result.Add(solid)
        expected=patch.area*thickness/(0.3048**3)
        if abs(sum(x.Volume for x in result)-expected)>max(1e-5,expected*1e-7): raise RuntimeError('Roof solid volume mismatch')
        return result,expected
    def _geometric_roof(self,patch,thickness,material_id,component_id,assembly=()):
        db=self.db
        if assembly:
            solids=self.List[db.GeometryObject](); volume=0.
            for layer in assembly:
                mat=self.doc.GetElement(layer.material_uid)
                if not isinstance(mat,db.Material) or not mat.IsValidObject: raise ValueError('Selected layer material missing from project')
                parts,v=self._solids(layer_patch(patch,layer),layer.thickness,mat.Id)
                for solid in parts: solids.Add(solid)
                volume+=v
        else: solids,volume=self._solids(patch,thickness,material_id)
        cat=db.ElementId(db.BuiltInCategory.OST_GenericModel)
        shape=db.DirectShape.CreateElement(self.doc,cat)
        shape.ApplicationId=APP_ID; shape.ApplicationDataId=component_id
        shape.SetShape(solids); self.doc.Regenerate()
        actual=sum(g.Volume for g in shape.get_Geometry(db.Options()) if isinstance(g,db.Solid))
        if abs(actual-volume)>max(1e-5,volume*1e-6): raise RuntimeError('Stored DirectShape roof geometry mismatch')
        if assembly:
            expected=set(str(self.doc.GetElement(l.material_uid).Id) for l in assembly)
            actual_materials=set(str(f.MaterialElementId) for g in shape.get_Geometry(db.Options()) if isinstance(g,db.Solid) for f in g.Faces)
            if not expected.issubset(actual_materials): raise RuntimeError('Stored assembly material readback mismatch')
        return shape
    def _clerestory(self,panel,material_id,component_id):
        db=self.db; nx,ny,nz=panel.normal
        poly=tuple(Point(p.x-nx*panel.thickness/2.,p.y-ny*panel.thickness/2.,p.z) for p in panel.points)
        loop=db.CurveLoop()
        for a,b in zip(poly,poly[1:]+poly[:1]): loop.Append(self._curve(a,b))
        loops=self.List[db.CurveLoop](); loops.Add(loop)
        options=db.SolidOptions(material_id,db.ElementId.InvalidElementId)
        solid=db.GeometryCreationUtilities.CreateExtrusionGeometry(loops,db.XYZ(nx,ny,nz),metres_to_feet(panel.thickness),options)
        expected=panel.area*panel.thickness/(0.3048**3)
        if solid is None or abs(solid.Volume-expected)>max(1e-5,expected*1e-6): raise RuntimeError('Clerestory solid volume mismatch')
        shape=db.DirectShape.CreateElement(self.doc,db.ElementId(db.BuiltInCategory.OST_GenericModel))
        shape.ApplicationId=APP_ID; shape.ApplicationDataId=component_id
        solids=self.List[db.GeometryObject](); solids.Add(solid)
        shape.SetShape(solids); self.doc.Regenerate()
        actual=sum(g.Volume for g in shape.get_Geometry(db.Options()) if isinstance(g,db.Solid))
        if abs(actual-expected)>max(1e-5,expected*1e-6): raise RuntimeError('Stored clerestory geometry mismatch')
        return shape
    def _native_top(self,roof):
        refs=list(self.db.HostObjectUtils.GetTopFaces(roof))
        if len(refs)!=1: raise RuntimeError('Native roof does not have one supported top face')
        return patch_from_face(self.db,roof.GetGeometryObjectFromReference(refs[0]))
    def _native_roof(self,patch,thickness,level,roof_type):
        db=self.db; edge,angle=native_slope_edge(patch)
        footprint=db.CurveArray(); z=feet_to_metres(level.ProjectElevation)
        for a,b in zip(patch.points,patch.points[1:]+patch.points[:1]):
            footprint.Append(self._curve(Point(a.x,a.y,z),Point(b.x,b.y,z)))
        mapping=self.clr.Reference[db.ModelCurveArray]()
        roof=self.doc.Create.NewFootPrintRoof(footprint,level,roof_type,mapping)
        if roof is None: raise RuntimeError('Native footprint roof creation failed')
        curves=list(mapping.Value)
        if len(curves)!=len(patch.points): raise RuntimeError('Native footprint curve mapping mismatch')
        for i,curve in enumerate(curves):
            g=curve.GeometryCurve
            if not _same_points([from_xyz(g.GetEndPoint(j)) for j in (0,1)],
                                [patch.points[i],patch.points[(i+1)%len(patch.points)]],xy=True):
                raise RuntimeError('Native footprint edge order mismatch')
            roof.set_DefinesSlope(curve,i==edge)
            if i==edge: roof.set_SlopeAngle(curve,angle)
        self.doc.Regenerate()
        actual=self._native_top(roof)
        if not _same_points(actual.points,patch.points,xy=True): raise RuntimeError('Native roof boundary deviates from requested plan')
        p=patch.points[0]; shift=p.z-actual.height(p.x,p.y)
        offset=roof.get_Parameter(db.BuiltInParameter.ROOF_LEVEL_OFFSET_PARAM)
        if offset is None or offset.IsReadOnly or not offset.Set(offset.AsDouble()+metres_to_feet(shift)):
            raise RuntimeError('Native roof level offset cannot be set')
        self.doc.Regenerate()
        actual=self._native_top(roof)
        if not _same_points(actual.points,patch.points): raise RuntimeError('Native roof elevation verification failed')
        if abs(roof_vertical_thickness(db,roof,actual)-thickness)>VERIFY_M:
            raise ValueError('Selected native roof type does not match the requested vertical thickness')
        return roof
    def _column(self,member,symbol,level,rotation_deg):
        db=self.db; start=member.start; end=member.end
        e=self.doc.Create.NewFamilyInstance(self.xyz(start),symbol,level,db.Structure.StructuralType.Column)
        if e is None: raise RuntimeError('Native column creation failed')
        top_levels=sorted(list(db.FilteredElementCollector(self.doc).OfClass(db.Level)),key=lambda l:abs(feet_to_metres(l.ProjectElevation)-end.z))
        if not top_levels: raise ValueError('Column requires levels')
        top=top_levels[0]
        values=((db.BuiltInParameter.FAMILY_BASE_LEVEL_PARAM,level.Id),
                (db.BuiltInParameter.FAMILY_TOP_LEVEL_PARAM,top.Id),
                (db.BuiltInParameter.FAMILY_BASE_LEVEL_OFFSET_PARAM,metres_to_feet(start.z)-level.ProjectElevation),
                (db.BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM,metres_to_feet(end.z)-top.ProjectElevation))
        for key,value in values:
            parameter=e.get_Parameter(key)
            if parameter is None: raise ValueError('Selected column family lacks required level/offset parameter')
            current=parameter.AsElementId() if isinstance(value,db.ElementId) else parameter.AsDouble()
            same=current.Equals(value) if isinstance(value,db.ElementId) else abs(current-value)<1e-8
            if not same and (parameter.IsReadOnly or not parameter.Set(value)): raise ValueError('Column level/offset cannot be set')
        self.doc.Regenerate()
        loc=e.Location
        if not isinstance(loc,db.LocationPoint): raise ValueError('This increment requires a vertical point-based structural column family')
        if not same_rotation(loc.Rotation,rotation_deg):
            axis=self._curve(start,end)
            db.ElementTransformUtils.RotateElement(self.doc,e.Id,axis,math.radians(rotation_deg)-loc.Rotation)
        self.doc.Regenerate()
        self._verify_column(e,member,rotation_deg)
        return e
    def _verify_column(self,e,member,rotation_deg):
        db=self.db; loc=e.Location
        if not isinstance(loc,db.LocationPoint) or not same_rotation(loc.Rotation,rotation_deg): raise ValueError('Column rotation or placement mismatch')
        p=from_xyz(loc.Point)
        if math.hypot(p.x-member.start.x,p.y-member.start.y)>VERIFY_M: raise ValueError('Column XY readback mismatch')
        for level_param,offset_param,goal in ((db.BuiltInParameter.FAMILY_BASE_LEVEL_PARAM,db.BuiltInParameter.FAMILY_BASE_LEVEL_OFFSET_PARAM,member.start.z),
                (db.BuiltInParameter.FAMILY_TOP_LEVEL_PARAM,db.BuiltInParameter.FAMILY_TOP_LEVEL_OFFSET_PARAM,member.end.z)):
            level=self.doc.GetElement(e.get_Parameter(level_param).AsElementId())
            if level is None: raise ValueError('Column level readback missing')
            z=feet_to_metres(level.ProjectElevation+e.get_Parameter(offset_param).AsDouble())
            if abs(z-goal)>VERIFY_M: raise ValueError('Column elevation readback mismatch')
        # Check actual solids exist and requested elevations are within actual profile bounds.
        solids=self._physical_solids(e); lo=min(x[1][0][2] for x in solids); hi=max(x[1][1][2] for x in solids)
        if abs(lo-member.start.z)>.01 or abs(hi-member.end.z)>.01: raise ValueError('Column actual profile height differs by more than 10 mm')
    def _beam(self,member,symbol,level,rotation_deg):
        db=self.db
        instance=self.doc.Create.NewFamilyInstance(self._curve(member.start,member.end),symbol,level,db.Structure.StructuralType.Beam)
        if instance is None: raise RuntimeError('Native structural framing creation failed')
        rotation=instance.get_Parameter(db.BuiltInParameter.STRUCTURAL_BEND_DIR_ANGLE)
        if rotation is None: raise ValueError('Selected structural family does not expose a native section rotation parameter')
        if not same_rotation(rotation.AsDouble(),rotation_deg):
            if rotation.IsReadOnly or not rotation.Set(math.radians(rotation_deg)):
                raise ValueError('Requested section rotation cannot be applied to selected framing family')
        db.Structure.StructuralFramingUtils.DisallowJoinAtEnd(instance,0)
        db.Structure.StructuralFramingUtils.DisallowJoinAtEnd(instance,1)
        return instance
    def _verify_beam(self,element,member,rotation_deg):
        loc=element.Location
        if not isinstance(loc,self.db.LocationCurve) or not isinstance(loc.Curve,self.db.Line):
            raise RuntimeError('Created framing instance lacks the requested straight location curve')
        points=[from_xyz(loc.Curve.GetEndPoint(i)) for i in (0,1)]
        if not _same_points(points,[member.start,member.end]): raise RuntimeError('Native framing endpoints deviate from requested centerline')
        rotation=element.get_Parameter(self.db.BuiltInParameter.STRUCTURAL_BEND_DIR_ANGLE)
        if rotation is None or not same_rotation(rotation.AsDouble(),rotation_deg):
            raise RuntimeError('Native cross-section rotation readback mismatch')
    def _physical_solids(self,element):
        db=self.db; options=db.Options(); options.DetailLevel=db.ViewDetailLevel.Fine
        result=[]
        def walk(geometry,depth):
            if depth>8 or geometry is None: raise ValueError('Actual geometry unavailable or too deeply nested')
            for g in geometry:
                if isinstance(g,db.GeometryInstance):
                    walk(g.GetInstanceGeometry(),depth+1)
                elif isinstance(g,db.Mesh):
                    raise ValueError('Mesh-only or mixed mesh profile geometry cannot be verified')
                elif isinstance(g,db.Solid) and g.Volume>1e-12:
                    box=g.GetBoundingBox()
                    if box is None: raise ValueError('Actual solid extent unavailable')
                    t=box.Transform; lo=box.Min; hi=box.Max
                    vertices=[from_xyz(t.OfPoint(db.XYZ(x,y,z))).xyz()
                              for x in (lo.X,hi.X) for y in (lo.Y,hi.Y) for z in (lo.Z,hi.Z)]
                    result.append((g,bounds(vertices)))
        walk(element.get_Geometry(options),0)
        if not result: raise ValueError('No positive-volume native solids in selected roof or framing family')
        return result
    def _verify_contact(self,a,b):
        db=self.db
        def metrics(s): return s.Volume*(0.3048**3),s.SurfaceArea*(0.3048**2)
        def union(a,b):
            s=db.BooleanOperationsUtils.ExecuteBooleanOperation(a,b,db.BooleanOperationsType.Union)
            if s is None: raise RuntimeError('Native contact union unavailable')
            return metrics(s)
        return verify_face_contact(self._physical_solids(a),self._physical_solids(b),self._intersection_volume,union,metrics)
    def _verify_bearing(self,support,carried,template=None):
        # C15/C16 qualify only a horizontal top-to-bottom seat. General
        # inclined, notched and faceted seats need separate geometric rules.
        evidence=self._verify_contact(support,carried)
        db=self.db
        def seating_faces(member,up,seat_level=None):
            faces=[face for solid,_ in self._physical_solids(member) for face in solid.Faces]
            heights=[v.Z for face in faces for v in face.Triangulate().Vertices]
            if not heights: raise ValueError('Cannot locate the physical bearing envelope')
            level=(max(heights) if up else min(heights)) if seat_level is None else seat_level
            sign=1 if up else -1
            candidates=[f for f in faces if isinstance(f,db.PlanarFace)
                        and abs(f.FaceNormal.Z-sign)<1e-12
                        and abs(f.Origin.Z-level)<1e-7]
            return level,candidates
        bottom,lower=seating_faces(carried,False)
        # A shared column can present an upward ledge below its global top.
        top,upper=seating_faces(support,True,bottom if template=='C17' else None)
        if abs(top-bottom)>1e-7: raise ValueError('Supporting top and carried underside do not coincide')
        # Extrude trimmed face loops in the same direction (one internal foot).
        # Their intersection volume divided by common height is the seat area.
        def prism(face):
            return db.GeometryCreationUtilities.CreateExtrusionGeometry(face.GetEdgesAsCurveLoops(),db.XYZ.BasisZ,1.0)
        carried_prisms=[(prism(f),f.Origin.Z) for f in lower]
        largest=0.
        for face in upper:
            solid=prism(face)
            for other,elevation in carried_prisms:
                overlap=self._intersection_volume(solid,other)
                area=overlap/feet_to_metres(1.0-abs(face.Origin.Z-elevation))
                if math.isnan(area) or math.isinf(area) or area<0: raise ValueError('Invalid bearing area')
                largest=max(largest,area)
        if largest<=1e-6: raise ValueError('No positive-area horizontal bearing patch at supporting top')
        evidence.update(seat_elevation_m=feet_to_metres(top),seat_patch_m2=largest,seat_normal_z=1.)
        return evidence
    def _intersection_volume(self,a,b):
        db=self.db
        result=db.BooleanOperationsUtils.ExecuteBooleanOperation(a,b,db.BooleanOperationsType.Intersect)
        if result is None: raise RuntimeError('Native solid intersection returned no result')
        return result.Volume*(0.3048**3)
    def generate(self,plan,level,symbols,roof_type=None,material_id=None,source_id=None,panel_material_id=None,connection_type=None):
        self._authorize(); require_overhang_ack(plan); self._check_duplicate(plan.duplicate_keys)
        db=self.db
        source_ownership=None
        if plan.mode=='frames_existing':
            source=self.doc.GetElement(source_id) if source_id else None
            if source is None: raise ValueError('Existing roof source missing')
            if isinstance(source,db.DirectShape):
                actual,thickness,sid,cid=self.read_owned_roof(source)
                if actual.to_dict()!=plan.patches[0].to_dict() or abs(thickness-plan.thickness)>VERIFY_M:
                    raise ValueError('Owned roof changed after preview')
                source_ownership={'system_id':sid,'component_id':cid,'unique_id':source_id,'geometry_sha256':self._geometry_digest(source)}
            elif not isinstance(source,db.RoofBase):
                raise ValueError('Unsupported existing roof source')
        if level is None or not isinstance(level,db.Level) or not level.IsValidObject or not level.Document.Equals(self.doc):
            raise ValueError('Select a valid level from the active document')
        if plan.member_count:
            expected=set(('top','bottom','vertical','diagonal'))
            if plan.secondary_by_patch: expected.add('purlin')
            expected.update(m.member.role for ms in plan.supplemental_by_patch for m in ms)
            if plan.column_count: expected.add('column')
            if set(symbols)!=expected: raise ValueError('Select a family type for each framing role')
            for role,sym in symbols.items():
                category=db.BuiltInCategory.OST_StructuralColumns if role=='column' else db.BuiltInCategory.OST_StructuralFraming
                if not isinstance(sym,db.FamilySymbol) or not sym.IsValidObject or not sym.Document.Equals(self.doc) or sym.Category is None or not sym.Category.Id.Equals(db.ElementId(category)):
                    raise ValueError('Select a loaded family symbol matching the structural role')
        if plan.mode!='frames_existing' and plan.representation=='native_footprint':
            if not isinstance(roof_type,db.RoofType) or not roof_type.IsValidObject or not roof_type.Document.Equals(self.doc):
                raise ValueError('Select a native roof type')
        if plan.connection_joint is not None:
            if not isinstance(connection_type,db.Structure.StructuralConnectionHandlerType) or not connection_type.IsValidObject or not connection_type.Document.Equals(self.doc) or not connection_type.IsDetailed():
                raise ValueError('Select a loaded detailed structural connection type')
        elif connection_type is not None: raise ValueError('Connection type supplied without a selected joint')
        if material_id is None: material_id=db.ElementId.InvalidElementId
        if panel_material_id is None: panel_material_id=db.ElementId.InvalidElementId
        system='roof-'+uuid.uuid4().hex; operation=uuid.uuid4().hex; registry=ProjectRegistry(system)
        output=[]; beam_checks=[]; column_checks=[]; roof_keys={}; roof_elements={}; primary_members={}; auxiliary_members={}
        if plan.mode=='frames_existing': roof_elements[0]=source
        def write():
            self.schema=self._schema(True)
            for sym in symbols.values():
                if not sym.IsActive: sym.Activate()
            self.doc.Regenerate()
            for i,patch in enumerate(plan.patches):
                dependency=[]
                if plan.mode!='frames_existing':
                    key='geo-'+uuid.uuid4().hex
                    element=(self._native_roof(patch,plan.thickness,level,roof_type) if plan.representation=='native_footprint'
                             else self._geometric_roof(patch,plan.thickness,material_id,key,plan.assembly_layers))
                    cfg={'patch':patch.to_dict(),'representation':plan.representation,'vertical_thickness_m':plan.thickness,'element_unique_id':element.UniqueId}
                    if plan.representation=='geometric_solid':
                        cfg['geometry_sha256']=self._geometry_digest(element)
                        cfg['assembly_layers']=[l.to_dict() for l in plan.assembly_layers]
                    comp=Component(system,key,'M02',VERSION,operation,[],False,cfg); registry.add(comp)
                    self._tag(element,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                    output.append(element.Id); dependency=[key]; roof_keys[i]=key; roof_elements[i]=element
                if plan.mode=='roof': continue
                top_keys={}
                for frame_index,frame in enumerate(plan.frames_by_patch[i]):
                    top_keys[frame_index]=[]
                    for member_index,member in enumerate(frame.members):
                        key='tr-'+uuid.uuid4().hex
                        element=self._beam(member,symbols[member.role],level,plan.section_rotation_deg)
                        cfg=member.to_dict(); cfg.update(patch=i,frame=frame_index,source_unique_id=source_id,
                                                        symbol_unique_id=symbols[member.role].UniqueId)
                        comp=Component(system,key,'M05',VERSION,operation,dependency,False,cfg); registry.add(comp)
                        self._tag(element,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                        output.append(element.Id); beam_checks.append((element,member,i))
                        primary_members[i,frame_index,member_index]=(element,key)
                        if member.role=='top': top_keys[frame_index].append(key)
                if plan.secondary_by_patch:
                    for aux_index,entry in enumerate(plan.secondary_by_patch[i]):
                        member=entry.member; key='pu-'+uuid.uuid4().hex
                        element=self._beam(member,symbols['purlin'],level,plan.section_rotation_deg)
                        cfg=entry.to_dict(); cfg.update(patch=i,symbol_unique_id=symbols['purlin'].UniqueId)
                        deps=top_keys[entry.left_frame]+top_keys[entry.right_frame]
                        comp=Component(system,key,'M07',VERSION,operation,deps,False,cfg); registry.add(comp)
                        auxiliary_members[i,'secondary',aux_index]=(element,key)
                        self._tag(element,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                        output.append(element.Id); beam_checks.append((element,member,i))
                if plan.supplemental_by_patch:
                    for aux_index,entry in enumerate(plan.supplemental_by_patch[i]):
                        member=entry.member; key='supp-'+uuid.uuid4().hex
                        element=self._beam(member,symbols[member.role],level,plan.section_rotation_deg)
                        deps=set()
                        for fi,side,ni in entry.nodes:
                            frame=plan.frames_by_patch[i][fi]; point=getattr(frame,side)[ni]
                            deps.update(primary_members[i,fi,mi][1] for mi,m in enumerate(frame.members) if any(difference(v,point).magnitude()<=VERIFY_M for v in (m.start,m.end)))
                        if not deps: raise ValueError('Supplemental member has no actual primary dependencies')
                        cfg=entry.to_dict(); cfg.update(patch=i,symbol_unique_id=symbols[member.role].UniqueId)
                        comp=Component(system,key,'M09' if member.role=='edge_tie' else 'M08',VERSION,operation,sorted(deps),False,cfg); registry.add(comp)
                        auxiliary_members[i,'supplemental',aux_index]=(element,key)
                        self._tag(element,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                        output.append(element.Id); beam_checks.append((element,member,i))
                if plan.columns_by_patch:
                    for aux_index,entry in enumerate(plan.columns_by_patch[i]):
                        member=entry.member; key='column-'+uuid.uuid4().hex
                        element=self._column(member,symbols['column'],level,plan.section_rotation_deg)
                        # Column is explicitly generated at a bearing node; no inferred load transfer.
                        cfg=entry.to_dict(); cfg.update(patch=i,symbol_unique_id=symbols['column'].UniqueId,bearing_verified=False)
                        comp=Component(system,key,'M10',VERSION,operation,dependency,False,cfg); registry.add(comp)
                        auxiliary_members[i,'column',aux_index]=(element,key)
                        self._tag(element,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                        output.append(element.Id); column_checks.append((element,member,i))
            for panel in plan.panels:
                key='env-'+uuid.uuid4().hex
                element=self._clerestory(panel,panel_material_id,key)
                comp=Component(system,key,'M13',VERSION,operation,[roof_keys[panel.lower_patch],roof_keys[panel.upper_patch]],False,panel.to_dict())
                registry.add(comp); self._tag(element,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                output.append(element.Id)
            self.doc.Regenerate()
            connection_evidence=None
            # X bracing may have crossing centerlines. Native solids must not
            # interpenetrate away from intentionally shared joint endpoints.
            braces=[(e,m) for e,m,i in beam_checks if m.role in ('roof_brace','vertical_brace','bottom_brace')]
            brace_solids=dict((str(e.Id),self._physical_solids(e)) for e,m in braces)
            for i,(e,m) in enumerate(braces):
                for f,n in braces[:i]:
                    if any(difference(a,b).magnitude()<=VERIFY_M for a in (m.start,m.end) for b in (n.start,n.end)): continue
                    verify_no_interpenetration(brace_solids[str(e.Id)],brace_solids[str(f.Id)],self._intersection_volume)
            if plan.connection_joint is not None:
                pi,fi,ni=plan.connection_joint
                joint=template_members(plan,plan.connection_joint,plan.connection_template)
                connected=[primary_members[pi,fi,m] if group=='primary' else auxiliary_members[pi,group,m] for group,m in joint['members']]
                contact=None
                if joint['requires_native_contact']:
                    contact=self._verify_contact(connected[0][0],connected[1][0])
                native_ids=self.List[db.ElementId]()
                for element,key in connected: native_ids.Add(element.Id)
                handler=db.Structure.StructuralConnectionHandler.Create(self.doc,native_ids,connection_type.Id)
                if handler is None: raise RuntimeError('Native detailed connection creation failed')
                self.doc.Regenerate()
                if not handler.GetTypeId().Equals(connection_type.Id): raise ValueError('Native connection type was changed')
                verify_connected_ids([str(e.Id) for e,k in connected],[str(i) for i in handler.GetConnectedElementIds()],bool(handler.IsDetailed()),len(list(handler.GetSubelements())))
                key='joint-'+uuid.uuid4().hex
                connection_evidence={'template':joint['template'],'template_version':joint['version'],'selection':list(plan.connection_joint),
                                     'point_m':joint['point'],'connected_element_unique_ids':[e.UniqueId for e,k in connected],
                                     'type_unique_id':connection_type.UniqueId,'native_detailed':True,
                                     'subelements':len(list(handler.GetSubelements())),'pre_connection_contact':contact,'purlin_rise_m':joint['purlin_rise_m'],'engineering_verified':False}
                comp=Component(system,key,'M11',VERSION,operation,[k for e,k in connected],False,connection_evidence); registry.add(comp)
                self._tag(handler,{'schema':1,'kind':'component','component':json.loads(json.dumps(comp.to_dict()))})
                output.append(handler.Id)
            physical={'checked_member_count':0,'solid_boolean_checks':0,'minimum_profile_z_m':None,
                      'section_rotation_deg':plan.section_rotation_deg,'bearing_verified':False,
                      'connections_verified':False,'structural_capacity_verified':False}
            if beam_checks:
                roof_solids=dict((i,self._physical_solids(e)) for i,e in roof_elements.items())
                for e,m,i in beam_checks:
                    self._verify_beam(e,m,plan.section_rotation_deg)
                    # Compare actual material solids against all new roof patches,
                    # including adjacent roofs at stepped clerestories.
                    result=check_profile(self._physical_solids(e),[s for group in roof_solids.values() for s in group],
                                         plan.physical_min_z,self._intersection_volume)
                    physical['checked_member_count']+=1
                    physical['solid_boolean_checks']+=result['boolean_checks']
                    low=physical['minimum_profile_z_m']
                    physical['minimum_profile_z_m']=result['min_z_m'] if low is None else min(low,result['min_z_m'])
                if physical['checked_member_count']!=plan.member_count: raise RuntimeError('Physical verification member count mismatch')
            for e,m,i in column_checks:
                self._verify_column(e,m,plan.section_rotation_deg)
                check_profile(self._physical_solids(e),self._physical_solids(roof_elements[i]),None,self._intersection_volume)
            if len(column_checks)!=plan.column_count: raise RuntimeError('Column verification count mismatch')
            if len(output)!=plan.member_count+plan.column_count+len(plan.panels)+(0 if plan.mode=='frames_existing' else len(plan.patches))+(1 if connection_evidence else 0):
                raise RuntimeError('Created element count mismatch')
            if any(self.doc.GetElement(i) is None for i in output): raise RuntimeError('Created element missing before commit')
            storage=self.DataStorage.Create(self.doc)
            meta={'schema':1,'kind':'system','duplicate_keys':list(plan.duplicate_keys),'plan':plan.to_dict(),
                  'source_unique_id':source_id,'source_ownership':source_ownership,'physical_profile_verification':physical,'native_connection_evidence':connection_evidence,'registry':json.loads(json.dumps(registry.to_dict())),
                  'elements':[self.doc.GetElement(i).UniqueId for i in output],
                  'element_fingerprints':dict((self.doc.GetElement(i).UniqueId,self._try_fingerprint(self.doc.GetElement(i))) for i in output)}
            self._tag(storage,meta)
            return tuple(output)
        ids=create_with_transaction(self.adapter,write)
        if any(self.doc.GetElement(i) is None for i in ids): raise RuntimeError('Post-commit element verification failed; review model before further operations')
        return ids
