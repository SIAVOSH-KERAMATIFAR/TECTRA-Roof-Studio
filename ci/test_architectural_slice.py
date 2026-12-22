"""Temporary development integration only. Never installs or writes a release marker."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
import json
import ast
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
DEV=ROOT/'development/a007'
BASE=ROOT/'TECTRA_RoofStudio/TECTRA_RoofStudio.extension'
OVERLAY=DEV/'overlay/TECTRA_RoofStudio.extension'
def main():
    auth=json.loads((DEV/'authorization.json').read_text(encoding='utf-8'))
    if auth['development_phases']!=list(range(2,12)) or auth['installation_authorized'] is not False or auth['release_approved'] is not False:
        raise RuntimeError('Invalid development-only authorization')
    with tempfile.TemporaryDirectory(prefix='tectra-a007-ci-') as tmp:
        target=Path(tmp)/BASE.name
        shutil.copytree(BASE,target)
        for p in OVERLAY.rglob('*'):
            if not p.is_file(): continue
            rel=p.relative_to(OVERLAY)
            if p.is_symlink() or (target/rel).exists():
                raise RuntimeError('Overlay cannot overwrite original baseline: '+str(rel))
            if p.suffix=='.py': ast.parse(p.read_bytes(),filename=str(rel))
            if p.suffix=='.xaml': ET.parse(p)
            (target/rel).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,target/rel)
        sys.path.insert(0,str(target/'lib'))
        os.environ['TECTRA_A007_TEST_EXTENSION']=str(target)
        suite=unittest.defaultTestLoader.discover(str(DEV/'tests'),pattern='test_*.py')
        result=unittest.TextTestRunner(verbosity=2).run(suite)
        if result.testsRun==0 or result.skipped or not result.wasSuccessful(): return 1
        print('A007 development integration tests passed; not Revit runtime evidence.')
        return 0
if __name__=='__main__': sys.exit(main())
