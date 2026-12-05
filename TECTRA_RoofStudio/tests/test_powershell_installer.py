import shutil, subprocess, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PS=shutil.which('powershell.exe') or shutil.which('pwsh')
class PowerShellInstaller(unittest.TestCase):
    @unittest.skipUnless(PS, 'PowerShell executable unavailable; actual installer fixtures not executed')
    def test_actual_deploy_functions(self):
        proc=subprocess.run([PS,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'tests/test_deploy.ps1')],capture_output=True,text=True,timeout=240)
        self.assertEqual(proc.returncode,0,proc.stdout+'\n'+proc.stderr)
        self.assertIn('0 failed',proc.stdout)
    @unittest.skipUnless(PS and __import__('os').name=='nt', 'Windows PowerShell unavailable; full workflow not executed')
    def test_actual_full_workflow(self):
        proc=subprocess.run([PS,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'tests/test_workflow.ps1')],capture_output=True,text=True,timeout=900)
        self.assertEqual(proc.returncode,0,proc.stdout+'\n'+proc.stderr)
        self.assertIn('PASS actual isolated full workflow',proc.stdout)
        self.assertIn('PASS actual repeated workflow blocked by locked report',proc.stdout)
        self.assertIn('PASS actual repeated full preflight discovery failure',proc.stdout)
