"""Regression for candidate-only manifest canonicalization; no Windows skip."""
import hashlib
import tempfile
import unittest
from pathlib import Path
import verify_release as vr

class CandidateManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'alias').mkdir()
        self.payload=self.root/'payload.txt'
        self.payload.write_bytes(b'original')
        self.manifest=self.root/'manifest'
        self.line=hashlib.sha256(self.payload.read_bytes()).hexdigest()+'  payload.txt\n'
        self.manifest.write_bytes(self.line.encode('ascii'))

    def test_noncanonical_root_valid(self):
        self.assertEqual(vr.verify_checksums(self.root/'alias'/'..','manifest'),1)
        self.assertEqual(vr.verify_checksums(self.root,'manifest'),1)

    def test_modified_bytes_rejected(self):
        self.payload.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'Checksum mismatch'):
            vr.verify_checksums(self.root,'manifest')

    def test_unlisted_file_rejected(self):
        (self.root/'extra').write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError,'Manifest inventory mismatch'):
            vr.verify_checksums(self.root,'manifest')

    def test_missing_file_rejected(self):
        self.payload.unlink()
        with self.assertRaisesRegex(ValueError,'Checksum mismatch'):
            vr.verify_checksums(self.root,'manifest')

    def test_duplicate_entry_rejected(self):
        self.manifest.write_bytes((self.line*2).encode('ascii'))
        with self.assertRaisesRegex(ValueError,'Duplicate manifest entry'):
            vr.verify_checksums(self.root,'manifest')

    def test_manifest_self_listing_rejected(self):
        digest=hashlib.sha256(self.manifest.read_bytes()).hexdigest()
        self.manifest.write_bytes((self.line+digest+'  manifest\n').encode('ascii'))
        with self.assertRaisesRegex(ValueError,'Manifest cannot list itself'):
            vr.verify_checksums(self.root,'manifest')

    def test_escape_rejected(self):
        self.manifest.write_bytes((self.line.replace('payload.txt','../payload.txt')).encode('ascii'))
        with self.assertRaisesRegex(ValueError,'Unsafe relative path'):
            vr.verify_checksums(self.root,'manifest')
