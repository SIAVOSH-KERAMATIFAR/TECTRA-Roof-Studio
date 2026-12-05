"""Run all available migrated offline regressions against the real candidate."""
import os
import sys
import unittest
from pathlib import Path
root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root/'TECTRA_RoofStudio.extension/lib'))
# Historical core and UI contracts are unchanged except explicitly disclosed version.
# The separate native fixture job executes PowerShell tests without skipping.
suite=unittest.TestSuite()
for pattern in ('test_core.py','test_phase01.py'):
    suite.addTests(unittest.defaultTestLoader.discover(str(root/'tests'),pattern=pattern))
suite.addTests(unittest.defaultTestLoader.discover(str(root/'tests/a007'),pattern='test_*.py'))
result=unittest.TextTestRunner(verbosity=2).run(suite)
if result.testsRun==0 or result.skipped or not result.wasSuccessful(): sys.exit(1)
print('Integrated actual candidate offline regressions passed:',result.testsRun)
