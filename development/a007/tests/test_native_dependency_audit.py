"""Offline public writer entry points with in-memory Revit API doubles."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from tectra_roof.adapters.architectural_writer import RevitWriter
from tectra_roof.modules.independent_beams import BeamInput
from tectra_roof.contracts.project import Component, ProjectRegistry


class Id(str):
    def Equals(self, other):
        return self == other


class Element:
    def __init__(self, uid):
        self.UniqueId = uid
        self.Id = Id(uid)
        self.IsValidObject = True


class Handler(Element):
    def GetConnectedElementIds(self):
        return self.connected

    def IsDetailed(self):
        return True

    def GetSubelements(self):
        return ['detail']


class Collector:
    def __init__(self, doc):
        self.doc = doc

    def OfClass(self, cls):
        if cls is Handler:
            return [e for e in self.doc.native if isinstance(e,Handler)]
        return self.doc.stores

    def WherePasses(self, filter_):
        return self

    def WhereElementIsNotElementType(self):
        return self.doc.tagged


class DependencyAudit(unittest.TestCase):
    def setUp(self):
        self.elements = {}
        doc = NS(stores=[], tagged=[], native=[], GetElement=self.elements.get)
        self.w = object.__new__(RevitWriter)
        self.w.doc = doc
        self.w.db = NS(FilteredElementCollector=Collector, Structure=NS(StructuralConnectionHandler=Handler))
        self.w.DataStorage = object
        self.w.ExtensibleStorageFilter = lambda guid: guid
        self.w.guid = 'guid'
        self.w._authorize = lambda: None
        self.w._schema = lambda: True
        self.w._read = lambda e, schema: e.tag
        self.w._try_fingerprint = lambda e: 'a'*64
        self.w.adapter = Mock()
        self.sources = {}
        self.w._independent_source = lambda e, schema: self.sources[e.UniqueId]
        for uid,role,module in [('beam','primary_beam','M06'),('column','column','M10'),('other','primary_beam','M06')]:
            member = Element(uid)
            self.system(member,module,{'role':role,'symbol_unique_id':'symbol'},'independent_beams')
            self.sources[uid] = dict(uid=uid,system_id=uid,component_id='member',module_id=module,role=role,fingerprint='a'*64)
        rows = [self.sources['column'],self.sources['beam']]
        self.handler = Handler('handler')
        self.handler.connected = ['column','beam']
        self.record = self.system(self.handler,'M11',dict(role='independent_connection',template='C15',sources=rows),'independent_connection')
        self.record.update(connection_template='C15',connection_sources=rows)

    def system(self, member, module, cfg, mode):
        uid = member.UniqueId
        comp = Component(uid,'member',module,'0.3.0','op',[],False,cfg)
        reg = ProjectRegistry(uid)
        reg.add(comp)
        member.tag = dict(schema=1,kind='component',component=comp.to_dict())
        self.elements[uid] = member
        self.w.doc.tagged.append(member)
        self.w.doc.native.append(member)
        store = Element('store-'+uid)
        store.tag = dict(schema=1,kind='system',registry=reg.to_dict(),elements=[uid],element_fingerprints={uid:'a'*64},plan=dict(mode=mode))
        self.w.doc.stores.append(store)
        return store.tag

    def blocked(self):
        beam = self.elements['beam']
        for fn,args in [(self.w.delete_system,(beam,)),(self.w.edit_independent_beams,(beam,[]))]:
            with self.assertRaises(ValueError):
                fn(*args)
        self.assertEqual(self.w.adapter.mock_calls, [])
        self.assertEqual(self.handler.connected, ['column','beam'])

    def test_healthy_dependency(self):
        self.blocked()
        self.assertFalse(self.w._system_audit(self.elements['other'])[-1])

    def test_unrelated_public_edit_commits(self):
        w=self.w
        member=self.elements['other']
        w.db.LocationCurve=type('LocationCurve',(),{})
        member.Location=w.db.LocationCurve()
        member.Pinned=False
        w.db.BuiltInParameter=NS(STRUCTURAL_BEND_DIR_ANGLE=1)
        member.get_Parameter=lambda key:NS(AsDouble=lambda:0.)
        w._curve=lambda a,b:(a,b)
        w._check_existing_beams=Mock()
        w._verify_beam=Mock()
        w._physical_solids=Mock()
        w._tag=lambda e,tag:setattr(e,'tag',tag)
        w._fingerprint=lambda e:'a'*64
        w.doc.Regenerate=Mock()
        w.adapter.operation_history.return_value=[dict(outcome='success',host_status='Committed')]
        w.adapter.recovery_status.return_value=False
        entry=BeamInput('primary_beam',(0,0,0),(4,0,0),'symbol',0.)
        self.assertEqual(1,w.edit_independent_beams(member,[entry]))
        self.assertEqual(member.Location.Curve,(entry.member.start,entry.member.end))
        self.assertEqual(self.handler.connected,['column','beam'])
        w.adapter.transaction.return_value.commit.assert_called_once()

    def test_post_creation_bearing_failure_rolls_back(self):
        w=self.w
        type_obj=Mock()
        w.db.Structure.StructuralConnectionHandlerType=type(type_obj)
        handler=Mock()
        handler.GetConnectedElementIds.return_value=['column','beam']
        handler.GetSubelements.return_value=['detail']
        w.db.Structure.StructuralConnectionHandler=Mock()
        w.db.Structure.StructuralConnectionHandler.Create.return_value=handler
        w.db.FilteredElementCollector=lambda doc:NS(OfClass=lambda cls:[])
        w.db.ElementId=Id
        class NativeList(list):
            Add=list.append
        w.List={Id:NativeList}
        w.doc.Regenerate=Mock()
        rows=self.record['connection_sources']
        w.preview_independent_connection=lambda *args:(rows,{})
        w._verify_bearing=Mock(side_effect=ValueError('regenerated seat missing'))
        with self.assertRaisesRegex(ValueError,'regenerated seat missing'):
            w.create_independent_connection('C15',self.elements['column'],self.elements['beam'],type_obj,rows)
        w.doc.Regenerate.assert_called_once()
        w.adapter.transaction.return_value.rollback.assert_called_once()
        w.adapter.transaction.return_value.commit.assert_not_called()

    def test_shared_column_preview_and_deletion(self):
        w=self.w
        col=self.elements['column']
        other=self.elements['other']
        w._verify_bearing=Mock(return_value={'seat_patch_m2':0.01})
        rows,_=w.preview_independent_connection('C17',other,col)
        self.assertEqual([r['uid'] for r in rows],['column','other'])
        w._verify_bearing.assert_called_once_with(col,other,'C17')
        with self.assertRaises(ValueError):
            w.preview_independent_connection('C17',self.elements['beam'],col)
        shared=Handler('shared')
        shared.connected=['column','other']
        record=self.system(shared,'M11',dict(role='independent_connection',template='C17',sources=rows),'independent_connection')
        record.update(connection_template='C17',connection_sources=rows)
        with self.assertRaises(ValueError):
            w.delete_system(col)
        class NativeList(list):
            Add=list.append
        w.db.ElementId=Id
        w.List={Id:NativeList}
        w.doc.Regenerate=Mock()
        def delete(ids):
            self.assertEqual(set(ids),{'shared','store-shared'})
            w.doc.tagged.remove(shared)
            w.doc.native.remove(shared)
            del self.elements['shared']
            w.doc.stores[:]=[store for store in w.doc.stores if store.Id not in ids]
            return ids
        w.doc.Delete=delete
        w.adapter.operation_history.return_value=[dict(outcome='success',host_status='Committed')]
        w.adapter.recovery_status.return_value=False
        self.assertEqual(w.delete_system(shared),1)
        self.assertIs(self.elements['column'],col)
        self.assertEqual(w._system_audit(col)[-1],['store-handler'])
        self.assertEqual(self.handler.connected,['column','beam'])

    def test_swapped_valid_uid(self):
        self.record['connection_sources'] = [self.sources['column'], self.sources['other']]
        self.blocked()

    def test_incomplete_storage(self):
        del self.record['connection_sources']
        self.blocked()

    def test_missing_handler(self):
        self.w.doc.tagged.remove(self.handler)
        self.blocked()

    def test_live_handler_without_tag_or_storage(self):
        self.w.doc.tagged.remove(self.handler)
        self.w.doc.stores.pop()
        self.blocked()

    def test_native_ids_disagree(self):
        self.handler.connected = ['column','other']
        with self.assertRaises(ValueError):
            self.w.delete_system(self.elements['beam'])
        with self.assertRaises(ValueError):
            self.w.edit_independent_beams(self.elements['beam'],[])
        self.assertEqual(self.w.adapter.mock_calls, [])


class SeatFace:
    def __init__(self, z, normal, footprint):
        self.Origin = NS(Z=z)
        self.FaceNormal = NS(Z=normal)
        self.footprint = footprint

    def Triangulate(self):
        return NS(Vertices=[self.Origin])

    def GetEdgesAsCurveLoops(self):
        return self.footprint


class BearingInterface(unittest.TestCase):
    def seat(self, top, bottom, normal=-1, shifted=False):
        writer = object.__new__(RevitWriter)
        writer._verify_contact = lambda a,b: {'contact_area_m2':0.09}
        writer.db = NS(PlanarFace=SeatFace,XYZ=NS(BasisZ=1),
                       GeometryCreationUtilities=NS(CreateExtrusionGeometry=lambda loops,axis,height:loops))
        support = NS(Faces=[SeatFace(top,1,(0,1)),SeatFace(top-1,-1,(0,1))])
        carried = NS(Faces=[SeatFace(bottom,normal,(1,2) if shifted else (0,1)),SeatFace(bottom+1,1,(0,1))])
        writer._physical_solids = lambda member:[(member,None)]
        writer._intersection_volume = lambda a,b:max(0,min(a[1],b[1])-max(a[0],b[0]))*0.3048**3
        return writer._verify_bearing(support,carried)

    def test_horizontal_seat(self):
        self.assertAlmostEqual(self.seat(1,1)['seat_patch_m2'],0.3048**2)

    def test_side_only(self):
        self.assertRaises(ValueError,self.seat,1,1,-1,True)

    def test_gap_and_penetration(self):
        for bottom in [1.01,0.99]:
            self.assertRaises(ValueError,self.seat,1,bottom)

    def test_rotated_underside(self):
        self.assertRaises(ValueError,self.seat,1,1,-0.85)
