"""Exercise the public writer against an in-memory document and view API."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from tectra_roof.adapters.architectural_writer import RevitWriter
from tectra_roof.contracts.project import Component


class Id(str):
    def Equals(self, other):
        return self==other


class DetailTests(unittest.TestCase):
    def setUp(self):
        self.items={}
        self.views=[]
        self.draws=0
        self.related=NS(Name='Existing section',UniqueId='unrelated',tag=None)
        self.views.append(self.related)
        doc=NS(GetElement=self.items.get,Regenerate=Mock(),Equals=lambda x:x is doc,
               GetDefaultElementTypeId=lambda group:'note-style')
        self.plate=NS(UniqueId='plate',Id=Id('plate'),IsValidObject=True,Document=doc,Category=NS(Id=Id('steel')))
        c=NS(UniqueId='col')
        f=NS(UniqueId='foundation')
        self.items.update(plate=self.plate,col=c,foundation=f)
        owner=dict(uid='col',system_id='column')
        self.plate.tag=dict(component=Component('base','plate','M11','0.3.0','op',[],False,
            dict(role='base_plate',column_uid='col',foundation_uid='foundation',dimensions_m=[.4,.25,.02],elevation_m=2.)).to_dict())
        record=dict(elements=['plate'],plan=dict(mode='column_base'),source_unique_id='foundation',source_ownership=owner)
        w=object.__new__(RevitWriter)
        self.w=w
        w.doc=doc
        w._authorize=Mock()
        w._schema=lambda:True
        w._verified_system=lambda e:(NS(UniqueId='registry'),record)
        w._independent_source=lambda *args:owner
        w._fingerprint=lambda e:getattr(e,'digest','original')
        w._plate_extent=lambda *args:((0.,0.,2.),(.4,.25,2.02))
        w._read=lambda e,s:e.tag
        w._tag=lambda e,data:setattr(e,'tag',data)
        w.xyz=lambda point:NS(X=point.x,Y=point.y,Z=point.z)
        class Collector:
            def __init__(collector,doc,vid=None): pass
            def OfClass(collector,kind):
                return [NS(ViewFamily='detail',Id='type')] if kind=='family' else self.views
            def OfCategory(collector,cat): return collector
            def WhereElementIsNotElementType(collector): return [self.plate]
        def draw(doc,typ,box):
            self.draws+=1
            uid='detail-'+str(self.draws)
            view=NS(UniqueId=uid,Id=Id(uid),tag=None,IsTemplate=False,CropBox=box,CropBoxActive=True)
            self.items[uid]=view
            self.views.append(view)
            return view
        def note(doc,vid,anchor,text,style):
            uid='note-'+str(vid)
            n=NS(OwnerViewId=vid,UniqueId=uid,Text=text,Coord=anchor)
            self.items[uid]=n
            return n
        def axis(x,y,z):
            return NS(X=x,Y=y,Z=z,Negate=lambda:NS(X=-x,Y=-y,Z=-z))
        w.db=NS(ElementId=Id,BuiltInCategory=NS(OST_StructConnectionPlates='steel'),
                ViewSection=NS(CreateDetail=draw),ViewFamilyType='family',ViewFamily=NS(Detail='detail'),
                Transform=NS(Identity=NS()),BoundingBoxXYZ=NS,XYZ=NS(BasisX=axis(1,0,0),BasisY=axis(0,1,0),BasisZ=axis(0,0,1)),
                TextNote=NS(Create=note),ElementTypeGroup=NS(TextNoteType='style'),FilteredElementCollector=Collector)
        w.adapter=Mock()
        w.adapter.operation_history.return_value=[dict(outcome='success',host_status='Committed')]
        w.adapter.recovery_status.return_value=False

    def test_model_measurements_and_reuse_at_both_scales(self):
        for scale in (5,10):
            vid=self.w.create_base_detail(self.plate,scale)
            self.assertEqual(vid,self.w.create_base_detail(self.plate,scale))
            tag=self.items[vid].tag
            self.assertEqual(tag['source']['plate_uid'],'plate')
            self.assertEqual(self.items[tag['note_uid']].Text.splitlines(),
                ['C05 base plate','Width 400.000 mm','Length 250.000 mm','Thickness 20.000 mm','Bottom elevation 2.000000 m'])
        self.assertEqual(self.draws,2)
        self.assertEqual(self.related.Name,'Existing section')
        self.assertEqual(self.w.adapter.transaction.return_value.commit.call_count,2)

    def test_missing_and_changed_plate(self):
        self.assertRaisesRegex(ValueError,'missing',self.w.create_base_detail,None,5)
        self.w._plate_extent=lambda *args:((0,0,2),(.5,.25,2.02))
        self.assertRaisesRegex(ValueError,'changed',self.w.create_base_detail,self.plate,5)
        self.assertEqual(self.draws,0)

    def test_stale_annotation(self):
        vid=self.w.create_base_detail(self.plate,10)
        self.items[self.items[vid].tag['note_uid']].Text='Edited'
        self.assertRaisesRegex(ValueError,'stale',self.w.create_base_detail,self.plate,10)
        self.assertEqual(self.draws,1)

    def test_cropped_or_copied_detail_rejected(self):
        vid=self.w.create_base_detail(self.plate,5)
        view=self.items[vid]
        view.CropBoxActive=False
        self.assertRaisesRegex(ValueError,'stale',self.w.create_base_detail,self.plate,5)
        view.CropBoxActive=True
        self.views.append(NS(UniqueId='copy',Name='Copied detail',tag=dict(view.tag)))
        self.assertRaisesRegex(ValueError,'duplicate',self.w.create_base_detail,self.plate,5)
        self.assertEqual(self.draws,1)
        self.assertIsNone(self.related.tag)

    def test_changed_source_during_transaction(self):
        self.w.doc.Regenerate=lambda:setattr(self.items['foundation'],'digest','changed')
        self.assertRaisesRegex(ValueError,'changed',self.w.create_base_detail,self.plate,5)
        self.w.adapter.transaction.return_value.rollback.assert_called_once()
        self.w.adapter.transaction.return_value.commit.assert_not_called()
        self.assertIsNone(self.related.tag)
