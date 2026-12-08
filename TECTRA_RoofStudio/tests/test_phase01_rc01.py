"""Offline preflight evidence contract tests, not PowerShell execution."""
import json, tempfile, unittest, sys, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXT=ROOT/'TECTRA_RoofStudio.extension'
sys.path.insert(0,str(EXT/'lib'))
from tectra_roof.ui import application as a
from tectra_roof.ui import errors

class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
    def write(self,data):
        (self.folder/'compatibility.json').write_text(json.dumps(data))
    def valid(self):
        data={'schema':1,'product':'tectra-roof-studio','version':a.PRODUCT_VERSION,'run_id':'a'*32,'mode':'install','status':'installed','powershell':'5.1.19041.1','payload':'verified','discovery':'confirmed','installation':'verified','installed_version':a.PRODUCT_VERSION,'installed_marker_sha256':'b'*64,'fixture_results':[{'name':n,'status':'PASS'} for n in errors.MANDATORY_INSTALLER_CASES],'workflow_probe':'PASS','workflow_results':[{'name':n,'status':'PASS'} for n in errors.WORKFLOW_CASES]}
        data.update(native_regression='PASS',native_results=[{'name':n,'status':'PASS'} for n in errors.NATIVE_CASES],**dict((k,dict(outcome='exited_zero',started=True,timed_out=False,drain_timed_out=False,drained=True,termination_confirmed=True,exit_code=0,validation='PASS')) for k in ('fixture_process','native_process','workflow_process')))
        return data
    def test_missing_evidence(self):
        self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'not available')
    def test_valid_evidence(self):
        self.write(self.valid()); result=errors.compatibility_evidence(str(self.folder)); self.assertEqual(result['status'],'installed'); self.assertEqual(len(result['fixture_results']),len(errors.MANDATORY_INSTALLER_CASES))
    def test_incomplete_fixture_rejected(self):
        d=self.valid(); d['fixture_results'].pop(); self.write(d); self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'invalid')
    def test_duplicate_fixture_rejected(self):
        d=self.valid(); d['fixture_results'][-1]=d['fixture_results'][0]; self.write(d); self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'invalid')
    def test_skip_not_install_success(self):
        d=self.valid(); d['fixture_results'][0]['status']='SKIP'; self.write(d); self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'invalid')
    def test_failed_attempt_not_reported_installed(self):
        d=self.valid(); d.update(status='blocked',installation='not attempted'); d['fixture_results'][0]['status']='FAIL'; self.write(d); self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'blocked')
    def test_stale_version_rejected(self):
        d=self.valid(); d['version']='0.2.1'; self.write(d); self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'stale')
    def test_privacy_allowlist(self):
        d=self.valid(); d['private']='secret project'; d['fixture_results'][0]['message']='private path'; self.write(d); self.assertNotIn('private',json.dumps(errors.compatibility_evidence(str(self.folder))))
    def test_invalid_engine_field(self):
        d=self.valid(); d['powershell']='C:/private'; self.write(d); self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'invalid')
    def test_installed_marker_must_exist(self):
        d=self.valid(); d.pop('installed_marker_sha256'); self.write(d); self.assertEqual(errors.compatibility_evidence(str(self.folder))['status'],'invalid')
    def test_installed_evidence_must_match_inspected_payload(self):
        self.write(self.valid()); studio=a.Studio(str(EXT),a.SettingsStore(str(self.folder/'settings.json')),{'context':'external_command'}); self.assertIn('does not match',studio.report()['compatibility']['installer_evidence']['status'])
    def test_host_evidence_session_only(self):
        s=a.Studio(str(EXT),a.SettingsStore(str(self.folder/'settings.json')),{'context':'external_command','document_title':'Private title'}); self.assertEqual(s.report()['compatibility']['host_observations']['dashboard'],'not observed'); s.observe_workspace('dashboard'); self.assertEqual(s.report()['compatibility']['host_observations']['dashboard'],'workspace loaded in command session'); self.assertNotIn('Private title',json.dumps(s.report()))

class PreflightWiring(unittest.TestCase):
    def test_preflight_before_deploy(self):
        src=(ROOT/'installer/Deploy.ps1').read_text(); main=src.split('function Invoke-DeploymentWorkflow')[1]; self.assertLess(main.index('Invoke-Preflight'),main.index('Invoke-Deployment $root')); self.assertIn('CONFIRM',main)
    def test_exact_case_contract(self):
        text=(ROOT/'tests/test_deploy.ps1').read_text(); actual=re.findall(r"Run-Case '([^']+)'",text); self.assertEqual(set(actual),set(errors.MANDATORY_INSTALLER_CASES)); self.assertEqual(len(actual),len(set(actual)))
    def test_process_timeout_and_nonce(self):
        src=(ROOT/'installer/Preflight.ps1').read_text(); self.assertIn('WaitForExit(',src); self.assertIn('run_id',src); self.assertIn('fixture_results',src); self.assertIn('SKIP',src)
    def test_no_direct_install_launcher(self):
        for name in ('INSTALL','UPDATE','ROLLBACK','RECOVER','START_TECTRA'):
            text=(ROOT/(name+'.bat')).read_text(); self.assertIn('installer\\Deploy.ps1',text)
