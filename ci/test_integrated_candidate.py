"""Run all available migrated offline regressions against the real candidate."""
import os
import json
import re
import sys
import unittest
from pathlib import Path
root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root/'TECTRA_RoofStudio.extension/lib'))
# Historical core and UI contracts are unchanged except explicitly disclosed version.
# The separate native fixture job executes PowerShell tests without skipping.
suite=unittest.TestSuite()
# Restored historical behavioral/source contracts run against integrated bytes.
# Two native wrappers are executed explicitly by the Windows fixture workflow,
# not counted as offline tests; no other historical test is omitted here.
sys.path.insert(0,str(root/'tests'))
native_wrappers={
    'test_phase01_rc04.RC04Contracts.test_native_process_runner',
    'test_phase01_rc04_c02.NativeIntegrationContracts.test_actual_native_gate'}
def flatten(tests):
    for test in tests:
        if isinstance(test,unittest.TestSuite):
            for child in flatten(test): yield child
        else: yield test
# Original checkpoint03 EndToEndReleaseVerification fixtures assert the historic
# package's exact 0.2.6 manifest, ledger and approval, not the A008 overlay.
# They are executed against the original archive separately, never counted here.
historical_metadata_class='test_checkpoint03.EndToEndReleaseVerification.'
# These assertions depend on private historical ZIPs or original runtime evidence.
# Executed without alteration against the original archive; never counted here.
historical_archive_cases={
    'test_phase01_payload.PayloadTests.test_approved_core_and_tests',
    'test_phase01_rc03.RC03Contracts.test_prior_runtime_evidence_is_separate',
    'test_phase01_rc03.RC03Contracts.test_prior_python_tests_and_original_fixture_preserved',
}

for module in ('test_core','test_checkpoint02','test_checkpoint03','test_rc02_authorization','test_phase01','test_phase01_rc01','test_phase01_rc04','test_phase01_rc04_c02','test_phase01_c02','test_phase01_payload','test_phase01_rc02','test_phase01_rc03'):
    for test in flatten(unittest.defaultTestLoader.loadTestsFromModule(__import__(module))):
        if test.id() in native_wrappers: print('Native wrapper executed by separate Windows suite:',test.id())
        elif test.id().startswith(historical_metadata_class) or test.id() in historical_archive_cases: print('Historical package-specific regression, baseline archive only:',test.id())
        else: suite.addTest(test)
suite.addTests(unittest.defaultTestLoader.discover(str(root/'tests/a007'),pattern='test_*.py'))
class IntegratedContracts(unittest.TestCase):
    def test_five_ribbon_commands_and_bootstrap(self):
        panel=root/'TECTRA_RoofStudio.extension/TECTRA Roof Studio.tab/Roof Studio.panel'
        buttons={p.name for p in panel.glob('*.pushbutton')}
        self.assertEqual(buttons,{name+'.pushbutton' for name in ('Open Roof Studio','System Manager','Run Diagnostics','Settings','Roof and Trusses')})
        for button in buttons:
            script=(panel/button/'script.py').read_text(encoding='utf-8-sig')
            self.assertIn('__cleanengine__ = True',script)
            self.assertLess(script.index('File.Open'),script.index('message=run('))
            self.assertIn('lock.Dispose()',script)
            self.assertIn('version mismatch',script)
    def test_installer_diagnostics_preserved(self):
        from tectra_roof.ui.errors import _safe_installer_failure
        pairs=[["Expected tree identity invalid","TREE_IDENTITY_INVALID"],["Verified tree identity changed","TREE_IDENTITY_CHANGED"],["Recovery move identity changed","RECOVERY_MOVE_IDENTITY_CHANGED"],["Backup destination occupied unexpectedly","BACKUP_DESTINATION_OCCUPIED"],["Unresolved TECTRA model operation; independent recovery review required","MODEL_OPERATION_UNRESOLVED"]]
        for reason,error_id in pairs:
            self.assertEqual(_safe_installer_failure({'reason':reason,'error_id':error_id}),{'reason':reason,'error_id':error_id})
        self.assertIsNone(_safe_installer_failure({'reason':'private arbitrary text'}))
    def test_review_metadata(self):
        data=json.loads((root/'releases/RELEASE_MANIFEST.json').read_text(encoding='utf-8-sig'))
        self.assertFalse(data['installation_authorized'])
        self.assertTrue((root/data['report']).is_file())
        evidence=json.loads((root/data['test_results']).read_text(encoding='utf-8-sig'))
        self.assertEqual(evidence['source_commit'],data['source_commit'])
        self.assertEqual(evidence['native_revit'],'not_tested')
suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(IntegratedContracts))
result=unittest.TextTestRunner(verbosity=2).run(suite)
if result.testsRun==0 or result.skipped or not result.wasSuccessful(): sys.exit(1)
print('Integrated actual candidate offline regressions passed:',result.testsRun)
