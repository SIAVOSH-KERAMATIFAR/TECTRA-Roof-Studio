"""Read the actual deployment-produced evidence, never fabricate installation evidence."""
import sys
from pathlib import Path
target,local,review=map(Path,sys.argv[1:])
sys.path.insert(0,str(target/'lib'))
from tectra_roof.core.candidate_authorization import assert_installed_candidate
from tectra_roof.ui.errors import compatibility_evidence
assert_installed_candidate(str(target),'0.3.0',str(local))
e=compatibility_evidence(str(local))
if e['status']!='installed' or e['workflow_probe']!='PASS' or e['native_regression']!='PASS':
    raise ValueError('Missing actual complete deployment evidence')
try:
    assert_installed_candidate(str(review),'0.3.0',str(local))
except RuntimeError:
    print('PASS review-only payload rejected with installed evidence')
else:
    raise ValueError('Review-only payload passed runtime gate')
print('PASS installed payload and real compatibility evidence match')
