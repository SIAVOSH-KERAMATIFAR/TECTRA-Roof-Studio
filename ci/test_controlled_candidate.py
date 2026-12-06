"""Synthetic positive/negative authorization tests. No approved artifact is published."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from controlled_candidate import decision, prepare, read, sha, extract_review
from build_candidate import EXT, AUTH, VERSION

class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.row={'id':'synthetic-test','authority':'independent_management','phase':'01','decision':'review',
          'release_version':VERSION,'installation_authorized':True,'conditions':{'no_installation':False},
          'scope':'controlled_disposable_project','source_commit':'a'*40,'review_archive_sha256':'b'*64,
          'review_marker_sha256':'c'*64,'source':'https://github.com/SIAVOSH-KERAMATIFAR/TECTRA-Roof-Studio/pull/1#issuecomment-1'}
    def check(self,rows): return decision(rows,'a'*40,'b'*64,'c'*64)
    def test_exact(self): self.assertEqual(self.check([self.row]),self.row)
    def test_absence(self): self.assertRaises(ValueError,self.check,[])
    def test_revoke(self):
        revoked=dict(self.row,id='revoke',decision='revise',installation_authorized=False)
        self.assertRaises(ValueError,self.check,[self.row,revoked])
    def test_stale(self):
        newer=dict(self.row,id='newer',source_commit='d'*40)
        self.assertRaises(ValueError,self.check,[self.row,newer])
    def test_mismatch(self):
        for k,v in [('review_marker_sha256','d'*64),('review_archive_sha256','d'*64),('authority','developer'),('installation_authorized',1),('scope','production')]:
            self.assertRaises(ValueError,self.check,[dict(self.row,**{k:v})])
    def test_duplicate(self): self.assertRaises(ValueError,self.check,[self.row,self.row])

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(DecisionTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful(): sys.exit(1)
    if len(sys.argv)>1:
        review=Path(sys.argv[1]); dest=Path(sys.argv[2])
        with tempfile.TemporaryDirectory() as t:
            original=Path(t)/'review'; extract_review(review,original)
            ledger=read(original/'project/MANAGEMENT_DECISIONS.json')
            release=read(original/'releases/RELEASE_MANIFEST.json')
            row=DecisionTests(); row.setUp(); decision_row=dict(row.row,source_commit=release['source_commit'],
                  review_archive_sha256=sha(review),review_marker_sha256=sha(original/EXT/'tectra-install.json'))
            auth=prepare(review,ledger+[decision_row],dest)
            if read(dest/EXT/AUTH)!=auth: raise ValueError('Authorization readback mismatch')
            # Only authorization and marker changed inside actual installed extension.
            for p in (original/EXT).rglob('*'):
                if p.is_file() and p.relative_to(original/EXT).as_posix() not in (AUTH,'tectra-install.json'):
                    if p.read_bytes()!=(dest/EXT/p.relative_to(original/EXT)).read_bytes(): raise ValueError('Unexpected executable change')
        print('Synthetic controlled package validated; never publish or deploy to a real root.')
