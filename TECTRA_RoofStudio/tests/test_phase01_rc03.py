"""Offline contract checks only; actual PS fixtures are separate mandatory tests."""
import json, re, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXT=ROOT/'TECTRA_RoofStudio.extension'
sys.path.insert(0,str(EXT/'lib'))
from tectra_roof.ui import errors

class RC03Contracts(unittest.TestCase):
    def test_parser_does_not_wrap_pipeline_array(self):
        src=(ROOT/'installer/Deploy.ps1').read_text()
        body=src.split('function Read-ConfigRoots')[1].split('function Read-CliEnvironment')[0]
        self.assertNotIn('@(ConvertFrom-Json -InputObject $json)',body)
        self.assertIn('ConvertFrom-Json -InputObject',body)
        self.assertIn('tectra_roots',body)
    def test_safe_configuration_failure_retained(self):
        value={'error_id':'CONFIG_ROOT_VALUE','reason':'Invalid userextensions value','exception_type':'System.Management.Automation.RuntimeException','line':169,'inner_exception_type':'System.ArgumentException'}
        got=errors._safe_installer_failure(value)
        self.assertEqual(got['reason'],value['reason']); self.assertEqual(got['error_id'],value['error_id']); self.assertEqual(got['inner_exception_type'],value['inner_exception_type'])
    def test_unknown_failure_data_not_exported(self):
        got=errors._safe_installer_failure({'reason':'private user path C:/a','error_id':'PRIVATE_SECRET','inner_exception_type':'C:/secret','exception_type':'System.Exception'})
        self.assertEqual(got,{'exception_type':'System.Exception'})
    def test_all_mandatory_inventory_sources_agree(self):
        actual=re.findall(r"Run-Case '([^']+)'",(ROOT/'tests/test_deploy.ps1').read_text())
        expected=re.findall(r"'([^']+)'",(ROOT/'installer/Preflight.ps1').read_text().split(')\n# Dot-sourced')[0])
        self.assertEqual(set(actual),set(expected)); self.assertEqual(set(actual),set(errors.MANDATORY_INSTALLER_CASES))
        self.assertEqual(len(actual),len(set(actual)))
        self.assertIn('config rejects malformed or injected JSON',actual)
    def test_production_compacts_only_after_archive(self):
        src=(ROOT/'installer/Deploy.ps1').read_text().split('function Invoke-DeploymentWorkflow')[1]
        self.assertLess(src.index('Archive-PreviousEvidence'),src.index('Save-PreflightEvidence'))
        self.assertIn('-Compact',src)
    def test_probe_uses_real_config_fallback(self):
        self.assertIn('Get-ConfirmedConfigRoots',(ROOT/'tests/test_workflow.ps1').read_text())
    def test_prior_runtime_evidence_is_separate(self):
        evidence=json.loads((ROOT/'quality/RUNTIME_RC02_WINDOWS.json').read_text())
        self.assertEqual(evidence['passed'],27); self.assertEqual(evidence['failed'],1); self.assertEqual(evidence['skipped'],0)
        self.assertFalse(evidence['live_deployment_attempted']); self.assertFalse(evidence['verified_deployment']); self.assertEqual(evidence['version'],'0.2.3')
    def test_prior_python_tests_and_original_fixture_preserved(self):
        import zipfile
        archive=ROOT/'releases/history/TECTRA_RoofStudio_01_RC02.zip'
        with zipfile.ZipFile(archive) as z:
            self.assertIsNone(z.testzip())
            for name in z.namelist():
                if '/tests/' in name and name.endswith('.py'):
                    rel=name.split('/',1)[1]
                    expected=z.read(name)
                    # RC04 C02: old assertions still run; only success fixture fields evolve.
                    extra=b"data.update(native_regression='PASS',native_results=[{'name':n,'status':'PASS'} for n in errors.NATIVE_CASES],**dict((k,dict(outcome='exited_zero',started=True,timed_out=False,drain_timed_out=False,drained=True,termination_confirmed=True,exit_code=0,validation='PASS')) for k in ('fixture_process','native_process','workflow_process')))"
                    if rel=='tests/test_phase01_rc01.py':
                        expected=expected.replace(b"        return {'schema':1",b"        data={'schema':1",1).replace(b'    def test_missing_evidence(self):',b'        '+extra+b'\n        return data\n    def test_missing_evidence(self):',1)
                    elif rel=='tests/test_phase01_rc02.py':
                        expected=expected.replace(b"            data.update(workflow_probe='PASS'",b'            '+extra+b"\n            data.update(workflow_probe='PASS'",1)
                    self.assertEqual((ROOT/rel).read_bytes(),expected,rel)
            prior=z.read('TECTRA_RoofStudio/tests/test_deploy.ps1').decode()
            current=(ROOT/'tests/test_deploy.ps1').read_text()
            # Exact original helper fixture bodies are unchanged; new cases are inserted.
            start=current.index("    Run-Case 'config accepts empty JSON array'")
            end=current.index("    Run-Case 'CLI env parsing'",start)
            # C02 updates only the synthetic package fixture's file list to match required dependencies.
            prior=prior.replace("@('installer/Deploy.ps1','installer/Preflight.ps1','tests/test_deploy.ps1','tests/test_workflow.ps1','releases/RELEASE_MANIFEST.json')","@('installer/Deploy.ps1','installer/Preflight.ps1','installer/ProcessRunner.ps1','installer/ProcessRunner.cs','tests/test_deploy.ps1','tests/test_workflow.ps1','tests/test_process_runner.ps1','tests/test_rc04_c02.ps1','releases/RELEASE_MANIFEST.json')",1)
            self.assertEqual(current[:start]+current[end:],prior)
    def test_safe_error_mapping_matches_export_contract(self):
        src=(ROOT/'installer/Deploy.ps1').read_text().split('$safeMessages=@{',1)[1].split('    }',1)[0]
        entries=re.findall(r"'([^']+)'='([^']+)'",src)
        self.assertGreater(len(entries),20)
        for reason,code in entries:
            self.assertIn(reason,errors._FAILURE_REASONS)
            self.assertIn(code,errors._FAILURE_IDS)
    def test_nested_probe_failure_context_retained_before_cleanup(self):
        probe=(ROOT/'tests/test_workflow.ps1').read_text()
        self.assertIn('failed_fixtures=@($report.fixture_results',probe)
        self.assertIn('probe_context=$context',probe)
        self.assertLess(probe.index('Get-ProbeFailureContext'),probe.index('Remove-Item -LiteralPath $root'))
        self.assertIn('Nested workflow diagnostic lost actual failure',probe)
