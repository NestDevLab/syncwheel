"""Stack sync records the shared manifest and can finish a sync left uncommitted."""
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import unittest

import test_syncwheel as fixtures


MANIFEST = '.syncwheel/manifest.json'


class StackSyncControlCommitTest(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.SyncwheelFixtureTest()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.repo = self.f.repo
        self.module = self.f.load_syncwheel_module()
        self.manifest = self.repo / MANIFEST
        self.bin_dir = self.f.tmp / 'bin'
        self.bin_dir.mkdir()
        self.write_script(self.bin_dir / 'syncwheel', 'exec ' + shlex.join([
            sys.executable, str(fixtures.CLI)]) + ' "$@"')
        self.env = {
            'SYNCWHEEL_UPDATE_MODE': 'off', 'PYTHONDONTWRITEBYTECODE': '1',
            'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
            'PATH': str(self.bin_dir) + os.pathsep + os.environ['PATH'],
        }
        self.git('switch', '-q', 'main')
        data = self.f.read_manifest()
        data.update(version=2, syncwheel_tracking='git-tracked',
                    syncwheel_worktree_root='var/syncwheel', stacks=[])
        data['coordination'] = {'mode': 'disabled', 'id': 'default', 'remote': 'origin',
                                'state_branch': 'syncwheel/state/default'}
        data['defaults'].update(publication_remote='origin')
        data['integration'].update(branch='main-integration', stacks=[], strategy='cherry-pick')
        self.manifest.write_text(json.dumps(data))
        normalized, _ = self.module.load_manifest(self.repo, self.manifest)
        self.manifest.write_text(json.dumps(normalized, indent=2) + '\n')
        self.module.ensure_syncwheel_metadata_excluded(self.repo, 'git-tracked', 'var/syncwheel')
        self.git('add', '-f', MANIFEST, '.gitignore')
        self.git('commit', '-qm', 'Track shared control')
        self.base = self.git('rev-parse', 'HEAD')
        self.git('switch', '-qc', 'main-integration')
        self.origin = self.f.tmp / 'origin.git'
        self.git('clone', '--bare', '-q', self.repo, self.origin)
        self.git('remote', 'add', 'origin', self.origin)
        self.first = self.commit_on('Source change', self.base)
        self.cli('hooks', 'install', '--apply')
        for stack in ('s1', 's2'):
            self.cli('stack', 'create', stack, self.first, '--base', self.base,
                     '--branch', f'pr/{stack}', '--target-remote', 'origin', '--target-branch', 'main')
            self.move(stack, self.first)
        self.cli('stack', 'push', 's1')
        self.second = self.advance('s1', self.first)
        self.assertEqual(self.status(), '')

    @staticmethod
    def write_script(path, body):
        path.write_text('#!/bin/sh\n' + body + '\n')
        path.chmod(0o755)

    def git(self, *args, cwd=None, check=True):
        return subprocess.run(['git', *map(str, args)], cwd=cwd or self.repo,
                              env={**os.environ, **self.env}, text=True,
                              capture_output=True, check=check).stdout.strip()

    def cli(self, *args, expected=0):
        return self.f.run_cli(*map(str, args), expected=expected, extra_env=self.env)

    def commit_on(self, message, parent):
        """Create a one-file commit without touching a checkout."""
        blob = subprocess.run(['git', 'hash-object', '-w', '--stdin'], cwd=self.repo, input=message + '\n',
                              env={**os.environ, **self.env}, text=True, capture_output=True, check=True).stdout.strip()
        index = self.f.tmp / 'commit-index'
        environment, self.env = self.env, {**self.env, 'GIT_INDEX_FILE': str(index)}
        try:
            self.git('read-tree', parent)
            name = message.lower().replace(' ', '-') + '.txt'
            self.git('update-index', '--add', '--cacheinfo', f'100644,{blob},{name}')
            tree = self.git('write-tree')
        finally:
            self.env = environment
            index.unlink(missing_ok=True)
        return self.git('commit-tree', tree, '-p', parent, '-m', message)

    def advance(self, stack, parent, message='Second source change'):
        tip = self.commit_on(message, parent)
        self.move(stack, tip)
        return tip

    def move(self, stack, tip):
        with self.module.ref_move_authorization(self.repo) as nonce:
            environment, self.env = self.env, {**self.env, self.module.MANAGED_REF_MOVE_AUTH_ENV: nonce}
            try:
                self.git('update-ref', f'refs/heads/pr/{stack}', tip)
            finally:
                self.env = environment

    def status(self):
        return self.git('status', '--porcelain')

    def commits(self, stack='s1'):
        return next(item for item in self.f.read_manifest()['stacks'] if item['id'] == stack)['commits']

    def stuck(self, stack='s1'):
        fixtures.uncommitted_stack_sync(self.module, self.repo, stack)
        self.assertEqual(self.git('diff', '--name-only'), MANIFEST)

    def snapshot(self):
        ledger = self.module.ledger_root(self.repo, self.manifest)
        return {
            'refs': self.git('for-each-ref'), 'manifest': self.manifest.read_bytes(),
            'index': self.git('ls-files', '--stage', '-v'), 'status': self.git('status', '--porcelain'),
            'ledger': {path.name: path.read_bytes() for path in ledger.rglob('*') if path.is_file()},
        }

    def refuse_unchanged(self, *args):
        before = self.snapshot()
        result = self.cli(*args, expected=2)
        self.assertEqual(self.snapshot(), before)
        return result.stderr

    def assert_control_commit(self, parent):
        self.assertEqual(self.git('rev-parse', 'HEAD^'), parent)
        self.assertEqual(self.git('diff', '--name-only', 'HEAD^', 'HEAD'), MANIFEST)
        self.assertEqual(self.git('diff', '--name-only', 'HEAD', '--', MANIFEST), '')
        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')

    def test_sync_on_a_published_stack_keeps_every_later_command_usable(self):
        head = self.git('rev-parse', 'HEAD')
        refs = self.git('for-each-ref', '--exclude=refs/heads/main-integration')

        self.cli('stack', 'sync', 's1')

        self.assertEqual(self.commits(), [self.first, self.second])
        self.assert_control_commit(head)
        self.assertEqual(self.status(), '')
        self.assertEqual(self.git('for-each-ref', '--exclude=refs/heads/main-integration'), refs)
        self.cli('stack', 'sync', 's1')
        self.cli('stack', 'push', 's1')
        self.assertEqual(self.git('--git-dir', self.origin, 'rev-parse', 'pr/s1'), self.second)
        third = self.commit_on('Third source change', self.second)
        self.cli('stack', 'add', 's1', third)
        self.cli('stack', 'set', 's1', f'{self.base}..{self.second}')
        self.assertEqual(self.status(), '')

    def test_sync_without_new_commits_adds_no_commit(self):
        head = self.git('rev-parse', 'HEAD')
        self.cli('stack', 'sync', 's2')
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(self.status(), '')

    def test_sync_commits_only_the_manifest_beside_product_changes(self):
        head = self.git('rev-parse', 'HEAD')
        product = self.repo / 'alpha.txt'
        product.write_text('unrelated edit\n')
        product.chmod(0o755)
        (self.repo / 'untracked.txt').write_text('unrelated file\n')
        ignored = [(self.repo / name).read_bytes() for name in ('.gitignore', '.git/info/exclude')]
        entries = [row for row in self.git('ls-files', '--stage').splitlines() if MANIFEST not in row]

        self.cli('stack', 'sync', 's1')

        self.assert_control_commit(head)
        self.assertEqual(product.read_text(), 'unrelated edit\n')
        self.assertTrue(product.stat().st_mode & 0o100)
        self.assertEqual(sorted(self.status().split()), ['??', 'M', 'alpha.txt', 'untracked.txt'])
        self.assertEqual([(self.repo / name).read_bytes() for name in ('.gitignore', '.git/info/exclude')], ignored)
        self.assertEqual([row for row in self.git('ls-files', '--stage').splitlines() if MANIFEST not in row], entries)

    def test_vetoed_control_commit_restores_the_manifest(self):
        hook = self.repo / '.git/hooks/commit-msg'
        self.write_script(hook, 'echo fixture veto >&2; exit 1')
        head, before = self.git('rev-parse', 'HEAD'), self.manifest.read_bytes()

        refused = self.cli('stack', 'sync', 's1', expected=2)

        self.assertIn('fixture veto', refused.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(self.manifest.read_bytes(), before)
        self.assertEqual(self.status(), '')
        event = self.module.load_ledger_events(self.repo, self.manifest)[-1]
        self.assertEqual(event['payload']['reason'], 'stack_sync_rollback')

        # A vetoed retry of an uncommitted sync must stay recoverable, or withdrawable.
        tip = self.advance('s2', self.first)
        self.stuck('s2')
        self.cli('stack', 'sync', 's2', expected=2)
        plan = json.loads(self.cli('manifest', 'recover-stack', 's2', '--reason', 'fixture').stdout)
        self.assertEqual(plan['sourceTip'], tip)
        self.git('restore', MANIFEST)
        self.stuck()
        self.cli('stack', 'sync', 's1', expected=2)
        self.assertEqual(self.git('diff', '--name-only'), MANIFEST)
        hook.unlink()
        self.cli('stack', 'sync', 's1')
        self.assert_control_commit(head)

    def test_unsafe_control_commit_refuses_before_writing(self):
        lock = self.repo / '.git/index.lock'
        lock.touch()
        self.assertIn('locked', self.refuse_unchanged('stack', 'sync', 's1'))
        lock.unlink()
        self.git('update-index', '--assume-unchanged', MANIFEST)
        self.assertIn('flagged Git index', self.refuse_unchanged('stack', 'sync', 's1'))
        self.git('update-index', '--no-assume-unchanged', MANIFEST)
        merge = self.repo / '.git/MERGE_HEAD'
        merge.write_text(self.first + '\n')
        self.assertIn('interrupted merge', self.refuse_unchanged('stack', 'sync', 's1'))
        merge.unlink()
        self.git('branch', 'elsewhere')
        self.git('symbolic-ref', 'HEAD', 'refs/heads/elsewhere')
        self.assertIn("only on integration branch 'main-integration'", self.refuse_unchanged('stack', 'sync', 's1'))

    def test_lane_manifest_copy_names_the_primary_command(self):
        lane = self.f.tmp / 'lane'
        self.git('worktree', 'add', '-q', '-b', 'lane', lane, 'main-integration')
        self.refuse_unchanged('stack', 'sync', 's1', '--repo', lane)
        self.assertEqual(self.git('status', '--porcelain', cwd=lane), '')
        # Older versions left such a copy modified; it holds nothing the primary sync needs.
        fixtures.uncommitted_stack_sync(self.module, lane, 's1')
        refused = self.refuse_unchanged('stack', 'sync', 's1', '--repo', lane)
        self.git('restore', MANIFEST, cwd=lane)
        self.assertEqual(self.git('status', '--porcelain', cwd=lane), '')
        self.run_named(refused, 'Use ')
        self.assertEqual(self.commits(), [self.first, self.second])

    def run_named(self, text, marker, end='\n'):
        command = shlex.split(text.split(marker, 1)[1].split(end, 1)[0])
        self.assertEqual(command[0], 'syncwheel')
        return self.cli(*command[1:])

    def test_every_refusal_of_a_published_stuck_sync_names_the_command_that_works(self):
        self.stuck()
        for command in (('stack', 'push', 's1'), ('stack', 'set', 's1', self.first),
                        ('stack', 'add', 's1', self.second), ('stack', 'sync', 's2')):
            with self.subTest(command=command):
                refused = self.refuse_unchanged(*command)
                self.assertIn("last recorded sync of stack 's1'", refused)
                # The stack is published, so its declaration cannot be withdrawn.
                self.assertNotIn('recover-stack', refused)
        head = self.git('rev-parse', 'HEAD')
        self.run_named(refused, 'Commit it with ', ', then retry')
        self.assert_control_commit(head)
        self.assertEqual(self.status(), '')
        self.assertEqual(self.commits(), [self.first, self.second])
        self.cli('stack', 'push', 's1')
        self.assertEqual(self.git('--git-dir', self.origin, 'rev-parse', 'pr/s1'), self.second)

    def test_unpublished_stuck_sync_offers_both_outcomes(self):
        self.advance('s2', self.first)
        self.stuck('s2')
        refused = self.refuse_unchanged('stack', 'push', 's2')
        self.run_named(refused, 'preview with ')
        self.run_named(refused, 'Commit it with ', ', then retry')
        self.assertEqual(self.status(), '')

    def test_moved_source_refuses_until_the_recorded_tip_returns(self):
        self.stuck()
        third = self.advance('s1', self.second, 'Third source change')
        refused = self.refuse_unchanged('stack', 'sync', 's1')
        self.assertIn(f'return the source branch to {self.second}', refused)
        self.assertNotIn('Commit it with', refused)
        self.move('s1', self.second)
        self.cli('stack', 'sync', 's1')
        self.move('s1', third)
        self.cli('stack', 'sync', 's1')
        self.assertEqual(self.commits(), [self.first, self.second, third])
        self.assertEqual(self.status(), '')

    def test_advanced_base_does_not_block_the_retry(self):
        manifest = self.f.read_manifest()
        manifest['stacks'][0]['base'] = 'origin/main'
        self.manifest.write_text(json.dumps(manifest, indent=2) + '\n')
        with self.module.ref_move_authorization(self.repo) as nonce:
            self.env[self.module.MANAGED_REF_MOVE_AUTH_ENV] = nonce
            self.git('commit', '-qam', 'Use a symbolic base')
            del self.env[self.module.MANAGED_REF_MOVE_AUTH_ENV]
        self.git('fetch', '-q', 'origin')
        self.stuck()
        self.git('update-ref', 'refs/remotes/origin/main', self.first)
        self.cli('stack', 'sync', 's1')
        self.assertEqual(self.commits(), [self.second])
        self.assertEqual(self.status(), '')

    def test_retry_refuses_anything_but_the_recorded_sync(self):
        self.stuck()
        recorded = self.manifest.read_bytes()

        def edit(change):
            data = json.loads(recorded)
            change(data)
            self.manifest.write_text(json.dumps(data, indent=2) + '\n')

        def title(data):
            data['stacks'][0]['title'] = 'manual edit'

        def drop(data):
            data['stacks'][0]['commits'].pop(0)

        for change in (title, drop):
            with self.subTest(change=change.__name__):
                edit(change)
                refused = self.refuse_unchanged('stack', 'sync', 's1')
                self.assertIn('edited after its last recorded stack sync', refused)
                self.assertNotIn('Commit it with', refused)
        with self.subTest(change='formatting'):
            self.manifest.write_bytes(recorded + b'\n')
            self.assertIn('native serialization', self.refuse_unchanged('stack', 'sync', 's1'))
        self.manifest.write_bytes(recorded)
        with self.subTest(change='file mode'):
            mode = self.manifest.stat().st_mode
            self.manifest.chmod(0o755)
            self.assertIn('file mode changed from 100644 to 100755', self.refuse_unchanged('stack', 'sync', 's1'))
            self.manifest.chmod(mode)
        with self.subTest(change='other tracked file'):
            (self.repo / 'alpha.txt').write_text('unrelated edit\n')
            edit(title)
            # Setting files aside cannot help while the manifest itself is unproven.
            self.assertNotIn('stash', self.refuse_unchanged('stack', 'sync', 's1'))
            self.manifest.write_bytes(recorded)
            refused = self.refuse_unchanged('stack', 'sync', 's1')
            command = shlex.split(refused.split('set them aside first with ', 1)[1].split('. manifest', 1)[0])
            self.assertEqual(command[-2:], ['--', 'alpha.txt'])
            self.git(*command[1:])
        with self.subTest(change='staged product'):
            (self.repo / 'staged.txt').write_text('staged\n')
            self.git('add', 'staged.txt')
            self.assertIn('unrelated staged paths: staged.txt', self.refuse_unchanged('stack', 'sync', 's1'))
            self.git('rm', '-q', '--cached', 'staged.txt')
        with self.subTest(change='staged manifest'):
            self.git('add', MANIFEST)
            self.assertIn('unrelated staged paths', self.refuse_unchanged('stack', 'sync', 's1'))
            self.git('restore', '--staged', MANIFEST)
        self.cli('stack', 'sync', 's1')
        self.git('stash', 'pop')
        self.assertEqual((self.repo / 'alpha.txt').read_text(), 'unrelated edit\n')
        self.assertEqual(self.git('diff', '--name-only'), 'alpha.txt')

    def set_policy(self, policy):
        data = self.f.read_manifest()
        data.pop('syncwheel_tracking')
        if policy:
            data['syncwheel_tracking'] = policy
        self.manifest.write_text(json.dumps(data, indent=2) + '\n')
        with self.module.ref_move_authorization(self.repo) as nonce:
            self.env[self.module.MANAGED_REF_MOVE_AUTH_ENV] = nonce
            self.git('commit', '-qam', 'Change tracking policy')
            del self.env[self.module.MANAGED_REF_MOVE_AUTH_ENV]

    def assert_tracked_manifest_without_shared_policy(self, policy, shown):
        self.set_policy(policy)
        self.assertIn(f'syncwheel_tracking is {shown}', self.refuse_unchanged('stack', 'sync', 's1'))
        self.stuck()
        for command in ('push', 'sync'):
            refused = self.refuse_unchanged('stack', command, 's1')
            self.assertIn(f'syncwheel_tracking is {shown}', refused)
            self.assertNotIn('syncwheel stack sync', refused)
        self.run_named(refused, 'commit that policy with ', '. If ')
        self.assertEqual(self.status(), 'A  .syncwheel/manifests/README.md')
        unstage = shlex.split(refused.split('unstage it with ', 1)[1].split('. Then retry', 1)[0])
        self.git(*unstage[1:])
        self.cli('stack', 'sync', 's1')
        self.cli('stack', 'push', 's1')
        self.assertEqual(self.commits(), [self.first, self.second])
        self.assertEqual(self.git('diff', '--name-only', 'HEAD'), '')

    def test_tracked_manifest_with_missing_policy_names_the_policy_command(self):
        self.assert_tracked_manifest_without_shared_policy(None, 'not set')

    def test_tracked_manifest_with_local_only_policy_names_the_policy_command(self):
        self.assert_tracked_manifest_without_shared_policy('local-only', 'local-only')

    def test_kill_before_the_index_update_names_the_exact_repair(self):
        head = self.git('rev-parse', 'HEAD')
        program = (
            'import os, signal, sys\n'
            f'sys.path.insert(0, {str(Path(fixtures.CLI).parent)!r})\n'
            'import syncwheel\n'
            'from syncwheel_guarded_metadata import GuardedMetadataRollback\n'
            'GuardedMetadataRollback._align_index = lambda *_: os.kill(os.getpid(), signal.SIGKILL)\n'
            "sys.argv = ['syncwheel', 'stack', 'sync', 's1']\n"
            'syncwheel.main()\n'
        )
        killed = subprocess.run([sys.executable, '-c', program], cwd=self.repo,
                                env={**os.environ, **self.env}, capture_output=True)
        self.assertEqual(killed.returncode, -signal.SIGKILL)
        self.assertEqual(self.git('rev-parse', 'HEAD^'), head)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), MANIFEST)
        for command in (('sync', 's1'), ('push', 's1'), ('add', 's1', self.second)):
            refused = self.refuse_unchanged('stack', *command)
            self.assertIn('index entry is still the previous version', refused)
        repair = shlex.split(refused.split('Update it with ', 1)[1].split(', then retry', 1)[0])
        self.git(*repair[1:])
        self.assertEqual(self.status(), '')
        self.cli('stack', 'push', 's1')

    def test_retry_refuses_an_edit_that_an_earlier_uncommitted_sync_recorded(self):
        """The ledger proves the last save, not other differences it carried from the file."""
        data = self.f.read_manifest()
        data['stacks'][1]['title'] = 'manual edit'
        self.manifest.write_text(json.dumps(data, indent=2) + '\n')
        self.stuck()
        self.assertIn('differs from HEAD in more than the commits', self.refuse_unchanged('stack', 'sync', 's1'))


if __name__ == '__main__':
    unittest.main()
