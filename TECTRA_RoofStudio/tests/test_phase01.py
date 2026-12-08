import sys, tempfile, unittest, json, os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXT=ROOT/'TECTRA_RoofStudio.extension'
sys.path.insert(0,str(EXT/'lib'))
from tectra_roof.ui import application as a
class UIContracts(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store=a.SettingsStore(os.path.join(self.temp.name,'prefs.json'))
        self.app=a.Studio(str(EXT),self.store,{'context':'external_command','project':'No active document'})
    def test_commands(self):
        for k in ('dashboard','system','diagnostics','settings'): self.assertTrue(self.app.route(k))
    def test_unknown(self):
        with self.assertRaises(ValueError): self.app.route('fake')
    def test_planned(self): self.assertEqual(self.app.route('roof')['state'],'planned')
    def test_settings_roundtrip(self):
        data=self.store.load(); data['units']='cm'; self.store.save(data); self.assertEqual(self.store.load()['units'],'cm')
    def test_invalid_settings(self):
        data=self.store.load(); data['units']='feet'
        with self.assertRaises(ValueError): self.store.save(data)
    def test_reset(self):
        data=self.store.load(); data['units']='mm'; self.store.save(data); self.store.reset(); self.assertEqual(self.store.load()['units'],'m')
    def test_invalid_json_preserved(self):
        Path(self.store.path).write_text('broken')
        with self.assertRaises(ValueError): self.store.load()
        self.assertEqual(Path(self.store.path).read_text(),'broken')
    def test_diagnostics(self):
        d=self.app.route('diagnostics'); self.assertEqual(d['core_version'],'0.1.3'); self.assertEqual(len(d['modules']),18); self.assertFalse(d['model_writes'])
    def test_missing_resources(self):
        with self.assertRaises((ValueError,IOError)): a.Studio(self.temp.name,self.store,{})
    def test_registry_truth(self): self.assertTrue(all(x['availability']=='planned' for x in self.app.route('system')['modules']))
    def test_preset(self): self.assertFalse(self.app.preset['engineering_verified'])
    def test_cancel_no_save(self):
        draft=self.store.load(); draft['units']='mm'; self.assertFalse(os.path.exists(self.store.path))
    def test_missing_context(self):
        with self.assertRaises(ValueError): a.Studio(str(EXT),self.store,{'context':'modeless'})
    def test_no_document(self): self.assertEqual(a.host_snapshot(None,True)['document_kind'],'none')
    def test_bad_context(self):
        with self.assertRaises(ValueError): a.host_snapshot(None,False)
    def test_document_snapshot(self):
        class Doc: IsValidObject=True; IsFamilyDocument=True; Title='Private'
        class UID: Document=Doc()
        class App: VersionNumber='2027'; VersionBuild='mock'
        class UI: ActiveUIDocument=UID(); Application=App()
        result=a.host_snapshot(UI(),True); self.assertEqual(result['document_kind'],'family'); self.assertNotIn('Private',json.dumps(result))
        UI.ActiveUIDocument=None; self.assertEqual(a.host_snapshot(UI(),True)['document_kind'],'none')
    def test_invalid_settings_schema(self):
        data=self.store.load(); data['schema_version']=99
        with self.assertRaises(ValueError): self.store.save(data)
    def test_settings_paths_unicode(self):
        s=a.SettingsStore(os.path.join(self.temp.name,'space and unicode \u00e7','prefs.json')); s.save(s.load()); self.assertEqual(s.load()['theme'],'dark')
    def test_report_missing_ui_resource(self):
        self.assertTrue(self.app.report()['resources']['resources/ui/Studio.xaml'])
