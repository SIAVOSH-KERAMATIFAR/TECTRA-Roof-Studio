import unittest
from tectra_roof.modules.independent_connections import validate_sources, referenced_system, verify_sources_unchanged, validate_connection_record

def row(uid,role,system='one',module='M06'):
    return dict(uid=uid,system_id=system,component_id='component-'+uid,module_id=module,role=role,fingerprint='a'*64)
class IndependentConnectionTests(unittest.TestCase):
    def setUp(self):
        self.beam=row('beam','primary_beam')
        self.column=row('col','column','two','M10')
        self.transfer=row('transfer','transfer_beam','three')
    def test_c15_support_first(self):
        self.assertEqual(validate_sources('C15',[self.beam,self.column]),[self.column,self.beam])
    def test_c16_support_first(self):
        self.assertEqual(validate_sources('C16',[self.transfer,self.beam]),[self.beam,self.transfer])
        self.assertEqual(validate_sources('C16',[self.transfer,self.column]),[self.column,self.transfer])
    def test_reject_wrong_roles_and_duplicate(self):
        for template,pair in [('C15',[self.beam,self.transfer]),('C16',[self.beam,self.column]),('C15',[self.beam,self.beam]),('C17',[self.beam,self.transfer])]:
            self.assertRaises(ValueError,validate_sources,template,pair)
    def test_refuse_foreign_role_module(self):
        bad=dict(self.column,module_id='M06')
        self.assertRaises(ValueError,validate_sources,'C15',[self.beam,bad])
    def test_missing_fingerprint_refused(self):
        bad=dict(self.beam,fingerprint='')
        self.assertRaises(ValueError,validate_sources,'C15',[bad,self.column])
    def test_cross_system_references_block_updates(self):
        data={'connection_template':'C15','connection_sources':[self.beam,self.column]}
        self.assertTrue(referenced_system(data,'one',[]))
        self.assertTrue(referenced_system(data,'two',[]))
        self.assertTrue(referenced_system(data,'three',['beam']))
        self.assertFalse(referenced_system(data,'three',[]))
        self.assertFalse(referenced_system({},'one',[]))
        self.assertRaises(ValueError,referenced_system,{'connection_sources':[]},'one',[])
    def test_mutated_source_rejected(self):
        rows=[self.column,self.beam]
        self.assertTrue(verify_sources_unchanged(rows,list(reversed(rows)),'C15'))
        for change in (dict(fingerprint='b'*64),dict(system_id='foreign'),dict(component_id='changed')):
            self.assertRaises(ValueError,verify_sources_unchanged,rows,[self.column,dict(self.beam,**change)],'C15')
    def test_dependency_inventory_missing_fails_closed(self):
        for record in ({'plan':{'mode':'independent_connection'}},{'connection_template':'C15'}):
            self.assertRaises(ValueError,referenced_system,record,'one',[])
    def test_storage_and_component_agree(self):
        rows=[self.column,self.beam]
        record={'plan':{'mode':'independent_connection'},'connection_template':'C15','connection_sources':rows}
        cfg={'role':'independent_connection','template':'C15','sources':rows}
        self.assertTrue(validate_connection_record(record,cfg))
        for changed in (dict(cfg,template='C16'),dict(cfg,sources=[self.column,dict(self.beam,fingerprint='b'*64)]),dict(cfg,role='beam')):
            self.assertRaises(ValueError,validate_connection_record,record,changed)
