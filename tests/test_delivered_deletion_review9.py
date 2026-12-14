"""Round-nine regressions; every repository and proc tree is disposable."""

import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

import test_delivered_worktrees as fixtures
import syncwheel as api
import syncwheel_delivered as retirement
from syncwheel_delivered_checks import checkout_bytes_hold
from syncwheel_retired_snapshot import snapshot_path


OLD = {'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'}


class DeletionRoundNineTest(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.DeliveredTest(); self.c.setUp(); self.addCleanup(self.c.doCleanups)


    def delete(self, c=None):
        c = c or self.c
        return c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)


    def test_b2_reused_inode_never_removes_another_administration(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_after_folder_deleted': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        admin = Path(operation['admin']); shutil.rmtree(admin)
        other = c.repo / 'elsewhere' / path.name
        c.g(c.repo, 'worktree', 'add', '-q', '--detach', str(other), 'main')
        self.assertEqual(Path(c.g(other, 'rev-parse', '--absolute-git-dir')), admin)
        (other / 'foreign').write_text('new unique work'); c.g(other, 'add', '.'); c.g(other, 'commit', '-qm', 'foreign work')
        head = c.g(other, 'rev-parse', 'HEAD'); real = Path.lstat
        def reused(entry, *args, **kwargs):
            info = real(entry, *args, **kwargs)
            if entry == admin:
                return SimpleNamespace(st_dev=operation['admin_identity'][0], st_ino=operation['admin_identity'][1], st_mode=info.st_mode)
            return info
        with mock.patch.object(Path, 'lstat', reused): result = self.delete()
        self.assertEqual(result['failures'], [], result); self.assertTrue(admin.exists())
        c.g(c.repo, 'gc', '--prune=now'); self.assertEqual(c.g(other, 'rev-parse', 'HEAD'), head)


    def test_b2_interrupted_private_admin_removal_ignores_a_reused_public_name(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        private = snapshot_path(operation).with_suffix('.admin')
        def stop(stage):
            if stage == 'delivered_during_admin_delete':
                (private / 'gitdir').unlink(); raise RuntimeError('partial administration deletion')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        other = c.repo / 'elsewhere' / path.name
        c.g(c.repo, 'worktree', 'add', '-q', '--detach', str(other), 'main')
        admin = Path(c.g(other, 'rev-parse', '--absolute-git-dir'))
        self.assertEqual(admin, Path(operation['admin']))
        result = self.delete()
        self.assertTrue(result['failures']); self.assertTrue(private.exists()); self.assertTrue(admin.exists())
        self.assertIn('left untouched', result['failures'][0]['remedy'])
        retained = private.with_suffix('.unverified-admin'); private.rename(retained)
        self.assertEqual(self.delete()['failures'], []); self.assertTrue(retained.exists()); self.assertTrue(admin.exists())
        self.assertEqual(c.g(other, 'rev-parse', '--show-toplevel'), str(other))


    def test_b3_process_only_filter_ident_and_encoding_compare_checkout_bytes(self):
        c = self.c; path = c.worktree()
        (path / '.gitattributes').write_text('identity.txt ident\nencoded.txt working-tree-encoding=UTF-16\n')
        (path / 'identity.txt').write_text('$Id$\n')
        (path / 'encoded.txt').write_bytes('text\n'.encode('utf-16'))
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'attributes', env=OLD)
        # Git status normalises these bytes; the strict checkout proof must not.
        self.assertEqual(checkout_bytes_hold(path, retirement.git)['code'], 'filtered_working_bytes')
        c.g(path, 'checkout-index', '--force', 'identity.txt')
        real_run = retirement.subprocess.run
        c.g(path, 'config', 'filter.fixture.process', 'fixture-process')
        (path / '.gitattributes').write_text('identity.txt filter=fixture\n')
        real_git = retirement.git
        def attributes(command, *args, **kwargs):
            if 'check-attr' in command:
                return SimpleNamespace(returncode=0, stdout=b'identity.txt\0filter\0fixture\0')
            if 'cat-file' in command and '--filters' in command:
                return SimpleNamespace(returncode=0, stdout=b'clean checkout\n')
            return real_run(command, *args, **kwargs)
        with mock.patch('syncwheel_delivered_checks.subprocess.run', side_effect=attributes):
            self.assertEqual(checkout_bytes_hold(path, real_git)['code'], 'filtered_working_bytes')


    def test_b3_encoding_attribute_preserves_non_checkout_bytes(self):
        c = self.c; path = c.worktree()
        (path / '.gitattributes').write_text('encoded.txt working-tree-encoding=UTF-16\n')
        (path / 'encoded.txt').write_bytes(b'\xfe\xff' + 'text\n'.encode('utf-16-be'))
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'encoded source', env=OLD)
        self.assertEqual(checkout_bytes_hold(path, retirement.git)['code'], 'filtered_working_bytes')


    def test_b2_missing_owned_lock_names_the_native_lock_recovery(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_after_folder_deleted': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        c.g(c.repo, 'worktree', 'unlock', operation['destination'])
        result = self.delete()
        self.assertIn('git worktree lock --reason', result['failures'][0]['remedy'])
        c.g(c.repo, 'worktree', 'lock', '--reason', operation['lock'], operation['destination'])
        self.assertEqual(self.delete()['failures'], [])


    def test_m1_administrative_refresh_is_retained_conservatively(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        c.g(c.repo, 'gc'); c.g(c.repo, 'reflog', 'expire', '--all'); c.g(Path(operation['destination']), 'status')
        result = self.delete(); self.assertTrue(result['failures']); self.assertEqual(result['deleted'], [])
        self.assertTrue(Path(operation['destination']).exists())
        self.assertIn('restore-retired', result['failures'][0]['remedy'])


    def test_m1_changed_index_is_a_strict_hold(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        saved = Path(operation['destination']); (saved / 'feature').write_text('staged only')
        c.g(saved, 'add', 'feature'); (saved / 'feature').write_text('feature\n')
        result = self.delete(); self.assertTrue(result['failures']); self.assertTrue(saved.exists())


    def test_m2_non_exact_editor_message_remains_held(self):
        c = self.c; path = c.worktree()
        c.g(path, 'commit', '--amend', '-qm', 'previous message', env=OLD)
        c.g(path, 'commit', '--amend', '-qm', 'current message', env=OLD); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'COMMIT_EDITMSG').write_text('previous message\n# editor help\n# ------------------------ >8 ------------------------\nignored editor text\n')
        operation = c.aside(grace=0); result = self.delete()
        self.assertEqual(result['failures'][0]['code'], 'administration_unknown')
        self.assertTrue(Path(operation['destination']).exists())
        self.assertIn('COMMIT_EDITMSG', result['failures'][0]['remedy'])


    def test_m3_unproven_sparse_absences_remain_held(self):
        c = self.c; path = c.worktree()
        for name in ('keep', 'omit'):
            directory = path / name; directory.mkdir(); (directory / 'file').write_text('tracked')
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'directories', env=OLD)
        c.g(path, 'sparse-checkout', 'set', 'keep'); c.merge(path)
        self.assertFalse((path / 'omit/file').exists())
        operation = c.aside(grace=0); result = self.delete()
        self.assertTrue(result['failures']); self.assertTrue(Path(operation['destination']).exists())
        self.assertIn('restore-retired', result['failures'][0]['remedy'])


    def test_m4_numbered_mypy_sqlite_caches_are_recognised(self):
        import sqlite3
        c = self.c; path = c.worktree()
        with (path / '.gitignore').open('a') as stream: stream.write('.mypy_cache/\n')
        c.g(path, 'add', '.gitignore'); c.g(path, 'commit', '-qm', 'ignore cache', env=OLD); c.merge(path)
        root = path / '.mypy_cache/3.13'; root.mkdir(parents=True)
        for name in ('cache.db', 'cache.42.db'):
            with sqlite3.connect(root / name) as database: database.execute('create table fixture (value text)')
        c.aside(grace=0); result = self.delete(); self.assertEqual(result['failures'], [], result)


    def test_m5_virtual_node_modules_without_simple_proof_stays_held(self):
        c = self.c; path = c.worktree(); c.merge(path)
        root = path / 'node_modules'; package = root / '.pnpm/library@1/node_modules/library'
        package.mkdir(parents=True); (package / 'package.json').write_text('{}')
        virtual = root / '.pnpm/node_modules'; virtual.mkdir(); (virtual / 'library').symlink_to('../library@1/node_modules/library')
        (root / '.pnpm-workspace-state.1.json').write_text('{"version":1}')
        operation = c.aside(grace=0); result = self.delete()
        self.assertEqual(result['failures'][0]['code'], 'ignored_content')
        self.assertTrue(Path(operation['destination']).exists())


    def test_messages_deinitialized_submodule_is_named(self):
        c = self.c; path = c.worktree(); c.submodule(path)
        c.g(path, 'submodule', 'deinit', '-f', 'module'); c.merge(path)
        c.aside(grace=0); result = self.delete()
        self.assertEqual(result['failures'][0]['code'], 'submodule_deinitialized')
        self.assertIn('deinitialized submodule', result['failures'][0]['remedy'])


    def test_messages_started_deletion_prints_forward_recovery(self):
        c = self.c; path = c.worktree(); c.merge(path); c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_after_delete_started': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        listing = c.cli('worktree', 'list')
        self.assertIn('syncwheel gc --apply --delivered', listing)
        self.assertNotIn('syncwheel worktree restore-retired', listing)


    def test_docs_preserve_cache_deletion_and_normalisation_boundaries(self):
        contract = Path(api.__file__).parents[1] / 'docs/design/housekeeping-after-merge.md'
        text = ' '.join(contract.read_text().split())
        self.assertIn('Files a person places inside recognised node_modules', text)
        self.assertIn('can be deleted in phase 2', text)
        self.assertIn('line-ending-only differences are not compared byte for byte', text)
        self.assertIn('Only an explicitly named `worktree release <lane> --apply`', text)

    def test_b2_private_custody_without_surviving_ownership_witness_is_kept(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        private = snapshot_path(operation).with_suffix('.admin')
        def stop(stage):
            if stage == 'delivered_during_admin_delete':
                (private / 'gitdir').unlink(); (private / 'locked').unlink()
                raise RuntimeError('interrupted after witnesses disappeared')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        before = {str(file.relative_to(private)): file.read_bytes() for file in private.rglob('*') if file.is_file()}
        result = self.delete()
        self.assertEqual(result['deleted'], []); self.assertTrue(private.exists())
        self.assertIn('ownership is unproven', result['failures'][0]['remedy'])
        self.assertIn('mv -T --no-clobber', result['failures'][0]['remedy'])
        self.assertEqual(before, {str(file.relative_to(private)): file.read_bytes() for file in private.rglob('*') if file.is_file()})

    def test_m2_literal_empty_editor_message_is_obviously_disposable(self):
        c = self.c; path = c.worktree(); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'COMMIT_EDITMSG').write_text('  \n')
        c.aside(grace=0); result = self.delete()
        self.assertEqual(result['failures'], [], result)

    def test_m5_valid_pnpm_workspace_json_uses_the_small_metadata_rule(self):
        c = self.c; path = c.worktree(); c.merge(path)
        package = path / 'node_modules/library'; package.mkdir(parents=True)
        (package / 'package.json').write_text('{}')
        (path / 'node_modules/.pnpm-workspace-state.1.json').write_text('{"version":1}')
        c.aside(grace=0); result = self.delete()
        self.assertEqual(result['failures'], [], result)
