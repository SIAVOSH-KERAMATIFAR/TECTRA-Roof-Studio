import sys, tempfile, unittest, json, shutil, os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; EXT=ROOT/'TECTRA_RoofStudio.extension'
sys.path.insert(0,str(EXT/'lib'))
from tectra_roof.ui import application as a
class Integrity(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.ext=Path(self.tmp.name)/EXT.name; shutil.copytree(EXT,self.ext,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        self.store=a.SettingsStore(str(Path(self.tmp.name)/'settings.json'))
        self.app=a.Studio(str(self.ext),self.store,{'context':'external_command','project':'Private Project','document_title':'Private Project','extension_directory':'C:/Users/Private/source'})
    def test_bad_theme(self):
        (self.ext/'resources/ui/Theme.xaml').write_text('invalid text'); self.assertFalse(self.app.report()['resources']['resources/ui/Theme.xaml'])
    def test_wrong_identity_version(self):
        p=self.ext/'tectra-install.json'; d=json.loads(p.read_text()); d.update(product='other',version='wrong'); p.write_text(json.dumps(d)); self.assertEqual(self.app.report()['installation']['status'],'invalid')
    def test_valid_xml_changed_checksum(self):
        p=self.ext/'resources/ui/Theme.xaml'; p.write_bytes(p.read_bytes()+b'\n'); self.assertFalse(self.app.report()['resources']['resources/ui/Theme.xaml'])
    def test_export_privacy(self):
        report=json.dumps(self.app.report()); self.assertNotIn('Private Project',report); self.assertNotIn('C:/Users/Private/source',report)
    def test_missing_icon(self):
        p=next(self.ext.glob('*.tab/*.panel/*.pushbutton/icon.png')); p.unlink(); self.assertFalse(self.app.report()['resources'][p.relative_to(self.ext).as_posix()])
    def test_missing_inventory_entry(self):
        p=self.ext/'tectra-install.json'; d=json.loads(p.read_text()); d['files']=[e for e in d['files'] if e['path']!='resources/ui/Theme.xaml']; p.write_text(json.dumps(d)); self.assertFalse(self.app.report()['resources']['resources/ui/Theme.xaml'])
    def test_registry_rechecked(self):
        (self.ext/'resources/modules.json').write_text('[]'); self.assertFalse(self.app.report()['resources']['resources/modules.json'])
    def test_corrupt_preset(self):
        (self.ext/'resources/presets/famagusta.json').write_text('{}'); self.assertFalse(self.app.report()['resources']['resources/presets/famagusta.json'])
    def test_invalid_settings(self):
        Path(self.store.path).write_text('bad'); self.assertIn('invalid',self.app.report()['configuration']); self.assertEqual(Path(self.store.path).read_text(),'bad')

    def test_healthy_resource_inventory(self):
        d=self.app.report(); self.assertEqual(d['installation']['status'],'verified'); self.assertTrue(all(d['resources'].values())); self.assertTrue(d['resource_details']['resources/ui/Theme.xaml']['structure_valid']); self.assertIsNone(d['resource_details']['tectra-install.json']['checksum_valid'])
    def test_rehashed_invalid_xaml(self):
        import hashlib
        rel='resources/ui/Theme.xaml'; p=self.ext/rel; p.write_text('broken'); marker=self.ext/'tectra-install.json'; d=json.loads(marker.read_text())
        for entry in d['files']:
            if entry['path']==rel: entry['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
        marker.write_text(json.dumps(d)); result=self.app.report()['resource_details'][rel]; self.assertTrue(result['checksum_valid']); self.assertFalse(result['structure_valid']); self.assertEqual(result['status'],'invalid')
    def test_unexpected_file(self):
        (self.ext/'unlisted.py').write_text('# unlisted'); d=self.app.report(); self.assertEqual(d['installation']['status'],'invalid'); self.assertEqual(d['installation']['unexpected_count'],1)
    def test_bad_settings_logged(self):
        Path(self.store.path).write_text('invalid'); self.assertTrue(self.app.report()['recent_errors'])
    def test_local_install_history_privacy(self):
        p=Path(self.tmp.name)/'installation.log'; p.write_text('2026-12-04T20:00:00Z install completed\nC:/Private/path\n'); result=self.app.report()['installation']['recent_operations']; self.assertEqual(len(result),1); self.assertEqual(result[0]['status'],'completed')

class HostSession(unittest.TestCase):
    def test_expired_session(self):
        from tectra_roof.ui.host import ReadSession
        session=ReadSession(None,True); self.assertIsNone(session.document()); session.close()
        with self.assertRaises(RuntimeError): session.snapshot()
    def test_no_write_authority(self):
        from tectra_roof.ui.host import ReadSession
        self.assertFalse(ReadSession(None,True).permits_model_write())
        with self.assertRaises(ValueError): ReadSession(None,False)
    def test_canonical_lifecycle(self):
        from tectra_roof.ui.host import ReadSession
        class Doc:
            IsValidObject=True; IsFamilyDocument=False; Title='Local title'
            def __init__(self,key): self.key=key
        class UID: pass
        class UI: pass
        class App: VersionNumber='2027'; VersionBuild='mock'
        ui=UI(); ui.Application=App(); ui.ActiveUIDocument=UID(); first=Doc(1); ui.ActiveUIDocument.Document=first
        s=ReadSession(ui,True,lambda a,b:a.key==b.key)
        self.assertIs(s.document(),first); ui.ActiveUIDocument.Document=Doc(1); self.assertIs(s.document(),first)
        self.assertEqual(s.snapshot()['document_title'],'Local title')
        second=Doc(2); ui.ActiveUIDocument.Document=second; self.assertIs(s.document(),second)
        second.IsValidObject=False; self.assertIsNone(s.document()); self.assertNotIn('document_title',s.snapshot())
        ui.ActiveUIDocument=None; self.assertEqual(s.snapshot()['document_kind'],'none')
    def test_wrong_thread(self):
        from tectra_roof.ui.host import ReadSession
        import threading
        session=ReadSession(None,True); result=[]
        def worker():
            try: session.document()
            except RuntimeError: result.append('blocked')
        t=threading.Thread(target=worker); t.start(); t.join(); self.assertEqual(result,['blocked'])
class ErrorRecovery(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        from unittest.mock import patch
        patcher=patch.dict(os.environ,{'LOCALAPPDATA':self.tmp.name}); patcher.start(); self.addCleanup(patcher.stop)
    def test_bootstrap_failure(self):
        from tectra_roof.ui import errors
        def broken(*args): raise RuntimeError('password=secret; C:/Private/project.rvt')
        msg=errors.run('dashboard',None,broken); self.assertIn('Recovery report saved',msg)
        path=Path(errors.directory())/'TECTRA-recovery.json'; d=json.loads(path.read_text()); self.assertTrue(d['recent_errors']); raw=path.read_text(); self.assertNotIn('secret',raw); self.assertNotIn('Private/project',raw); self.assertIn('RuntimeError',raw); self.assertIn('broken',raw)
    def test_export_failure_recorded(self):
        from tectra_roof.ui import errors
        try: errors.export_report(str(Path(self.tmp.name)/'absent'/'report.json'),{'ok':True})
        except OSError as exc: errors.record('diagnostics.export',exc)
        self.assertIn('diagnostics.export',errors.recent(errors.directory())[-1]['message'])
    def test_successful_launch(self):
        from tectra_roof.ui import errors
        self.assertIsNone(errors.run('dashboard',None,lambda *a: None))
    def test_recovery_write_failure(self):
        from tectra_roof.ui import errors
        p=Path(self.tmp.name)/'file'; p.write_text('occupied')
        self.assertIn('could not be saved',errors.fail('system',ValueError('bad'),str(p)))
