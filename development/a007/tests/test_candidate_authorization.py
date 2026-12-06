import unittest
from tectra_roof.core.candidate_authorization import validate_authorization

class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        # Synthetic only; this record is never written to a real candidate.
        self.record={'schema':1,'version':'0.3.0','source_commit':'a'*40,'installation_authorized':True,
                     'authority':'independent_management','decision_id':'fixture','scope':'controlled_disposable_project',
                     'review_archive_sha256':'c'*64,'review_marker_sha256':'d'*64,
                     'decision_url':'https://github.com/SIAVOSH-KERAMATIFAR/TECTRA-Roof-Studio/pull/1#issuecomment-1'}
        self.evidence={'status':'installed','version':'0.3.0','installed_marker_sha256':'b'*64}
    def validate(self): validate_authorization(self.record,'0.3.0','b'*64,self.evidence)
    def test_synthetic_valid_record(self): self.validate()
    def test_development_blocked(self):
        self.record['installation_authorized']=False
        self.assertRaises(RuntimeError,self.validate)
    def test_wrong_payload(self):
        self.evidence['installed_marker_sha256']='c'*64
        self.assertRaises(RuntimeError,self.validate)
    def test_stale_evidence(self):
        self.evidence['status']='blocked'
        self.assertRaises(RuntimeError,self.validate)
    def test_false_authority(self):
        self.record['authority']='developer'
        self.assertRaises(RuntimeError,self.validate)
    def test_wrong_version(self):
        self.record['version']='0.2.6'
        self.assertRaises(RuntimeError,self.validate)
