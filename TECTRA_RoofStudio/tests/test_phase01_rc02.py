"""Ownership regressions and static deployment wiring; no Windows execution claim."""
import sys,unittest,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXT=ROOT/'TECTRA_RoofStudio.extension'
sys.path.insert(0,str(EXT/'lib'))
from tectra_roof.contracts.project import Component,ProjectRegistry
class OwnershipReinitialization(unittest.TestCase):
    def setUp(self):
        self.r=ProjectRegistry('R'); self.c=Component('R','C','M01','0.1.0','O',[],False,{'nested':[1]}); self.r.add(self.c)
    def test_exact_management_reproduction(self):
        c=self.r.components['C']
        with self.assertRaises(AttributeError): c.__init__('R','C','M02','0.1.0','O',[],False)
        self.assertTrue(self.r.can_delete('C','M01')); self.assertFalse(self.r.can_delete('C','M02'))
    def test_owned_by_reinitialization(self):
        c=self.r.owned_by('M01')[0]
        with self.assertRaises(AttributeError): c.__init__('R','C','M02','0.1.0','O',[],False)
        self.assertTrue(self.r.can_delete('C','M01'))
    def test_query_is_defensive_snapshot(self):
        c=self.r.components['C']; object.__setattr__(c,'_data',Component('R','C','M02','0.1.0','O',[],False)._data)
        self.assertTrue(self.r.can_delete('C','M01')); self.assertFalse(self.r.can_delete('C','M02'))
    def test_owned_by_is_defensive_snapshot(self):
        c=self.r.owned_by('M01')[0]; object.__setattr__(c,'_data',Component('R','C','M02','0.1.0','O',[],False)._data)
        self.assertTrue(self.r.can_delete('C','M01'))
    def test_controlled_update_keeps_owner(self):
        self.r.update_configuration('C','M01',{'nested':[2]}); self.assertEqual(self.r.components['C'].configuration,{'nested':[2]}); self.assertTrue(self.r.can_delete('C','M01'))
    def test_input_and_configuration_alias(self):
        object.__setattr__(self.c,'_data',Component('R','C','M02','0.1.0','O',[],False)._data)
        d=self.r.components['C'].configuration; d['nested'].append(9)
        self.assertEqual(self.r.components['C'].configuration,{'nested':[1]}); self.assertTrue(self.r.can_delete('C','M01'))
class StaticDeployment(unittest.TestCase):
    def test_no_null_backup_argument(self):
        for p in (ROOT/'installer').glob('*.ps1'):
            self.assertNotRegex(p.read_text(),r'File\]::Replace\([^\n]*,\s*\$null\s*\)')
    def test_no_shutdown_instruction(self):
        source=(ROOT/'installer/Deploy.ps1').read_text(); self.assertNotIn('after closing Revit',source); self.assertNotRegex(source,r'(?i)Stop-Process.*Revit')
    def test_independent_fallback(self):
        source=(ROOT/'installer/Deploy.ps1').read_text(); self.assertIn('Save-FailureFallback',source); self.assertIn('$originalRecord=$_',source)

class WorkflowContract(unittest.TestCase):
    def test_production_gate_runs_full_workflow(self):
        src=(ROOT/'installer/Preflight.ps1').read_text(); self.assertIn('tests/test_workflow.ps1',src); self.assertIn("$Evidence.workflow_probe='PASS'",src)
        self.assertIn('Mandatory full workflow safety probe failed or incomplete',src)
    def test_clean_engine_lock_and_version(self):
        for p in EXT.glob('*.tab/*.panel/*.pushbutton/script.py'):
            text=p.read_text(); self.assertIn('__cleanengine__ = True',text); self.assertLess(text.index('File.Open'),text.index('message=run(')); self.assertIn('lock.Dispose()',text); self.assertIn('version mismatch',text)
    def test_python_replace_no_null_backup(self):
        for p in (EXT/'lib/tectra_roof/ui').glob('*.py'):
            self.assertNotRegex(p.read_text(),r'File\.Replace\([^\n]*,\s*None\s*\)')
    def test_workflow_evidence_gate_and_privacy(self):
        import tempfile,json
        from tectra_roof.ui import errors
        from tectra_roof.ui.application import PRODUCT_VERSION
        with tempfile.TemporaryDirectory() as f:
            p=Path(f)/'compatibility.json'; data={'schema':1,'product':'tectra-roof-studio','version':PRODUCT_VERSION,'run_id':'a'*32,'mode':'install','status':'installed','powershell':'5.1.19041.1','payload':'verified','discovery':'confirmed','installation':'verified','installed_version':PRODUCT_VERSION,'installed_marker_sha256':'b'*64,'fixture_results':[{'name':n,'status':'PASS'} for n in errors.MANDATORY_INSTALLER_CASES]}
            p.write_text(json.dumps(data)); self.assertEqual(errors.compatibility_evidence(f)['status'],'invalid')
            data.update(native_regression='PASS',native_results=[{'name':n,'status':'PASS'} for n in errors.NATIVE_CASES],**dict((k,dict(outcome='exited_zero',started=True,timed_out=False,drain_timed_out=False,drained=True,termination_confirmed=True,exit_code=0,validation='PASS')) for k in ('fixture_process','native_process','workflow_process')))
            data.update(workflow_probe='PASS',workflow_results=[{'name':n,'status':'PASS'} for n in errors.WORKFLOW_CASES]); p.write_text(json.dumps(data)); self.assertEqual(errors.compatibility_evidence(f)['status'],'installed')
            data['workflow_results'][0].update(status='FAIL',failure={'reason':'private secret','script':'C:/private/path','exception_type':'System.IO.IOException','line':14}); p.write_text(json.dumps(data)); self.assertEqual(errors.compatibility_evidence(f)['status'],'invalid')
            data['status']='blocked'; p.write_text(json.dumps(data)); result=errors.compatibility_evidence(f); self.assertEqual(result['status'],'blocked'); self.assertNotIn('private',json.dumps(result)); self.assertEqual(result['workflow_results'][0]['failure']['exception_type'],'System.IO.IOException')
