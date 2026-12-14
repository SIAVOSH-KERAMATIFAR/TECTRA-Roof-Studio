"""Public C05 entry points with an in-memory document, collector and transaction."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from tectra_roof.adapters.architectural_writer import RevitWriter


class Id(str):
    def Equals(self, other):
        return self==other


Id.InvalidElementId=Id('-1')


class Part:
    def __init__(self, uid, category, lo, hi, doc):
        self.UniqueId=uid
        self.Id=Id(uid)
        self.Category=NS(Id=Id(category),CategoryType='model')
        self.Document=doc
        self.IsValidObject=True
        self.ViewSpecific=self.Pinned=False
        self.GroupId=Id.InvalidElementId
        self.box=lo,hi
        self.tag=None

    def GetMaterialIds(self, painted):
        return [Id('steel')]

    def GetEntitySchemaGuids(self):
        return []

    def GetDependentElements(self, element_filter):
        return []


class PlateGeneration(unittest.TestCase):
    def setUp(self):
        doc=NS()
        doc.Equals=lambda other:other is doc
        w=object.__new__(RevitWriter)
        self.w=w
        w.doc=doc
        self.col=Part('c','column',(-.1,-.1,.02),(.1,.1,3.),doc)
        self.foundation=Part('f','foundation',(-1,-1,-1),(1,1,0),doc)
        self.pattern=Part('p','plate',(2,2,0),(2.4,2.4,.02),doc)
        self.parts={e.Id:e for e in (self.col,self.foundation,self.pattern)}
        self.stores=[]
        self.site=[]
        self.copies=0
        self.failed_seat=False
        self.change_support=False
        self.extra_copy=False
        self.schema=True
        class Collector:
            def __init__(collector, doc): pass
            def OfClass(collector, cls): return self.stores
            def WherePasses(collector, f): return collector
            def WhereElementIsNotElementType(collector): return self.site
        def copy(doc, pattern, delta):
            self.copies+=1
            lo,hi=self.pattern.box
            p=Part('new','plate',tuple(a+b for a,b in zip(lo,delta)),tuple(a+b for a,b in zip(hi,delta)),doc)
            self.parts[p.Id]=p
            self.site.append(p)
            return [p.Id,Id('extra')] if self.extra_copy else [p.Id]
        def store(doc):
            s=NS(tag=None)
            self.stores.append(s)
            return s
        w.DataStorage=NS(Create=store)
        w.db=NS(ElementId=Id,FilteredElementCollector=Collector,CategoryType=NS(Model='model'),
                BuiltInCategory=NS(OST_StructuralColumns='column',OST_StructuralFoundation='foundation',OST_StructConnectionPlates='plate'),
                Outline=lambda *args:args,BoundingBoxIntersectsFilter=lambda *args:args,ElementTransformUtils=NS(CopyElement=copy))
        doc.GetElement=self.parts.get
        doc.Regenerate=lambda:setattr(self.foundation,'changed',self.change_support)
        w.xyz=lambda pt:pt.xyz()
        w._plate_extent=lambda part,rectangular=False:part.box
        w._authorize=lambda:None
        w._schema=lambda:True
        w._read=lambda p,schema:p.tag
        w._tag=lambda p,tag:setattr(p,'tag',tag)
        w._verified_system=lambda p:(None,self.stores[-1].tag if self.stores else {})
        w._independent_source=lambda c,s:{'uid':c.UniqueId,'role':'column','module_id':'M10','system_id':'column-owner'}
        w._fingerprint=lambda e:'b'*64 if getattr(e,'changed',False) else 'a'*64
        def bearing(s,c):
            if self.failed_seat: raise ValueError('injected seat failure')
            return dict(seat_patch_m2=.16 if s is self.foundation else .04)
        w._verify_bearing=bearing
        w.adapter=Mock()
        w.adapter.operation_history.return_value=[dict(outcome='success',host_status='Committed')]
        w.adapter.recovery_status.return_value=False
        self.args=self.col,self.foundation,self.pattern

    def generate(self):
        preview=self.w.preview_base_plate(*self.args)
        return self.w.generate_base_plate(*(self.args+(preview,)))

    def test_create_readback_and_repeat(self):
        self.assertEqual('new',self.generate())
        self.assertEqual('new',self.generate())
        self.assertEqual(self.copies,1)
        self.assertEqual(self.stores[0].tag['source_ownership']['system_id'],'column-owner')
        self.assertEqual(self.parts['new'].tag['component']['configuration']['foundation_uid'],'f')
        self.w.adapter.transaction.return_value.commit.assert_called_once()

    def test_compatible_unowned_plate_is_preserved(self):
        self.site.append(Part('existing','plate',(-.2,-.2,0),(.2,.2,.02),self.w.doc))
        self.assertEqual('existing',self.generate())
        self.assertEqual(self.copies,0)
        self.assertIsNone(self.site[0].tag)

    def test_insufficient_gap(self):
        self.col.box=((-0.1,-0.1,0.01),(.1,.1,3))
        with self.assertRaisesRegex(ValueError,'gap'): self.generate()
        self.assertEqual(self.copies,0)

    def test_final_seat_failure(self):
        self.failed_seat=True
        with self.assertRaisesRegex(ValueError,'seat'): self.generate()
        self.w.adapter.transaction.return_value.rollback.assert_called_once()
        self.w.adapter.transaction.return_value.commit.assert_not_called()

    def test_source_changed_after_regeneration(self):
        self.change_support=True
        with self.assertRaisesRegex(ValueError,'changed'): self.generate()
        self.w.adapter.transaction.return_value.rollback.assert_called_once()

    def test_copy_returned_multiple_ids(self):
        self.extra_copy=True
        with self.assertRaisesRegex(ValueError,'exactly one'): self.generate()
        self.w.adapter.transaction.return_value.rollback.assert_called_once()
