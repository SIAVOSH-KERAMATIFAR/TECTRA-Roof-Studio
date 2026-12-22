"""Offline source contracts and separately executable native Windows regression."""
import os, shutil, subprocess, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PS=shutil.which('powershell.exe')
class RC04Contracts(unittest.TestCase):
    def test_shared_runner_all_three_paths(self):
        pre=(ROOT/'installer/Preflight.ps1').read_text(); dep=(ROOT/'installer/Deploy.ps1').read_text()
        self.assertEqual(pre.count('Invoke-OwnedChild $engine'),3)
        self.assertNotIn('Start-Process -FilePath',pre)
        self.assertIn("Invoke-OwnedChild $Cli @('env')",dep)
    def test_null_exit_explicitly_rejected(self):
        src=(ROOT/'installer/ProcessRunner.ps1').read_text()
        self.assertIn('$null -eq $Child.ExitCode',src)
        self.assertIn('!$Child.Drained',src)
    def test_bounded_capture_and_wait(self):
        src=(ROOT/'installer/ProcessRunner.cs').read_text()
        self.assertIn('int? ExitCode',src); self.assertIn('WaitForSingleObject',src)
        self.assertIn('limit-(int)data.Length',src); self.assertNotIn('WaitForExit()',src)
        self.assertIn('GetExitCodeProcess',src); self.assertIn('TerminateJobObject',src)
    def test_stage_specific_evidence(self):
        src=(ROOT/'installer/Preflight.ps1').read_text()+(ROOT/'installer/Deploy.ps1').read_text()
        for field in ('fixture_process','workflow_process','fixture_exit_code','workflow_exit_code','discovery_processes'):
            self.assertIn(field,src)
    def test_revalidate_after_confirmation(self):
        src=(ROOT/'installer/Deploy.ps1').read_text().split('function Invoke-DeploymentWorkflow')[1]
        self.assertLess(src.index('(& $Confirm)'),src.index('Normalize-Roots @(& $Discover)'))
        self.assertIn('confirmedJournalDigest',src)
    def test_staging_intent_precedes_copy(self):
        src=(ROOT/'installer/Deploy.ps1').read_text().split('function Invoke-Deployment(')[1]
        self.assertLess(src.index("Write-Journal $journal $record 'copy_pending'"),src.index('Copy-VerifiedTree $InputSource $stage'))
    def test_reporting_after_final_verification(self):
        src=(ROOT/'installer/Deploy.ps1').read_text().split('function Invoke-DeploymentWorkflow')[1]
        self.assertLess(src.index('$actual=Test-OwnedTree $target'),src.index('$verifiedDeployment=$true'))
        self.assertIn('verified/reporting degraded',src)
    @unittest.skipUnless(os.name=='nt' and PS, 'Windows PowerShell 5.1 unavailable; direct child runner not executed')
    def test_native_process_runner(self):
        p=subprocess.run([PS,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'tests/test_process_runner.ps1')],capture_output=True,text=True,timeout=180)
        self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)
        self.assertIn('PASS RC04 direct process runner regressions',p.stdout)
