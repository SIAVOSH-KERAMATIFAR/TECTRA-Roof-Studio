"""Offline checks of delivered payload; not Windows installer execution."""
import hashlib,json,unittest,xml.etree.ElementTree as ET,ast
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; EXT=ROOT/'TECTRA_RoofStudio.extension'
class PayloadTests(unittest.TestCase):
    def test_inventory(self):
        data=json.loads((EXT/'tectra-install.json').read_text()); self.assertEqual(data['product'],'tectra-roof-studio'); self.assertEqual(data['extension'],EXT.name)
        seen=set()
        for entry in data['files']:
            rel=entry['path']; p=EXT/rel; self.assertNotIn(rel.casefold(),seen); seen.add(rel.casefold()); self.assertTrue(p.resolve().is_relative_to(EXT)); self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),entry['sha256'])
        actual={p.relative_to(EXT).as_posix().casefold() for p in EXT.rglob('*') if p.is_file() and p.name!='tectra-install.json' and '__pycache__' not in p.parts and p.suffix!='.pyc'}
        self.assertEqual(actual,seen)
    def test_xaml_parse_and_named_controls(self):
        x=ET.parse(EXT/'resources/ui/Studio.xaml'); ET.parse(EXT/'resources/ui/Theme.xaml'); names={n.attrib.get('{http://schemas.microsoft.com/winfx/2006/xaml}Name') for n in x.iter()}
        self.assertTrue({'Navigation','ReportText','UnitsBox','ThemeBox','PresetBox','DiagnosticBox','SaveButton','ResetButton','CopyButton','ExportButton','CloseButton','SummaryText'}.issubset(names)); self.assertNotIn('GenerateButton',names)
    def test_ribbon(self):
        buttons=list(EXT.glob('*.tab/*.panel/*.pushbutton')); self.assertEqual(len(buttons),4)
        for b in buttons:
            ast.parse((b/'script.py').read_text()); self.assertTrue((b/'bundle.yaml').is_file()); self.assertEqual((b/'icon.png').read_bytes()[:8],b'\x89PNG\r\n\x1a\n')
    def test_launcher_targets(self):
        for mode in ('INSTALL','UPDATE','ROLLBACK'):
            self.assertIn('-Mode '+mode.lower(),(ROOT/(mode+'.bat')).read_text()); self.assertIn('installer\\Deploy.ps1',(ROOT/(mode+'.bat')).read_text())
    def test_approved_core_and_tests(self):
        import zipfile
        archive=ROOT/'releases/history/TECTRA_RoofStudio_00_RC02.zip'
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                rel=name.split('/',1)[1]
                if '/lib/tectra_roof/' in rel or rel.startswith('tests/') or rel=='project/MASTER_SPECIFICATION.md':
                    if rel.endswith('.py') or rel.endswith('.md'):
                        expected=z.read(name)
                        if rel=='tests/verify_release.py': expected=expected.replace(b'Unauthorized phase entry',b'Invalid phase-entry authorization association')
                        actual=(ROOT/rel).read_bytes()
                        if rel=='project/MASTER_SPECIFICATION.md': actual=actual[:len(expected)] # amendments append only
                        if rel.endswith('/contracts/project.py'):
                            expected=expected.replace(b'        for v in (system_id,component_id,module_id,operation_id): identifier(v)',b"        try: object.__getattribute__(self,'_data')\n        except AttributeError: pass\n        else: raise AttributeError('Component already initialized')\n        for v in (system_id,component_id,module_id,operation_id): identifier(v)").replace(b'components=property(lambda self:dict(self._components))',b'components=property(lambda self:dict((k,Component.from_dict(c.to_dict())) for k,c in self._components.items()))').replace(b'return tuple(c for k,c in sorted(self._components.items()) if c.module_id==module_id)',b'return tuple(Component.from_dict(c.to_dict()) for k,c in sorted(self._components.items()) if c.module_id==module_id)')
                        self.assertEqual(actual,expected,rel)
