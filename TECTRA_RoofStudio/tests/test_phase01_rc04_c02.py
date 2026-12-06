"""Behavioral offline evidence tests; Windows-only tests are a separate native gate."""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXT=ROOT/'TECTRA_RoofStudio.extension'
sys.path.insert(0,str(EXT/'lib'))
from tectra_roof.ui import errors
from tectra_roof.ui.application import PRODUCT_VERSION

class EvidenceBehavior(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.folder=Path(self.tmp.name)
    def valid(self):
        p=dict(outcome='exited_zero',started=True,timed_out=False,drain_timed_out=False,drained=True,termination_confirmed=True,exit_code=0,validation='PASS')
        return dict(schema=1,product='tectra-roof-studio',version=PRODUCT_VERSION,run_id='a'*32,mode='install',status='installed',powershell='5.1.19041.1',payload='verified',discovery='confirmed',installation='verified',installed_version=PRODUCT_VERSION,installed_marker_sha256='b'*64,fixture_results=[dict(name=n,status='PASS') for n in errors.MANDATORY_INSTALLER_CASES],workflow_probe='PASS',workflow_results=[dict(name=n,status='PASS') for n in errors.WORKFLOW_CASES],native_regression='PASS',native_results=[dict(name=n,status='PASS') for n in errors.NATIVE_CASES],fixture_process=p.copy(),workflow_process=p.copy(),native_process=p.copy())
    def check(self,d,status):
        (self.folder/'compatibility.json').write_text(json.dumps(d)); result=errors.compatibility_evidence(str(self.folder)); self.assertEqual(result['status'],status); return result
    def test_strict_success(self): self.check(self.valid(),'installed')
    def test_missing_native_gate(self):
        d=self.valid(); d.pop('native_results'); self.check(d,'invalid')
    def test_native_duplicate(self):
        d=self.valid(); d['native_results'][-1]=d['native_results'][0]; self.check(d,'invalid')
    def test_process_evidence_not_optional(self):
        for k in ('fixture_process','native_process','workflow_process'):
            with self.subTest(k=k):
                d=self.valid(); d.pop(k); self.check(d,'invalid')
    def test_bad_process_states_rejected(self):
        for field,value in [('exit_code',None),('exit_code',False),('exit_code',17),('timed_out',True),('drain_timed_out',True),('termination_confirmed',False),('outcome','launch_failed'),('validation','FAIL'),('error_type','System.Exception')]:
            with self.subTest(field=field,value=value):
                d=self.valid(); d['native_process'][field]=value; self.check(d,'invalid')
    def test_nested_context_allowlist(self):
        d=self.valid(); d['status']='blocked'; d['workflow_results'][0].update(status='FAIL',probe_context=dict(operation_id='c'*32,stage='fixtures',failure=dict(error_id='CONFIG_ROOT_VALUE',reason='Invalid userextensions value',exception_type='System.ArgumentException',script='private_file',function='private_value',raw='secret'),failed_fixtures=[dict(name=errors.MANDATORY_INSTALLER_CASES[0],status='FAIL',failure=dict(reason='secret'))],raw='secret'))
        result=self.check(d,'blocked'); nested=result['workflow_results'][0]['probe_context']; self.assertEqual(nested['failure']['error_id'],'CONFIG_ROOT_VALUE'); self.assertEqual(len(nested['failed_fixtures']),1); self.assertNotIn('secret',json.dumps(result)); self.assertNotIn('private_',json.dumps(result))
    def test_fresh_recovery_must_prove_absence(self):
        d=self.valid(); d.update(mode='recover',status='recovered',payload='not applicable to recovery/rollback',recovery_expected='absence',recovery_verified='absence'); self.check(d,'invalid')
        d.pop('installed_version'); d.pop('installed_marker_sha256'); self.check(d,'recovered')
        d.pop('recovery_verified'); self.check(d,'invalid')
    def test_newer_degraded_fallback_overlays_old_primary(self):
        self.check(self.valid(),'installed'); op='c'*32
        f=self.folder/('TECTRA-install-failure-'+op+'.json'); f.write_text(json.dumps(dict(schema=1,product='tectra-roof-studio',version=PRODUCT_VERSION,operation_id=op,verified_deployment=True,installation='verified/reporting degraded',mode='recover',recovery_expected='absence',recovery_verified='absence',failure=dict(reason='File locked or access denied',secret='private')))); os.utime(f,(os.path.getmtime(self.folder/'compatibility.json')+1,)*2)
        result=errors.compatibility_evidence(str(self.folder)); self.assertEqual(result['status'],'reporting degraded; review independent report'); self.assertTrue(result['verified_deployment']); self.assertEqual(result['recovery_verified'],'absence'); self.assertNotIn('private',json.dumps(result))
    def test_export_limit_preserves_existing_file(self):
        path=self.folder/'export.json'; path.write_text('prior')
        with self.assertRaises(ValueError): errors.export_report(str(path),{'data':'x'*1048577})
        self.assertEqual(path.read_text(),'prior')

class NativeIntegrationContracts(unittest.TestCase):
    def test_inventory_agrees(self):
        p=(ROOT/'installer/Preflight.ps1').read_text(); n=(ROOT/'tests/test_rc04_c02.ps1').read_text()
        cases=re.findall(r"Native-Case '([^']+)'",n); names=re.search(r"\$nativeNames=@\(([^\n]+)\)",p).group(1)
        self.assertEqual(set(cases),set(re.findall(r"'([^']+)'",names))); self.assertEqual(set(cases),set(errors.NATIVE_CASES)); self.assertEqual(len(cases),len(set(cases)))
    def test_native_gate_not_recursive(self):
        source=(ROOT/'tests/test_rc04_c02.ps1').read_text(); self.assertNotRegex(source,r'Invoke-DeploymentWorkflow (install|update)')
    def test_native_process_creation_and_containment_contract(self):
        source=(ROOT/'installer/ProcessRunner.cs').read_text(); self.assertIn('0x2000D',source); self.assertIn('0x20002',source); self.assertIn('Active(job)==0',source); self.assertNotIn('GetProcessById',source); self.assertNotIn('Process.Kill',source)
    @unittest.skipUnless(os.name=='nt' and shutil.which('powershell.exe'),'Windows PowerShell 5.1 unavailable; C02 native gate not executed')
    def test_actual_native_gate(self):
        p=subprocess.run([shutil.which('powershell.exe'),'-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'tests/test_rc04_c02.ps1')],capture_output=True,text=True,timeout=300)
        self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr); self.assertIn('PASS RC04 C02 mandatory native regression',p.stdout)
