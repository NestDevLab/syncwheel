"""File-proof ACL policy, reversible fingerprints and prepared permissions."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_syncwheel as fixtures
from posix_acl_fixtures import ACCESS, DEFAULT, ACL_SUPPORTED, acl_bytes


class PosixAclTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SyncwheelFixtureTest().load_syncwheel_module()
        import syncwheel_retire_copy
        cls.proof = syncwheel_retire_copy

    def test_xattr_allow_list(self):
        for names in ([], [ACCESS], [DEFAULT], [ACCESS, DEFAULT]):
            with self.subTest(names=names), patch('os.listxattr', return_value=names), patch(
                    'os.getxattr', return_value=b'raw acl'):
                self.assertEqual(self.proof.acl_metadata(Path('fixture')),
                                 {name: b'raw acl'.hex() for name in names})
        for name in ('user.test', 'trusted.test', 'security.capability', 'security.selinux'):
            with self.subTest(name=name), patch('os.listxattr', return_value=[ACCESS, name]):
                with self.assertRaisesRegex(self.proof.SyncwheelError, 'unsupported extended attributes'):
                    self.proof.acl_metadata(Path('fixture'))

    @unittest.skipUnless(ACL_SUPPORTED, 'filesystem lacks POSIX ACL xattrs')
    def test_acl_fingerprint_and_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / 'source', Path(tmp) / 'target'
            source.write_bytes(b'content')
            original, _ = self.proof.observed_file(source)
            self.assertNotIn('acl', original)
            os.setxattr(source, ACCESS, acl_bytes())
            original, raw = self.proof.observed_file(source)
            self.assertEqual(original['acl'], {ACCESS: acl_bytes().hex()})
            self.proof.install_bytes(target, raw, 0o640, acl=original['acl'])
            self.assertEqual(os.getxattr(target, ACCESS), acl_bytes())
            os.setxattr(source, ACCESS, acl_bytes(0))
            changed, _ = self.proof.observed_file(source)
            self.assertEqual(original['stat'], changed['stat'])
            self.assertNotEqual(self.proof.moved_key(original), self.proof.moved_key(changed))

    @unittest.skipUnless(ACL_SUPPORTED, 'filesystem lacks POSIX ACL xattrs')
    def test_install_does_not_inherit_new_access_when_source_has_no_acl(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.setxattr(tmp, DEFAULT, acl_bytes(directory=True))
            target = Path(tmp) / 'target'
            self.proof.install_bytes(target, b'content', 0o640, acl={})
            self.assertNotIn(ACCESS, os.listxattr(target))
            self.assertEqual(target.stat().st_mode & 0o777, 0o640)

    @unittest.skipUnless(ACL_SUPPORTED, 'filesystem lacks POSIX ACL xattrs')
    def test_install_refuses_acl_that_would_change_replacement_git_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(self.proof.SyncwheelError, 'replacement executable mode'):
                self.proof.install_bytes(Path(tmp) / 'prepared', b'content', 0o755,
                                         acl={ACCESS: acl_bytes().hex()})

    @unittest.skipUnless(ACL_SUPPORTED, 'filesystem lacks POSIX ACL xattrs')
    def test_parent_acl_drift_and_non_acl_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'nested').mkdir()
            with self.proof.checked_parent(root, 'nested/file') as (_, _, keys):
                self.assertTrue(all(len(key) == 5 for key in keys))
            os.setxattr(root, DEFAULT, acl_bytes())
            with self.assertRaisesRegex(self.proof.SyncwheelError, 'parent directory identity changed'):
                with self.proof.checked_parent(root, 'nested/file', keys):
                    self.fail('changed ACL accepted')
            # The root must be checked too, not just the immediate parent.
            os.setxattr(root, 'user.test', b'opaque')
            with self.assertRaisesRegex(self.proof.SyncwheelError, 'unsupported extended attributes'):
                with self.proof.checked_parent(root, 'nested/file'):
                    self.fail('opaque xattr accepted')
