import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPO_ROOT = Path(__file__).resolve().parents[1]
CLI = REPO_ROOT / 'scripts' / 'syncwheel.py'


class JournalModeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='syncwheel-journal-')
        self.root = Path(self.temp.name)
        self.remote = self.root / 'origin.git'
        self.repo = self.root / 'repo'
        self.stable_cli_dir = self.root / 'stable-cli'
        self.stable_cli_dir.mkdir()
        stable_cli = self.stable_cli_dir / 'syncwheel'
        stable_cli.write_text(
            '#!/bin/sh\nexec '
            + shlex.quote(sys.executable) + ' ' + shlex.quote(str(CLI)) + ' "$@"\n'
        )
        stable_cli.chmod(0o755)
        subprocess.run(['git', 'init', '--bare', '-q', str(self.remote)], check=True)
        subprocess.run(['git', 'init', '-q', '-b', 'journal', str(self.repo)], check=True)
        self.git('config', 'user.name', 'Journal Test')
        self.git('config', 'user.email', 'journal@example.invalid')
        (self.repo / 'notes.txt').write_text('one\n')
        self.git('add', 'notes.txt')
        self.git('commit', '-q', '-m', 'initial')
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('push', '-q', '-u', 'origin', 'journal')
        manifest = {
            'version': 1,
            'repository_mode': 'journal',
            'syncwheel_tracking': 'git-tracked',
            'journal': {
                'branch': 'journal', 'remote': 'origin',
                'include': ['**'], 'exclude': ['excluded/**'],
                'max_file_bytes': 32, 'interval': '30m',
            },
        }
        path = self.repo / '.syncwheel' / 'manifest.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(manifest, indent=2) + '\n')
        self.git('add', '.syncwheel/manifest.json')
        self.git('commit', '-q', '-m', 'configure journal')
        self.git('push', '-q', 'origin', 'journal')
        (self.repo / '.syncwheel' / 'profile.local.json').write_text(json.dumps({
            'hooks': {
                'mode': 'disabled',
                'reason': 'journal fixture exercises raw remote state transitions',
            }
        }, indent=2) + '\n')
        with (self.repo / '.git' / 'info' / 'exclude').open('a') as handle:
            handle.write('.syncwheel/profile.local.json\n')

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args, check=True):
        result = subprocess.run(['git', *args], cwd=self.repo, text=True, capture_output=True)
        if check and result.returncode:
            self.fail(result.stderr)
        return result.stdout.strip()

    def cli(self, *args, expected=0, env=None):
        command_env = os.environ.copy()
        command_env['SYNCWHEEL_UPDATE_MODE'] = 'off'
        command_env['PATH'] = os.pathsep.join(
            (str(self.stable_cli_dir), command_env.get('PATH', ''))
        )
        if env:
            command_env.update(env)
        result = subprocess.run(
            ['python3', str(CLI), *args], cwd=self.repo, text=True,
            capture_output=True, env=command_env,
        )
        if result.returncode != expected:
            self.fail(f'exit={result.returncode}\nstdout={result.stdout}\nstderr={result.stderr}')
        return result

    def load_module(self):
        spec = importlib.util.spec_from_file_location('syncwheel_journal_test', CLI)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def local_commit(self, path='local.txt', content='local\n'):
        (self.repo / path).write_text(content)
        self.git('add', path)
        self.git('commit', '-q', '-m', 'local snapshot')
        return self.git('rev-parse', 'HEAD')

    def test_status_reports_a_journal_repository(self):
        text = self.cli('status').stdout
        self.assertIn('manifest validation:', text)
        status = json.loads(self.cli('status', '--json').stdout)
        self.assertEqual(status['plan'], [])
        self.assertEqual(status['validation']['details']['journal']['branch'], 'journal')
        self.assertIn('forbidden', self.cli('plan', expected=2).stderr)

    def test_check_no_fetch_validates_journal_without_changing_repository_state(self):
        self.arm_ref_guard()
        manifest = self.repo / '.syncwheel' / 'manifest.json'
        before = manifest.read_bytes()
        head = self.git('rev-parse', 'HEAD')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        check = json.loads(self.cli('check', '--no-fetch', '--strict', '--json').stdout)
        self.assertEqual(check['repository_mode'], 'journal')
        self.assertEqual(check['validation']['details']['journal']['branch'], 'journal')
        self.assertEqual(check['readiness'], {'ready': True, 'blockers': []})
        self.assertEqual(check['plan'], [])
        self.assertEqual(manifest.read_bytes(), before)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(self.git('rev-parse', 'origin/journal'), head)
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_strict_check_blocks_dirty_journal_but_normal_check_reports_it(self):
        self.arm_ref_guard()
        (self.repo / 'notes.txt').write_text('unfinished\n')
        check = json.loads(self.cli('ck', '--no-fetch', '--json').stdout)
        self.assertEqual(check['readiness'], {'ready': False, 'blockers': ['dirty_worktree']})
        result = self.cli('ck', '--no-fetch', '--strict', expected=1)
        self.assertIn('journal validation: OK', result.stdout)
        self.assertIn('readiness: BLOCKED', result.stdout)
        self.assertIn('journal worktree has uncommitted changes', result.stdout)
        self.assertEqual(self.git('status', '--porcelain'), 'M notes.txt')

    def test_strict_check_blocks_journal_validation_warnings(self):
        self.git('switch', '-c', 'other')
        check = json.loads(self.cli('check', '--no-fetch', '--strict', '--json', expected=1).stdout)
        self.assertEqual(check['readiness'], {'ready': False, 'blockers': ['validation_warnings']})
        self.assertIn("journal branch is not checked out: expected 'journal'", check['validation']['warnings'])

    def test_recover_in_sync_and_ahead_only_never_publish(self):
        aligned = json.loads(self.cli('journal', 'recover', '--apply').stdout)
        self.assertEqual(aligned['relation'], 'in-sync')
        remote = self.git('rev-parse', 'origin/journal')
        head = self.local_commit()
        result = json.loads(self.cli('journal', 'recover', '--apply').stdout)
        self.assertEqual(result['relation'], 'ahead-only')
        self.assertIn('publish --committed-only', result['next'])
        self.assertFalse(result['changed'])
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], remote)

    def test_recover_behind_uses_guarded_pull(self):
        tip = self.publish_from_other_clone({'remote.txt': 'remote\n'})
        self.arm_ref_guard()
        result = json.loads(self.cli('journal', 'recover', '--apply').stdout)
        self.assertEqual(result['relation'], 'behind-only')
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertTrue(result['pull']['changed'])

    def test_recover_replays_preserves_metadata_receipt_and_guarded_rollback(self):
        tip = self.publish_from_other_clone({'remote.txt': 'remote\n'})
        first = self.local_commit()
        second = self.local_commit('second.txt', 'second\n')
        self.arm_ref_guard()
        metadata = {commit: self.git('show', '-s', '--format=%an|%ae|%at|%ai|%cn|%ce|%ct|%ci|%B', commit)
                    for commit in (first, second)}
        (self.repo / 'unrelated.txt').write_text('keep\n')
        plan = json.loads(self.cli('journal', 'recover').stdout)
        self.assertEqual(plan['relation'], 'diverged')
        self.assertEqual(self.git('rev-parse', 'HEAD'), second)
        result = json.loads(self.cli('journal', 'recover', '--apply').stdout)
        self.assertTrue(result['changed'])
        self.assertEqual(len(result['replayed']), 2)
        for old, new in result['replayed'].items():
            self.assertEqual(self.git('show', '-s', '--format=%an|%ae|%at|%ai|%cn|%ce|%ct|%ci|%B', new), metadata[old])
        self.assertEqual(self.git('rev-parse', result['replayed'][first] + '^'), tip)
        self.assertEqual(self.git('rev-parse', 'HEAD'), result['replayed'][second])
        self.assertEqual(self.git('diff', '--cached'), '')
        self.assertEqual((self.repo / 'remote.txt').read_text(), 'remote\n')
        self.assertEqual((self.repo / 'unrelated.txt').read_text(), 'keep\n')
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], tip)
        receipt = json.loads(Path(result['receipt']).read_text())
        self.assertEqual(receipt['before'], second)
        self.assertEqual(receipt['after'], result['after'])
        self.assertEqual(receipt['status'], 'complete')
        self.assertEqual(receipt['replayed'], result['replayed'])
        self.assertIn('--rollback', receipt['rollback'])
        self.cli('journal', 'recover', '--rollback', result['receipt'], '--apply')
        self.assertEqual(self.git('rev-parse', 'HEAD'), second)
        self.assertFalse((self.repo / 'remote.txt').exists())
        self.assertEqual((self.repo / 'unrelated.txt').read_text(), 'keep\n')

    def test_recover_conflict_leaves_ref_index_checkout_and_worktrees_unchanged(self):
        self.publish_from_other_clone({'notes.txt': 'remote\n'})
        head = self.local_commit('notes.txt', 'local\n')
        self.arm_ref_guard()
        (self.repo / 'unrelated.txt').write_text('staged\n')
        self.git('add', 'unrelated.txt')
        before = (self.repo / '.git' / 'index').read_bytes()
        worktrees = self.git('worktree', 'list', '--porcelain')
        result = self.cli('journal', 'recover', '--apply', expected=2)
        self.assertIn(head, result.stderr)
        self.assertIn('notes.txt', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git' / 'index').read_bytes(), before)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'local\n')
        self.assertEqual(self.git('worktree', 'list', '--porcelain'), worktrees)

    def test_recover_refuses_published_commit_on_another_remote_branch(self):
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        head = self.local_commit()
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/published')
        result = self.cli('journal', 'recover', '--apply', expected=2)
        self.assertIn('already-published', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

    def test_recover_drops_a_published_commit_whose_change_is_already_on_the_tip(self):
        head = self.local_commit('merged.txt', 'merged by squash\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/pr/375')
        later = self.local_commit('later.txt', 'local only\n')
        self.publish_from_other_clone({'merged.txt': 'merged by squash\n', 'remote.txt': 'remote\n'})

        result = json.loads(self.cli('journal', 'recover', '--apply').stdout)

        self.assertEqual(result['absorbed'], [head])
        self.assertEqual(list(result['replayed']), [later])
        self.assertEqual((self.repo / 'later.txt').read_text(), 'local only\n')
        self.assertEqual((self.repo / 'remote.txt').read_text(), 'remote\n')
        self.assertEqual(
            self.git('rev-parse', 'HEAD~1'), self.git('rev-parse', 'origin/journal'),
        )

    def test_recover_names_where_the_last_published_snapshot_lives(self):
        merged = self.local_commit('merged.txt', 'merged by squash\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/pr/375')
        self.publish_from_other_clone({'merged.txt': 'merged by squash\n'})
        later = self.local_commit('a.txt', 'a\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/sync/main')
        result = self.cli('journal', 'recover', expected=2)
        self.assertIn('already-published', result.stderr)
        self.assertIn(later, result.stderr)
        self.assertIn('refs/heads/sync/main', result.stderr)

    def test_recover_plan_and_receipt_list_absorbed_snapshots(self):
        first = self.local_commit('m.txt', 'v1\n')
        second = self.local_commit('m.txt', 'v2\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/pr/2')
        self.publish_from_other_clone({'m.txt': 'v2\n'})

        plan = json.loads(self.cli('journal', 'recover').stdout)
        self.assertEqual(plan['absorbed'], [first, second])
        self.assertEqual(plan['commits'], [])
        applied = json.loads(self.cli('journal', 'recover', '--apply').stdout)

        self.assertEqual(self.git('rev-parse', 'HEAD'), self.git('rev-parse', 'origin/journal'))
        self.assertNotIn('next', applied)
        self.assertEqual(json.loads(Path(applied['receipt']).read_text())['absorbed'], [first, second])

    def test_recover_refuses_a_published_snapshot_only_partly_on_the_tip(self):
        (self.repo / 'a.txt').write_text('A\n')
        (self.repo / 'b.txt').write_text('B\n')
        self.git('add', 'a.txt', 'b.txt')
        self.git('commit', '-q', '-m', 'two files')
        head = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/pr/3')
        self.publish_from_other_clone({'a.txt': 'A\n'})

        result = self.cli('journal', 'recover', '--apply', expected=2)

        self.assertIn('already-published', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

    def test_recover_never_trusts_a_merge_driver_to_call_work_absorbed(self):
        self.git('config', 'merge.keep.driver', 'true')
        (self.repo / '.git' / 'info' / 'attributes').write_text('notes.txt merge=keep\n')
        head = self.local_commit('notes.txt', 'LOCAL WORK\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/pr/4')
        self.publish_from_other_clone({'notes.txt': 'remote rewrite\n'})

        result = self.cli('journal', 'recover', '--apply', expected=2)

        self.assertIn('already-published', result.stderr)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'LOCAL WORK\n')
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

    def test_recover_reads_changed_names_literally_never_as_pathspecs(self):
        (self.repo / ':x').write_text('LOCAL WORK\n')
        self.git('--literal-pathspecs', 'add', ':x')
        self.git('commit', '-qm', 'colon path')
        head = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/pr/9')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})

        result = self.cli('journal', 'recover', '--apply', expected=2)

        self.assertIn('already-published', result.stderr)
        self.assertEqual((self.repo / ':x').read_text(), 'LOCAL WORK\n')
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

    def test_recover_sees_a_gitlink_bump_whatever_the_submodule_config(self):
        sub = self.root / 'sub'
        subprocess.run(['git', 'init', '-q', str(sub)], check=True)
        commits = []
        for number in (1, 2):
            (sub / 'f').write_text(str(number))
            subprocess.run(['git', '-C', str(sub), 'add', 'f'], check=True)
            subprocess.run(['git', '-C', str(sub), '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
                            'commit', '-qm', str(number)], check=True)
            commits.append(subprocess.check_output(['git', '-C', str(sub), 'rev-parse', 'HEAD'], text=True).strip())
        self.git('update-index', '--add', '--cacheinfo', f'160000,{commits[0]},mod')
        self.git('commit', '-qm', 'add gitlink')
        self.git('push', '-q', 'origin', 'journal')
        self.git('update-index', '--cacheinfo', f'160000,{commits[1]},mod')
        self.git('commit', '-qm', 'bump gitlink')
        head = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/pr/7')
        self.git('config', 'diff.ignoreSubmodules', 'all')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})

        result = self.cli('journal', 'recover', '--apply', expected=2)

        self.assertIn('already-published', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

    def test_recover_refuses_commit_published_on_custom_remote_ref(self):
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        head = self.local_commit()
        self.git('push', '-q', 'origin', 'HEAD:refs/archive/snapshot')
        result = self.cli('journal', 'recover', '--apply', expected=2)
        self.assertIn('already-published', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

    def test_recover_preserves_unrelated_staged_and_dirty_files(self):
        (self.repo / 'untouched.txt').write_text('base\n')
        self.git('add', 'untouched.txt')
        self.git('commit', '-qm', 'seed unrelated')
        self.git('push', '-q', 'origin', 'journal')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        self.local_commit()
        (self.repo / 'untouched.txt').write_text('staged\n')
        self.git('add', 'untouched.txt')
        (self.repo / 'untouched.txt').write_text('dirty\n')
        staged = self.git('diff', '--cached')
        dirty = self.git('diff')
        self.cli('journal', 'recover', '--apply')
        self.assertEqual(self.git('diff', '--cached'), staged)
        self.assertEqual(self.git('diff'), dirty)

    def test_recover_empty_replay_retains_snapshot(self):
        self.publish_from_other_clone({'same.txt': 'same\n'})
        head = self.local_commit('same.txt', 'same\n')
        result = json.loads(self.cli('journal', 'recover', '--apply').stdout)
        new = result['replayed'][head]
        self.assertEqual(self.git('rev-parse', new + '^{tree}'), self.git('rev-parse', new + '^' + '^{tree}'))
        self.assertEqual(self.git('show', '-s', '--format=%B', new), 'local snapshot')

    def test_recover_refuses_ignored_obstruction(self):
        tip = self.publish_from_other_clone({'remote.txt': 'remote\n'})
        head = self.local_commit()
        with (self.repo / '.git/info/exclude').open('a') as handle:
            handle.write('remote.txt\n')
        (self.repo / 'remote.txt').write_text('ignored local bytes\n')
        result = self.cli('journal', 'recover', '--apply', expected=2)
        self.assertIn('remote.txt', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / 'remote.txt').read_text(), 'ignored local bytes\n')

    def test_recover_refuses_dirty_replay_path_without_stashing(self):
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        head = self.local_commit()
        (self.repo / 'local.txt').write_text('dirty\n')
        result = self.cli('journal', 'recover', '--apply', expected=2)
        self.assertIn('local.txt', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / 'local.txt').read_text(), 'dirty\n')
        self.assertEqual(self.git('stash', 'list'), '')

    def realign_fixture(self):
        first = self.local_commit('notes.txt', 'absorbed\n')
        second = self.local_commit('local.txt', 'present\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/snapshots')
        self.publish_from_other_clone({'notes.txt': 'absorbed\n', 'local.txt': 'present\n'})
        remote_tip = self.publish_from_other_clone({'notes.txt': 'superseded\n'})
        return first, second, remote_tip

    def test_realign_published_superseded_snapshots_backs_up_dirty_files_under_guard(self):
        first, head, remote_tip = self.realign_fixture()
        refused = self.cli('journal', 'recover', '--apply', expected=2)
        self.assertIn('already-published', refused.stderr)
        self.arm_ref_guard()
        raw = subprocess.run(['git', 'update-ref', 'refs/heads/journal', remote_tip, head],
                             cwd=self.repo, text=True, capture_output=True)
        self.assertNotEqual(raw.returncode, 0)
        (self.repo / 'notes.txt').write_text('staged\n')
        self.git('add', 'notes.txt')
        (self.repo / 'notes.txt').write_text('unstaged\n')
        (self.repo / 'local.txt').unlink()
        binary = self.repo / 'untracked.bin'
        binary.write_bytes(b'\x00untracked\xff\n')
        (self.repo / 'link').symlink_to('notes.txt')
        original_index = (self.repo / '.git/index').read_bytes()

        plan = json.loads(self.cli('journal', 'realign').stdout)
        self.assertFalse(plan['changed'])
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git/index').read_bytes(), original_index)
        self.assertEqual(self.git('for-each-ref', '--format=%(refname)',
                                  'refs/backup/syncwheel/journal-realign/'), '')
        result = json.loads(self.cli('journal', 'realign', '--apply').stdout)

        self.assertTrue(result['changed'])
        self.assertEqual(result['commits'], [first, head])
        self.assertEqual(self.git('rev-parse', 'HEAD'), remote_tip)
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'superseded\n')
        self.assertEqual((self.repo / 'local.txt').read_text(), 'present\n')
        self.assertFalse(binary.exists())
        self.assertFalse((self.repo / 'link').exists())
        self.assertEqual(self.git('rev-parse', result['backup_ref'] + '^1'), head)
        self.assertEqual(self.git('show', result['backup_ref'] + ':notes.txt'), 'unstaged')
        self.assertEqual(self.git('show', result['backup_ref'] + '^2:notes.txt'), 'staged')
        archive = Path(result['archive'])
        self.assertEqual((archive / 'index').read_bytes(), original_index)
        self.assertEqual(archive.stat().st_mode & 0o777, 0o700)
        for path in result['patches']:
            self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads((archive / 'receipt.json').read_text())['status'], 'complete')
        # Restore the saved patches on their original base in an independent clone.
        restored = self.root / 'restored'
        subprocess.run(['git', 'clone', '-q', '--no-hardlinks', str(self.repo), str(restored)], check=True)
        subprocess.run(['git', 'checkout', '-q', '--detach', head], cwd=restored, check=True)
        subprocess.run(['git', 'apply', '--index', str(archive / 'staged.patch')], cwd=restored, check=True)
        subprocess.run(['git', 'apply', str(archive / 'unstaged.patch')], cwd=restored, check=True)
        self.assertEqual((restored / 'notes.txt').read_text(), 'unstaged\n')
        self.assertEqual(subprocess.check_output(['git', 'show', ':notes.txt'], cwd=restored), b'staged\n')
        self.assertFalse((restored / 'local.txt').exists())
        self.assertEqual((restored / 'untracked.bin').read_bytes(), b'\x00untracked\xff\n')
        self.assertEqual(os.readlink(restored / 'link'), 'notes.txt')
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], remote_tip)

    def test_realign_refuses_and_lists_each_snapshot_with_unique_content(self):
        absorbed, _head, remote_tip = self.realign_fixture()
        unique = self.local_commit('unique.txt', 'only local\n')
        other_unique = self.local_commit('other.txt', 'also local\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/snapshots')
        (self.repo / 'notes.txt').write_text('unfinished\n')
        index = (self.repo / '.git/index').read_bytes()

        result = self.cli('journal', 'realign', '--apply', expected=2)

        self.assertIn('unique content', result.stderr)
        self.assertIn(unique, result.stderr)
        self.assertIn(other_unique, result.stderr)
        self.assertIn('unique.txt', result.stderr)
        self.assertIn('other.txt', result.stderr)
        self.assertNotIn(absorbed, result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), other_unique)
        self.assertEqual((self.repo / '.git/index').read_bytes(), index)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'unfinished\n')
        self.assertEqual(self.git('for-each-ref', '--format=%(refname)',
                                  'refs/backup/syncwheel/journal-realign/'), '')
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], remote_tip)

    def test_realign_requires_content_equivalence_not_just_a_later_remote_edit(self):
        head = self.local_commit('notes.txt', 'never merged\n')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/snapshots')
        self.publish_from_other_clone({'notes.txt': 'unrelated remote edit\n'})
        index = (self.repo / '.git/index').read_bytes()

        result = self.cli('journal', 'realign', '--apply', expected=2)

        self.assertIn('unique content', result.stderr)
        self.assertIn(head, result.stderr)
        self.assertIn('notes.txt', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git/index').read_bytes(), index)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'never merged\n')

    def acceptance_fixture(self):
        config = {'pins': dict.fromkeys(('alpha', 'beta', 'gamma', 'delta'), 'base'), 'revision': 1}
        self.local_commit('shared.json', json.dumps(config) + '\n')
        self.git('push', '-q', 'origin', 'journal')
        commits = [self.local_commit('notes.txt', 'absorbed\n')]
        config['pins'].update(alpha='new-alpha', beta='new-beta')
        commits.append(self.local_commit('shared.json', json.dumps(config) + '\n'))
        commits.append(self.local_commit('local.txt', 'present\n'))
        config['pins'].update(gamma='new-gamma', delta='new-delta')
        commits.append(self.local_commit('shared.json', json.dumps(config) + '\n'))
        commits.append(self.local_commit('summary.txt', 'complete\n'))
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/snapshots')
        # A forward commit withdraws the pins on that published ref.
        withdrawn = dict(config, pins=dict.fromkeys(config['pins'], 'base'))
        tree = self.root / 'withdrawn'
        subprocess.run(['git', 'clone', '-q', '-b', 'snapshots', str(self.remote), str(tree)], check=True)
        (tree / 'shared.json').write_text(json.dumps(withdrawn) + '\n')
        subprocess.run(['git', 'add', '.'], cwd=tree, check=True)
        subprocess.run(['git', '-c', 'user.name=Other', '-c', 'user.email=other@example.invalid',
                        'commit', '-qm', 'withdraw pins'], cwd=tree, check=True)
        subprocess.run(['git', 'push', '-q', 'origin', 'snapshots'], cwd=tree, check=True)
        self.publish_from_other_clone({'notes.txt': 'absorbed\n', 'local.txt': 'present\n',
                                       'summary.txt': 'complete\n'})
        withdrawn['revision'] = 2
        tip = self.publish_from_other_clone({'shared.json': json.dumps(withdrawn) + '\n'})
        return commits, tip

    def realign_state(self):
        return {
            'head': self.git('rev-parse', 'HEAD'),
            'index': Path(self.git('rev-parse', '--path-format=absolute', '--git-path', 'index')).read_bytes(),
            'refs': self.git('for-each-ref', '--format=%(refname) %(objectname)',
                             'refs/heads/', 'refs/backup/'),
            'files': {str(p.relative_to(self.repo)): p.read_bytes() for p in self.repo.rglob('*')
                      if p.is_file() and '.git' not in p.relative_to(self.repo).parts},
            'receipts': list((Path(self.git('rev-parse', '--path-format=absolute', '--git-common-dir'))
                              / 'syncwheel/journal-realign').glob('**/*')),
        }

    def acceptance_plan(self):
        return json.loads(self.cli('journal', 'realign', expected=2).stdout)

    def acceptance_args(self, plan, commits=None, reason='Published pins withdrawn by forward change'):
        args = ['journal', 'realign', '--apply', '--plan-digest', plan['planDigest'], '--reason', reason]
        for commit in commits if commits is not None else [item['commit'] for item in plan['unproven']]:
            args += ['--accept-superseded', commit]
        return args

    def test_realign_acceptance_preview_exactly_two_full_postimages_and_no_writes(self):
        commits, tip = self.acceptance_fixture()
        (self.repo / 'notes.txt').write_text('unfinished\n')
        (self.repo / 'untracked.txt').write_text('untracked\n')
        state = self.realign_state()
        plan = self.acceptance_plan()
        self.assertEqual(self.realign_state(), state)
        self.assertEqual(plan['saved_paths'], ['notes.txt', 'untracked.txt'])
        self.assertEqual(plan['uncommitted_changes'], 'will be archived, not reapplied')
        self.assertEqual(plan['status'], 'acceptance-required')
        self.assertEqual(plan['commits'], commits)
        self.assertEqual([item['commit'] for item in plan['unproven']], [commits[1], commits[3]])
        self.assertEqual(set(plan['equivalent_remote_revisions']), {commits[i] for i in (0, 2, 4)})
        self.assertRegex(plan['planDigest'], r'^[0-9a-f]{64}$')
        self.assertEqual(self.acceptance_plan()['planDigest'], plan['planDigest'])
        for item in plan['unproven']:
            self.assertEqual(item['subject'], 'local snapshot')
            self.assertEqual(item['publishing_refs'], [{'remote': 'origin', 'ref': 'refs/heads/snapshots'}])
            self.assertEqual(item['unproven_paths'], ['shared.json'])
            self.assertEqual(item['paths']['shared.json'], {
                'commit': {'mode': '100644', 'blob': self.git('rev-parse', item['commit'] + ':shared.json')},
                'remote_tip': {'mode': '100644', 'blob': self.git('rev-parse', tip + ':shared.json')},
            })

    def test_realign_acceptance_refuses_missing_partial_extra_abbreviated_duplicate_proven_unknown(self):
        commits, _tip = self.acceptance_fixture()
        plan = self.acceptance_plan()
        required = [commits[1], commits[3]]
        cases = [([], 'missing: '), ([required[0]], required[1]),
                 (required + [commits[0]], 'extra: ' + commits[0]),
                 ([required[0][:12], required[1]], 'full 40-hex'),
                 (required + [required[0]], 'duplicate'),
                 ([commits[0], required[1]], 'extra: ' + commits[0]),
                 (required + ['f' * 40], 'extra: ' + 'f' * 40)]
        cases += [([value, required[1]], 'full 40-hex') for value in ('all', 'HEAD', 'a..b')]
        state = self.realign_state()
        for accepted, message in cases:
            with self.subTest(accepted=accepted):
                result = self.cli(*self.acceptance_args(plan, accepted), expected=2)
                self.assertIn(message, result.stderr)
                self.assertEqual(self.realign_state(), state)
        result = self.cli('journal', 'realign', '--apply', expected=2)
        self.assertIn('acceptance-required', result.stderr)
        self.assertEqual(self.realign_state(), state)

    def test_realign_acceptance_requires_reason_digest_and_every_flag(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        state = self.realign_state()
        for reason in ('', '   ', '\t\n'):
            with self.subTest(reason=reason):
                result = self.cli(*self.acceptance_args(plan, reason=reason), expected=2)
                self.assertIn('non-empty --reason', result.stderr)
        args = self.acceptance_args(plan)
        for flag in ('--reason', '--plan-digest'):
            incomplete = list(args)
            offset = incomplete.index(flag)
            del incomplete[offset:offset + 2]
            self.cli(*incomplete, expected=2)
        preview_flags = list(args)
        preview_flags.remove('--apply')
        self.assertIn('require --apply', self.cli(*preview_flags, expected=2).stderr)
        self.assertEqual(self.realign_state(), state)

    def test_realign_acceptance_digest_stale_after_remote_move(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        self.publish_from_other_clone({'later.txt': 'later\n'})
        state = self.realign_state()
        self.assertIn('stale', self.cli(*self.acceptance_args(plan), expected=2).stderr)
        self.assertEqual(self.realign_state(), state)

    def test_realign_acceptance_digest_stale_after_local_commit(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        self.local_commit('new.txt', 'new\n')
        state = self.realign_state()
        self.assertIn('stale', self.cli(*self.acceptance_args(plan), expected=2).stderr)
        self.assertEqual(self.realign_state(), state)

    def test_realign_acceptance_refuses_local_only_unique_commit_even_if_named(self):
        commits, _tip = self.acceptance_fixture()
        unique = self.local_commit('unique.txt', 'only local\n')
        plan = self.acceptance_plan()
        self.assertEqual(plan['unproven'][-1]['commit'], unique)
        self.assertEqual(plan['unproven'][-1]['publishing_refs'], [])
        state = self.realign_state()
        result = self.cli(*self.acceptance_args(plan), expected=2)
        self.assertIn('local-only unique commits: ' + unique, result.stderr)
        self.assertIn('keep this work unless you judge it superseded', result.stderr)
        self.assertEqual(self.realign_state(), state)

    def test_realign_acceptance_refuses_deleted_publishing_ref_between_preview_and_apply(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        self.git('push', '-q', 'origin', ':refs/heads/snapshots')
        state = self.realign_state()
        self.assertIn('use journal recover', self.cli(*self.acceptance_args(plan), expected=2).stderr)
        self.assertEqual(self.realign_state(), state)
        self.assertIn('use journal recover', self.cli('journal', 'realign', expected=2).stderr)

    def test_realign_acceptance_archives_dirty_state_verifies_backup_receipt_and_publish(self):
        commits, tip = self.acceptance_fixture()
        self.arm_ref_guard()
        plan = self.acceptance_plan()
        (self.repo / 'notes.txt').write_text('staged\n')
        self.git('add', 'notes.txt')
        (self.repo / 'notes.txt').write_text('unstaged\n')
        (self.repo / 'untracked.bin').write_bytes(b'\x00saved\xff')
        index = (self.repo / '.git/index').read_bytes()
        output = self.cli(*self.acceptance_args(plan))
        result = json.loads(output.stdout)
        self.assertTrue(result['changed'])
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.assertEqual(self.git('rev-parse', result['backup_ref'] + '^1'), commits[-1])
        for commit in (commits[1], commits[3]):
            self.git('merge-base', '--is-ancestor', commit, result['backup_ref'])
        receipt = json.loads((Path(result['archive']) / 'receipt.json').read_text())
        self.assertEqual(receipt, result)
        self.assertNotIn('remedy', result)
        self.assertNotIn('remedy', receipt)
        self.assertEqual(receipt['accepted_commits'], sorted([commits[1], commits[3]]))
        self.assertEqual(receipt['unproven'], plan['unproven'])
        self.assertEqual(receipt['planDigest'], plan['planDigest'])
        self.assertEqual(receipt['reason'], 'Published pins withdrawn by forward change')
        self.assertIn('time', receipt)
        self.assertEqual((Path(result['archive']) / 'index').read_bytes(), index)
        self.assertEqual((Path(result['archive']) / 'receipt.json').stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.git('show', result['backup_ref'] + ':notes.txt'), 'unstaged')
        self.assertEqual(self.git('show', result['backup_ref'] + '^2:notes.txt'), 'staged')
        self.assertEqual(subprocess.check_output(['git', 'show', result['backup_ref'] + ':untracked.bin'],
                                                cwd=self.repo), b'\x00saved\xff')
        self.assertIn(result['read_original_head'], output.stderr)
        for command in result['read_accepted_content']:
            self.assertIn(command, output.stderr)
            self.assertEqual(subprocess.check_output(shlex.split(command), cwd=self.repo),
                             subprocess.check_output(['git', 'show', shlex.split(command)[-1]], cwd=self.repo))
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], tip)
        (self.repo / 'notes.txt').write_text('after realign\n')
        published = json.loads(self.cli('journal', 'publish', '--apply').stdout)
        self.assertTrue(published['changed'])
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0],
                         self.git('rev-parse', 'HEAD'))

    def test_realign_accepted_deletion_reports_absence_and_reads_previous_content(self):
        self.local_commit('deleted [*] file.txt', 'original\n')
        self.git('push', '-q', 'origin', 'journal')
        self.git('--literal-pathspecs', 'rm', '-q', 'deleted [*] file.txt')
        self.git('commit', '-qm', 'delete old file')
        commit = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/snapshots')
        self.publish_from_other_clone({'deleted [*] file.txt': 'remote revision\n'})
        plan = self.acceptance_plan()
        entries = plan['unproven'][0]['paths']['deleted [*] file.txt']
        self.assertEqual(entries['commit'], {'mode': None, 'blob': None})
        self.assertEqual(entries['remote_tip']['mode'], '100644')
        output = self.cli(*self.acceptance_args(plan))
        result = json.loads(output.stdout)
        commands = result['read_accepted_content']
        self.assertEqual(len(commands), 2)
        self.assertEqual(shlex.split(commands[0]), ['git', 'show', commit, '--', ':(top,literal)deleted [*] file.txt'])
        subdirectory = self.repo / 'inspect'
        subdirectory.mkdir()
        deletion = subprocess.check_output(shlex.split(commands[0]), cwd=subdirectory)
        self.assertIn(b'deleted file mode 100644', deletion)
        self.assertEqual(subprocess.check_output(shlex.split(commands[1]), cwd=subdirectory), b'original\n')
        for command in commands:
            self.assertIn(command, output.stderr)
        self.git('merge-base', '--is-ancestor', commit, result['backup_ref'])

    def acceptance_workflow(self, plan):
        module = self.load_module()
        workflow = module.JournalWorkflow(module._JournalRepository(self.repo))
        manifest = json.loads((self.repo / '.syncwheel/manifest.json').read_text())
        kwargs = {'apply': True, 'accept_superseded': [item['commit'] for item in plan['unproven']],
                  'reason': 'Published pins withdrawn', 'plan_digest': plan['planDigest']}
        return workflow, manifest, kwargs

    def test_realign_acceptance_interruption_after_backup_retains_original_content(self):
        commits, _tip = self.acceptance_fixture()
        plan = self.acceptance_plan()
        (self.repo / 'notes.txt').write_text('unfinished\n')
        state = self.realign_state()
        workflow, manifest, kwargs = self.acceptance_workflow(plan)
        with mock.patch.object(workflow, 'recover_move', side_effect=RuntimeError('interrupted')):
            with self.assertRaisesRegex(Exception, 'retained backup.*interrupted'):
                workflow.realign(manifest, **kwargs)
        self.assertEqual(self.git('rev-parse', 'HEAD'), commits[-1])
        self.assertEqual((self.repo / '.git/index').read_bytes(), state['index'])
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'unfinished\n')
        receipts = list((self.repo / '.git/syncwheel/journal-realign').glob('*/receipt.json'))
        self.assertEqual(len(receipts), 1)
        receipt = json.loads(receipts[0].read_text())
        self.assertEqual(receipt['status'], 'prepared')
        for commit in receipt['accepted_commits']:
            self.git('merge-base', '--is-ancestor', commit, receipt['backup_ref'])

    def test_realign_acceptance_rechecks_publication_right_before_move(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        workflow, manifest, kwargs = self.acceptance_workflow(plan)
        fetch = workflow.fetch_recovery_refs
        calls = 0
        def withdraw(**options):
            nonlocal calls
            calls += 1
            if calls == 3:
                self.git('push', '-q', 'origin', ':refs/heads/snapshots')
            return fetch(**options)
        head = self.git('rev-parse', 'HEAD')
        with mock.patch.object(workflow, 'fetch_recovery_refs', side_effect=withdraw):
            with mock.patch.object(workflow, 'recover_move') as move:
                with self.assertRaisesRegex(Exception, 'use journal recover'):
                    workflow.realign(manifest, **kwargs)
                move.assert_not_called()
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual(calls, 3)

    def test_realign_acceptance_refuses_unreachable_backup_before_move(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        workflow, manifest, kwargs = self.acceptance_workflow(plan)
        tip = workflow.repository.tip
        def corrupt(root, ref):
            return '0' * 40 if ref.startswith('refs/backup/') else tip(root, ref)
        with mock.patch.object(workflow.repository, 'tip', side_effect=corrupt):
            with mock.patch.object(workflow, 'recover_move') as move:
                with self.assertRaisesRegex(Exception, 'backup does not resolve'):
                    workflow.realign(manifest, **kwargs)
                move.assert_not_called()

    def test_realign_fully_proven_needs_no_flags_and_refuses_acceptance_flags(self):
        first, _head, _tip = self.realign_fixture()
        state = self.realign_state()
        for flags in (['--accept-superseded', first], ['--reason', 'unused'], ['--plan-digest', 'unused']):
            with self.subTest(flags=flags):
                self.assertIn('require unproven', self.cli('journal', 'realign', '--apply', *flags, expected=2).stderr)
                self.assertEqual(self.realign_state(), state)
        self.assertEqual(json.loads(self.cli('journal', 'realign').stdout)['unproven'], [])
        self.assertTrue(json.loads(self.cli('journal', 'realign', '--apply').stdout)['changed'])
        self.assertIn('require unproven', self.cli('journal', 'realign', '--apply', '--reason', 'unused', expected=2).stderr)

    def test_realign_nothing_published_refuses_before_acceptance_and_recover_is_lossless(self):
        commit = self.local_commit('unique.txt', 'keep this work\n')
        self.publish_from_other_clone({'remote.txt': 'remote work\n'})
        state = self.realign_state()
        original_error = ('journal realign requires snapshots published on another remote ref; '
                          'use journal recover')
        for flags in ([], ['--apply'], ['--apply', '--accept-superseded', commit,
                                        '--plan-digest', 'invalid', '--reason', 'unused']):
            with self.subTest(flags=flags):
                result = self.cli('journal', 'realign', *flags, expected=2)
                self.assertIn(original_error, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(self.realign_state(), state)
        plan = json.loads(self.cli('journal', 'recover').stdout)
        self.assertEqual(plan['relation'], 'diverged')
        self.assertEqual(self.realign_state(), state)
        recovered = json.loads(self.cli('journal', 'recover', '--apply').stdout)
        self.assertTrue(recovered['changed'])
        self.assertEqual((self.repo / 'unique.txt').read_text(), 'keep this work\n')
        self.assertEqual((self.repo / 'remote.txt').read_text(), 'remote work\n')

    def test_realign_publishing_refs_identify_second_remote_keep_legacy_published_shape(self):
        commit = self.local_commit('unique.txt', 'published elsewhere\n')
        fork = self.root / 'fork.git'
        subprocess.run(['git', 'init', '--bare', '-q', str(fork)], check=True)
        self.git('remote', 'add', 'fork', str(fork))
        self.git('push', '-q', 'fork', 'HEAD:refs/heads/snapshots')
        self.publish_from_other_clone({'remote.txt': 'remote work\n'})
        plan = self.acceptance_plan()
        self.assertEqual(plan['unproven'][0]['publishing_refs'],
                         [{'remote': 'fork', 'ref': 'refs/heads/snapshots'}])
        self.assertEqual(plan['published'], {commit: ['refs/heads/snapshots']})
        self.assertTrue(json.loads(self.cli(*self.acceptance_args(plan)).stdout)['changed'])

    def test_realign_self_remotes_with_same_common_directory_are_not_publication(self):
        self.local_commit('unique.txt', 'keep this work\n')
        self.publish_from_other_clone({'remote.txt': 'remote work\n'})
        linked = self.root / 'linked'
        self.git('worktree', 'add', '-q', '--detach', str(linked), 'HEAD')
        for name, url in [('self', '.'), ('file-self', self.repo.as_uri()), ('linked-self', str(linked))]:
            self.git('remote', 'add', name, url)
        state = self.realign_state()
        for flags in ([], ['--apply']):
            result = self.cli('journal', 'realign', *flags, expected=2)
            self.assertIn('use journal recover', result.stderr)
            self.assertEqual(self.realign_state(), state)

    def assert_realign_self_remote_refused(self, url):
        self.git('remote', 'add', 'self', url)
        state = self.realign_state()
        for flags in ([], ['--apply']):
            with self.subTest(flags=flags, url=url):
                result = self.cli('journal', 'realign', *flags, expected=2)
                self.assertIn('use journal recover', result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(self.realign_state(), state)
        self.git('remote', 'remove', 'self')

    def test_realign_self_remote_gitfile_is_not_publication(self):
        self.local_commit('unique.txt', 'only local\n')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        linked = self.root / 'linked'
        self.git('worktree', 'add', '-q', '--detach', str(linked), 'HEAD')
        self.assertTrue((linked / '.git').is_file())
        self.assert_realign_self_remote_refused(str(linked / '.git'))

    def test_realign_self_remote_bare_store_without_suffix_is_not_publication(self):
        self.local_commit('unique.txt', 'only local\n')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        profile = (self.repo / '.syncwheel/profile.local.json').read_text()
        bare = self.root / 'store.git'
        subprocess.run(['git', 'clone', '-q', '--bare', str(self.repo), str(bare)], check=True)
        subprocess.run(['git', '-C', str(bare), 'remote', 'set-url', 'origin', str(self.remote)], check=True)
        subprocess.run(['git', '-C', str(bare), 'config', 'remote.origin.fetch',
                        '+refs/heads/*:refs/remotes/origin/*'], check=True)
        linked = self.root / 'working'
        subprocess.run(['git', '-C', str(bare), 'worktree', 'add', '-q', str(linked), 'journal'], check=True)
        self.repo = linked
        self.git('config', 'user.name', 'Journal Test')
        self.git('config', 'user.email', 'journal@example.invalid')
        (self.repo / '.syncwheel/profile.local.json').write_text(profile)
        with (bare / 'info/exclude').open('a') as handle:
            handle.write('.syncwheel/profile.local.json\n')
        self.assert_realign_self_remote_refused(str(self.root / 'store'))

    def test_realign_self_remote_file_urls_preserve_hash_and_question_mark(self):
        self.local_commit('unique.txt', 'only local\n')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        for component in ('linked#part', 'linked?part'):
            linked = self.root / component
            self.git('worktree', 'add', '-q', '--detach', str(linked), 'HEAD')
            for url in ('file://' + str(linked), linked.as_uri()):
                with self.subTest(url=url):
                    self.assert_realign_self_remote_refused(url)

    def assert_realign_backup_probe_refuses_self(self, acceptance):
        if acceptance:
            self.local_commit('unique.txt', 'only local\n')
            self.publish_from_other_clone({'remote.txt': 'remote\n'})
        else:
            self.local_commit('notes.txt', 'absorbed\n')
            self.publish_from_other_clone({'notes.txt': 'absorbed\n'})
            self.publish_from_other_clone({'notes.txt': 'superseded\n'})
        self.git('remote', 'add', 'self', '.')
        module = self.load_module()
        workflow = module.JournalWorkflow(module._JournalRepository(self.repo))
        manifest = json.loads((self.repo / '.syncwheel/manifest.json').read_text())
        with mock.patch.object(workflow, 'realign_self_remote', return_value=False):
            plan = workflow.realign(manifest)
            if acceptance:
                self.assertEqual(plan['status'], 'acceptance-required')
            else:
                self.assertEqual(plan['unproven'], [])
            (self.repo / 'notes.txt').write_text('staged\n')
            self.git('add', 'notes.txt')
            (self.repo / 'notes.txt').write_text('unfinished\n')
            (self.repo / 'untracked.txt').write_text('keep\n')
            state = self.realign_state()
            kwargs = {'apply': True}
            if acceptance:
                kwargs.update(accept_superseded=[item['commit'] for item in plan['unproven']],
                              reason='fixture supersession', plan_digest=plan['planDigest'])
            with mock.patch.object(workflow, 'fetch_recovery_refs', wraps=workflow.fetch_recovery_refs) as fetch:
                with mock.patch.object(workflow, 'recover_move') as move:
                    with self.assertRaisesRegex(module.SyncwheelError, 'remote is this same repository: self'):
                        workflow.realign(manifest, **kwargs)
                    move.assert_not_called()
            self.assertEqual(fetch.call_count, 3 if acceptance else 1)
        after = self.realign_state()
        for field in ('head', 'index', 'files'):
            self.assertEqual(after[field], state[field])
        receipts = list((self.repo / '.git/syncwheel/journal-realign').glob('*/receipt.json'))
        self.assertEqual(len(receipts), 1)
        receipt = json.loads(receipts[0].read_text())
        self.assertEqual(receipt['status'], 'prepared')
        marker = self.git('ls-remote', '--refs', 'self', receipt['backup_ref']).split()
        self.assertEqual(marker, [receipt['backup_commit'], receipt['backup_ref']])

    def test_realign_backup_probe_blocks_self_when_path_detection_is_bypassed(self):
        self.assert_realign_backup_probe_refuses_self(acceptance=True)

    def test_realign_automatic_backup_probe_blocks_self_without_another_fetch(self):
        self.assert_realign_backup_probe_refuses_self(acceptance=False)

    def test_realign_backup_probe_ignores_only_exact_ref_and_object(self):
        commits, _tip = self.acceptance_fixture()
        module = self.load_module()
        workflow = module.JournalWorkflow(module._JournalRepository(self.repo))
        tips = workflow.fetch_recovery_refs(for_realign=True)
        marker = 'refs/backup/syncwheel/journal-realign/fixture'
        backup = 'a' * 40
        # A foreign remote can advertise another object under that name, or a
        # different ref with this object, without being the local repository.
        responses = [commits[-1] + '\t' + marker + '\n', backup + '\t' + marker + '-other\n']
        command = workflow.repository.command
        for response in responses:
            def advertised(root, *args, **kwargs):
                if args[:2] == ('ls-remote', '--refs') and args[-1] == marker:
                    return subprocess.CompletedProcess(args, 0, response, '')
                return command(root, *args, **kwargs)
            result = {'commits': commits, 'accepted_commits': [commits[1], commits[3]]}
            with self.subTest(response=response), mock.patch.object(workflow.repository, 'command', side_effect=advertised):
                self.assertEqual(workflow.realign_backup_publication(result, tips, marker, backup), tips)

    def test_realign_backup_probe_keeps_genuine_publication_when_self_is_also_present(self):
        self.acceptance_fixture()
        self.git('remote', 'add', 'self', '.')
        module = self.load_module()
        workflow = module.JournalWorkflow(module._JournalRepository(self.repo))
        manifest = json.loads((self.repo / '.syncwheel/manifest.json').read_text())
        with mock.patch.object(workflow, 'realign_self_remote', return_value=False):
            plan = workflow.realign(manifest)
            result = workflow.realign(manifest, apply=True, reason='fixture supersession',
                                      accept_superseded=[item['commit'] for item in plan['unproven']],
                                      plan_digest=plan['planDigest'])
        self.assertTrue(result['changed'])
        for item in result['unproven']:
            self.assertTrue(item['publishing_refs'])
            self.assertTrue(all(entry['remote'] == 'origin' for entry in item['publishing_refs']))
        self.assertTrue(all('refs/heads/journal' not in refs for refs in result['published'].values()))

    def test_realign_clean_preview_does_not_claim_work_will_be_archived(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        self.assertEqual(plan['saved_paths'], [])
        self.assertEqual(plan['uncommitted_changes'], 'no uncommitted changes')
        self.assertNotIn('will be archived', json.dumps(plan))
        result = json.loads(self.cli(*self.acceptance_args(plan)).stdout)
        self.assertEqual(result['uncommitted_changes'], 'no uncommitted changes')

    def test_realign_staged_content_reverted_in_worktree_is_saved_in_second_parent(self):
        self.realign_fixture()
        original = (self.repo / 'notes.txt').read_bytes()
        (self.repo / 'notes.txt').write_text('staged only\n')
        self.git('add', 'notes.txt')
        (self.repo / 'notes.txt').write_bytes(original)
        plan = json.loads(self.cli('journal', 'realign').stdout)
        self.assertEqual(plan['saved_paths'], ['notes.txt'])
        result = json.loads(self.cli('journal', 'realign', '--apply').stdout)
        self.assertEqual(self.git('show', result['backup_ref'] + '^2:notes.txt'), 'staged only')
        self.assertEqual(subprocess.check_output(shlex.split(result['read_saved_worktree']), cwd=self.repo), b'')
        self.assertIn(b'+staged only', (Path(result['archive']) / 'staged.patch').read_bytes())

    def test_realign_new_publishing_refs_do_not_stale_digest_or_last_recheck(self):
        commits, _tip = self.acceptance_fixture()
        plan = self.acceptance_plan()
        self.git('push', '-q', 'origin', commits[-1] + ':refs/heads/another')
        self.assertEqual(self.acceptance_plan()['planDigest'], plan['planDigest'])
        workflow, manifest, kwargs = self.acceptance_workflow(plan)
        fetch = workflow.fetch_recovery_refs
        calls = 0
        def add_ref(**options):
            nonlocal calls
            calls += 1
            if calls == 3:
                self.git('push', '-q', 'origin', commits[-1] + ':refs/heads/new-during-recheck')
            return fetch(**options)
        with mock.patch.object(workflow, 'fetch_recovery_refs', side_effect=add_ref):
            result = workflow.realign(manifest, **kwargs)
        self.assertTrue(result['changed'])
        self.assertEqual(calls, 3)
        self.assertIn({'remote': 'origin', 'ref': 'refs/heads/new-during-recheck'},
                      result['unproven'][0]['publishing_refs'])
        self.assertNotIn('remedy', result)

    def test_realign_last_recheck_requires_publication_of_every_accepted_commit(self):
        commits, _tip = self.acceptance_fixture()
        plan = self.acceptance_plan()
        workflow, manifest, kwargs = self.acceptance_workflow(plan)
        fetch = workflow.fetch_recovery_refs
        calls = 0
        def withdraw_later(**options):
            nonlocal calls
            calls += 1
            if calls == 3:
                self.git('push', '-q', 'origin', commits[1] + ':refs/heads/earlier')
                self.git('push', '-q', 'origin', ':refs/heads/snapshots')
            return fetch(**options)
        head = self.git('rev-parse', 'HEAD')
        with mock.patch.object(workflow, 'fetch_recovery_refs', side_effect=withdraw_later):
            with mock.patch.object(workflow, 'recover_move') as move:
                with self.assertRaisesRegex(Exception, 'lost remote publication: ' + commits[3]):
                    workflow.realign(manifest, **kwargs)
                move.assert_not_called()
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

    def test_realign_acceptance_preview_checks_ignored_obstructions(self):
        self.acceptance_fixture()
        self.publish_from_other_clone({'blocked.txt': 'remote\n'})
        with (self.repo / '.git/info/exclude').open('a') as handle:
            handle.write('blocked.txt\n')
        (self.repo / 'blocked.txt').write_text('must stay\n')
        state = self.realign_state()
        self.assertIn('ignored obstruction', self.cli('journal', 'realign', expected=2).stderr)
        self.assertEqual(self.realign_state(), state)

    def test_realign_acceptance_preview_checks_unmerged_index(self):
        self.acceptance_fixture()
        blob = self.git('rev-parse', 'HEAD:notes.txt')
        subprocess.run(['git', 'update-index', '--index-info'], cwd=self.repo, check=True,
                       input=f'100644 {blob} 1\tconflict.txt\n100644 {blob} 2\tconflict.txt\n', text=True)
        state = self.realign_state()
        self.assertIn('unmerged index', self.cli('journal', 'realign', expected=2).stderr)
        self.assertEqual(self.realign_state(), state)

    def test_realign_acceptance_preview_checks_sparse_and_assume_unchanged(self):
        self.acceptance_fixture()
        for flag, clear in [('--skip-worktree', '--no-skip-worktree'),
                            ('--assume-unchanged', '--no-assume-unchanged')]:
            with self.subTest(flag=flag):
                self.git('update-index', flag, 'notes.txt')
                state = self.realign_state()
                self.assertIn('sparse or assume-unchanged', self.cli('journal', 'realign', expected=2).stderr)
                self.assertEqual(self.realign_state(), state)
                self.git('update-index', clear, 'notes.txt')

    def test_realign_submodule_and_saved_worktree_commands_execute_from_subdirectory(self):
        submodule_commit = '1' * 40  # Deliberately absent: the superproject stores only a gitlink.
        self.git('update-index', '--add', '--cacheinfo', '160000,' + submodule_commit + ',module [*]')
        self.git('commit', '-qm', 'record external module')
        commit = self.git('rev-parse', 'HEAD')
        (self.repo / 'module [*]').mkdir()
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/snapshots')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        (self.repo / 'notes.txt').write_text('saved edit\n')
        (self.repo / 'untracked.txt').write_text('saved untracked\n')
        plan = self.acceptance_plan()
        output = self.cli(*self.acceptance_args(plan))
        result = json.loads(output.stdout)
        subdirectory = self.repo / 'inspect'
        subdirectory.mkdir()
        commands = result['read_accepted_content']
        self.assertEqual(len(commands), 1)
        self.assertEqual(shlex.split(commands[0]), ['git', '--literal-pathspecs', 'ls-tree', '--full-tree',
                                                   commit, '--', 'module [*]'])
        listing = subprocess.check_output(shlex.split(commands[0]), cwd=subdirectory).decode()
        self.assertIn('160000 commit ' + submodule_commit, listing)
        self.assertNotEqual(subprocess.run(['git', 'cat-file', '-e', submodule_commit], cwd=self.repo,
                                          capture_output=True).returncode, 0)
        saved = subprocess.check_output(shlex.split(result['read_saved_worktree']), cwd=subdirectory)
        self.assertIn(b'+saved edit', saved)
        self.assertIn(b'+saved untracked', saved)
        self.assertIn('gitlink IDs, not submodule commits', result['submodule_recovery'])
        self.assertIn(result['read_saved_worktree'], output.stderr)
        self.assertIn(result['submodule_recovery'], output.stderr)

    def test_realign_deleted_submodule_recovery_reads_parent_gitlink_from_subdirectory(self):
        submodule_commit = '1' * 40
        path = 'module [*]'
        self.git('update-index', '--add', '--cacheinfo', '160000,' + submodule_commit + ',' + path)
        self.git('commit', '-qm', 'record external module')
        self.git('push', '-q', 'origin', 'journal')
        self.git('--literal-pathspecs', 'update-index', '--force-remove', '--', path)
        self.git('commit', '-qm', 'remove external module')
        commit = self.git('rev-parse', 'HEAD')
        self.git('push', '-q', 'origin', 'HEAD:refs/heads/snapshots')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        plan = self.acceptance_plan()
        entries = plan['unproven'][0]['paths'][path]
        self.assertEqual(entries['commit'], {'mode': None, 'blob': None})
        self.assertEqual(entries['remote_tip'], {'mode': '160000', 'blob': submodule_commit})
        result = json.loads(self.cli(*self.acceptance_args(plan)).stdout)
        subdirectory = self.repo / 'inspect'
        subdirectory.mkdir()
        commands = result['read_accepted_content']
        self.assertEqual(shlex.split(commands[0]), ['git', 'show', commit, '--', ':(top,literal)' + path])
        self.assertEqual(shlex.split(commands[1]), ['git', '--literal-pathspecs', 'ls-tree', '--full-tree',
                                                   commit + '^', '--', path])
        deletion = subprocess.check_output(shlex.split(commands[0]), cwd=subdirectory)
        self.assertIn(b'deleted file mode 160000', deletion)
        previous = subprocess.check_output(shlex.split(commands[1]), cwd=subdirectory).decode()
        self.assertIn('160000 commit ' + submodule_commit, previous)
        self.assertNotEqual(subprocess.run(['git', 'cat-file', '-e', submodule_commit], cwd=self.repo,
                                          capture_output=True).returncode, 0)

    def test_realign_remote_journal_move_during_last_recheck_is_refused(self):
        self.acceptance_fixture()
        plan = self.acceptance_plan()
        workflow, manifest, kwargs = self.acceptance_workflow(plan)
        fetch = workflow.fetch_recovery_refs
        calls = 0
        def move_remote(**options):
            nonlocal calls
            calls += 1
            refs = fetch(**options)
            if calls == 3:
                self.publish_from_other_clone({'last-race.txt': 'remote advance\n'})
            return refs
        state = self.realign_state()
        with mock.patch.object(workflow, 'fetch_recovery_refs', side_effect=move_remote):
            with mock.patch.object(workflow, 'recover_move') as move:
                with self.assertRaisesRegex(Exception, 'stale plan: head or remote changed'):
                    workflow.realign(manifest, **kwargs)
                move.assert_not_called()
        self.assertEqual(self.git('rev-parse', 'HEAD'), state['head'])
        self.assertEqual((self.repo / '.git/index').read_bytes(), state['index'])
        self.assertEqual(calls, 3)

    def test_realign_automatic_path_keeps_original_fetch_and_remote_rechecks(self):
        self.realign_fixture()
        module = self.load_module()
        workflow = module.JournalWorkflow(module._JournalRepository(self.repo))
        manifest = json.loads((self.repo / '.syncwheel/manifest.json').read_text())
        with mock.patch.object(workflow, 'fetch_recovery_refs', wraps=workflow.fetch_recovery_refs) as fetch:
            with mock.patch.object(workflow, 'remote_tip', wraps=workflow.remote_tip) as remote:
                with mock.patch.object(workflow, 'recheck_realign', side_effect=AssertionError('extra fetch')):
                    result = workflow.realign(manifest, apply=True)
        self.assertTrue(result['changed'])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(remote.call_count, 3)

    def test_realign_preserves_ignored_obstruction_before_any_ref_move(self):
        _first, head, _tip = self.realign_fixture()
        self.publish_from_other_clone({'ignored.txt': 'remote\n', 'blocked': 'remote file\n'})
        with (self.repo / '.git/info/exclude').open('a') as handle:
            handle.write('ignored.txt\nblocked/\n')
        (self.repo / 'ignored.txt').write_text('keep ignored\n')
        (self.repo / 'blocked').mkdir()
        (self.repo / 'blocked/keep.txt').write_text('keep nested\n')
        index = (self.repo / '.git/index').read_bytes()
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        real_git = module.git
        for reject_ref in (False, True):
            attempted = []
            def guarded_git(repo_root, *args, **kwargs):
                if args[:2] == ('update-ref', 'refs/heads/journal'):
                    attempted.append(True)
                    if reject_ref:
                        return subprocess.CompletedProcess([], 1, '', 'injected ref rejection')
                return real_git(repo_root, *args, **kwargs)
            with self.subTest(reject_ref=reject_ref), mock.patch.object(module, 'git', side_effect=guarded_git):
                with self.assertRaisesRegex(module.SyncwheelError, 'ignored obstruction.*blocked/keep.txt.*ignored.txt'):
                    module.journal_realign(self.repo, manifest, apply=True)
            self.assertFalse(attempted)
            self.assertEqual(self.git('rev-parse', 'HEAD'), head)
            self.assertEqual((self.repo / '.git/index').read_bytes(), index)
            self.assertEqual((self.repo / 'ignored.txt').read_text(), 'keep ignored\n')
            self.assertEqual((self.repo / 'blocked/keep.txt').read_text(), 'keep nested\n')

    def test_realign_rechecks_new_ignored_obstruction_under_checkout_lock(self):
        _first, head, _tip = self.realign_fixture()
        self.publish_from_other_clone({'ignored.txt': 'remote\n'})
        with (self.repo / '.git/info/exclude').open('a') as handle:
            handle.write('ignored.txt\n')
        index = (self.repo / '.git/index').read_bytes()
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        real_git = module.git

        def create_after_backup(repo_root, *args, **kwargs):
            result = real_git(repo_root, *args, **kwargs)
            if args and args[0] == 'update-ref' and args[1].startswith('refs/backup/'):
                (self.repo / 'ignored.txt').write_text('created during backup\n')
            return result

        with mock.patch.object(module, 'git', side_effect=create_after_backup):
            with self.assertRaisesRegex(module.SyncwheelError, 'ignored obstruction: ignored.txt'):
                module.journal_realign(self.repo, manifest, apply=True)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git/index').read_bytes(), index)
        self.assertEqual((self.repo / 'ignored.txt').read_text(), 'created during backup\n')
        self.assertFalse((self.repo / '.git/index.lock').exists())

    def test_realign_rolls_back_remote_files_matching_ignore_rules(self):
        _first, head, _tip = self.realign_fixture()
        self.publish_from_other_clone({'ignored.txt': 'remote\n'})
        with (self.repo / '.git/info/exclude').open('a') as handle:
            handle.write('ignored.txt\n')
        (self.repo / 'notes.txt').write_text('local working bytes\n')
        (self.repo / 'untracked.txt').write_text('keep\n')
        index = (self.repo / '.git/index').read_bytes()
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        real_git, real_replace = module.git, os.replace
        for failure in ('ref', 'index'):
            def reject_ref(repo_root, *args, **kwargs):
                if failure == 'ref' and args[:2] == ('update-ref', 'refs/heads/journal'):
                    return subprocess.CompletedProcess([], 1, '', 'injected ref rejection')
                return real_git(repo_root, *args, **kwargs)
            def reject_index(source, target):
                if failure == 'index' and Path(source).name == 'index.lock' and Path(target).name == 'index':
                    raise OSError('injected index installation failure')
                return real_replace(source, target)
            with self.subTest(failure=failure), mock.patch.object(module, 'git', side_effect=reject_ref), \
                    mock.patch.object(os, 'replace', side_effect=reject_index):
                with self.assertRaisesRegex(module.SyncwheelError, 'ref lease lost|index alignment failed'):
                    module.journal_realign(self.repo, manifest, apply=True)
            self.assertEqual(self.git('rev-parse', 'HEAD'), head)
            self.assertEqual((self.repo / '.git/index').read_bytes(), index)
            self.assertEqual((self.repo / 'notes.txt').read_text(), 'local working bytes\n')
            self.assertEqual((self.repo / 'untracked.txt').read_text(), 'keep\n')
            self.assertFalse((self.repo / 'ignored.txt').exists())
            self.assertFalse((self.repo / '.git/index.lock').exists())

    def test_realign_ref_rejection_restores_dirty_files_and_index(self):
        _first, head, _remote_tip = self.realign_fixture()
        (self.repo / 'notes.txt').write_text('staged\n')
        self.git('add', 'notes.txt')
        (self.repo / 'notes.txt').write_text('unstaged\n')
        (self.repo / 'untracked.txt').write_text('keep\n')
        index = (self.repo / '.git/index').read_bytes()
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        real_git = module.git

        def reject_ref(repo_root, *args, **kwargs):
            if args[:2] == ('update-ref', 'refs/heads/journal'):
                return subprocess.CompletedProcess([], 1, '', 'injected ref rejection')
            return real_git(repo_root, *args, **kwargs)

        with mock.patch.object(module, 'git', side_effect=reject_ref):
            with self.assertRaisesRegex(module.SyncwheelError, 'ref lease lost'):
                module.journal_realign(self.repo, manifest, apply=True)

        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git/index').read_bytes(), index)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'unstaged\n')
        self.assertEqual((self.repo / 'untracked.txt').read_text(), 'keep\n')
        self.assertFalse((self.repo / '.git/index.lock').exists())

    def test_snapshot_modified_new_deleted_excluded_and_idempotent(self):
        (self.repo / 'notes.txt').write_text('two\n')
        (self.repo / 'new.txt').write_text('new\n')
        (self.repo / 'delete.txt').write_text('delete\n')
        self.git('add', 'delete.txt')
        self.git('commit', '-q', '-m', 'seed deletion')
        self.git('push', '-q', 'origin', 'journal')
        (self.repo / 'delete.txt').unlink()
        (self.repo / 'excluded').mkdir()
        (self.repo / 'excluded' / 'keep.txt').write_text('local\n')
        before_tree = self.git('status', '--porcelain')

        planned = json.loads(self.cli('journal', 'snapshot').stdout)
        self.assertEqual({item['path'] for item in planned['admitted']}, {'notes.txt', 'new.txt', 'delete.txt'})
        self.assertEqual([item['path'] for item in planned['excluded']], ['excluded/keep.txt'])
        applied = json.loads(self.cli('journal', 'snapshot', '--apply').stdout)
        self.assertTrue(applied['changed'])
        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')
        self.assertTrue((self.repo / 'excluded' / 'keep.txt').exists())
        second = json.loads(self.cli('journal', 'snapshot', '--apply').stdout)
        self.assertFalse(second['changed'])
        self.assertIn('excluded/', self.git('status', '--porcelain'))
        self.assertTrue(before_tree)

    def test_publish_plan_compacts_excluded_and_status_keeps_paths(self):
        (self.repo / 'notes.txt').write_text('two\n')
        (self.repo / 'excluded').mkdir()
        (self.repo / 'excluded' / 'first.txt').write_text('first\n')
        (self.repo / 'excluded' / 'second.txt').write_text('second\n')

        planned = json.loads(self.cli('journal', 'publish').stdout)
        self.assertEqual(planned['excluded_count'], 2)
        self.assertNotIn('excluded', planned)
        self.assertEqual(planned['pull']['kept_local_count'], 0)
        self.assertNotIn('kept_local', planned['pull'])
        self.assertEqual([item['path'] for item in planned['admitted']], ['notes.txt'])
        self.assertIn('rejected', planned)
        self.assertIn('identical_dirty', planned['pull'])
        self.assertIn('conflicts', planned['pull'])

        status = json.loads(self.cli('journal', 'status', '--json').stdout)
        self.assertEqual(
            [item['path'] for item in status['excluded']],
            ['excluded/first.txt', 'excluded/second.txt'],
        )

    def test_rejects_oversize_secret_sensitive_and_dirty_index(self):
        (self.repo / 'large.txt').write_text('x' * 33)
        result = self.cli('journal', 'snapshot', expected=2)
        self.assertIn('oversize', result.stderr)
        (self.repo / 'large.txt').unlink()
        (self.repo / 'secret.txt').write_text('-----BEGIN PRIVATE KEY-----\n')
        result = self.cli('journal', 'snapshot', expected=2)
        self.assertIn('high-confidence secret', result.stderr)
        (self.repo / 'secret.txt').unlink()
        (self.repo / '.env').write_text('SAFE=value\n')
        result = self.cli('journal', 'snapshot', expected=2)
        self.assertIn('sensitive path', result.stderr)
        (self.repo / '.env').unlink()
        (self.repo / 'notes.txt').write_text('staged\n')
        self.git('add', 'notes.txt')
        result = self.cli('journal', 'snapshot', expected=2)
        self.assertIn('clean real index', result.stderr)

    def test_secret_after_first_mebibyte_is_rejected(self):
        manifest_path = self.repo / '.syncwheel' / 'manifest.json'
        data = json.loads(manifest_path.read_text())
        data['journal']['max_file_bytes'] = 2 * 1024 * 1024
        manifest_path.write_text(json.dumps(data))
        self.git('add', '.syncwheel/manifest.json')
        self.git('commit', '-q', '-m', 'raise limit')
        (self.repo / 'late-secret.bin').write_bytes(
            b'x' * (1024 * 1024 + 64) + b'-----BEGIN PRIVATE KEY-----\n'
        )
        result = self.cli('journal', 'snapshot', expected=2)
        self.assertIn('high-confidence secret', result.stderr)

    def test_concurrent_content_change_stops(self):
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        (self.repo / 'notes.txt').write_text('changed\n')
        original = module.journal_read_admitted_file

        def changing(path, limit):
            value = original(path, limit)
            path.write_text('raced\n')
            return value

        with mock.patch.object(module, 'journal_read_admitted_file', side_effect=changing):
            with self.assertRaisesRegex(module.SyncwheelError, 'content changed'):
                module.journal_snapshot(self.repo, manifest, apply=True)

    def test_real_index_lock_blocks_concurrent_add_without_data_loss(self):
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        (self.repo / 'notes.txt').write_text('changed\n')
        (self.repo / 'excluded').mkdir()
        (self.repo / 'excluded' / 'concurrent.txt').write_text('concurrent\n')
        original = module.journal_file_fingerprint
        attempts = []

        def attempt_add(path):
            if not attempts:
                attempts.append(subprocess.run(
                    ['git', 'add', 'excluded/concurrent.txt'], cwd=self.repo,
                    text=True, capture_output=True,
                ))
            return original(path)

        with mock.patch.object(module, 'journal_file_fingerprint', side_effect=attempt_add):
            result = module.journal_snapshot(self.repo, manifest, apply=True)
        self.assertTrue(result['changed'])
        self.assertNotEqual(attempts[0].returncode, 0)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')
        self.assertIn('excluded/', self.git('status', '--porcelain'))

    def test_symlink_swap_during_admission_stops_without_external_read(self):
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        target = self.repo / 'notes.txt'
        outside = self.root / 'outside-secret.txt'
        target.write_text('changed\n')
        outside.write_text('outside secret\n')
        real_open = module.os.open
        swapped = False

        def swap_before_open(path, flags, *args, **kwargs):
            nonlocal swapped
            if Path(path) == target and not swapped:
                swapped = True
                target.unlink()
                target.symlink_to(outside)
            return real_open(path, flags, *args, **kwargs)

        with mock.patch.object(module.os, 'open', side_effect=swap_before_open):
            with self.assertRaisesRegex(module.SyncwheelError, 'rejected content'):
                module.journal_snapshot(self.repo, manifest, apply=False)
        self.assertTrue(target.is_symlink())

    def test_publish_catches_up_with_remote_ahead_before_snapshot(self):
        (self.repo / 'notes.txt').write_text('two\n')
        self.cli('journal', 'snapshot', '--apply')
        (self.repo / 'new.txt').write_text('new\n')
        self.cli('journal', 'snapshot', '--apply')
        published = json.loads(self.cli('journal', 'publish', '--apply').stdout)
        self.assertEqual(published['published_tip'], self.git('rev-parse', 'HEAD'))
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], published['published_tip'])

        other = self.root / 'other'
        subprocess.run(['git', 'clone', '-q', str(self.remote), str(other)], check=True)
        subprocess.run(['git', 'checkout', '-q', 'journal'], cwd=other, check=True)
        subprocess.run(['git', 'config', 'user.name', 'Other'], cwd=other, check=True)
        subprocess.run(['git', 'config', 'user.email', 'other@example.invalid'], cwd=other, check=True)
        (other / 'ahead.txt').write_text('ahead\n')
        subprocess.run(['git', 'add', 'ahead.txt'], cwd=other, check=True)
        subprocess.run(['git', 'commit', '-q', '-m', 'ahead'], cwd=other, check=True)
        subprocess.run(['git', 'push', '-q', 'origin', 'journal'], cwd=other, check=True)
        (self.repo / 'local.txt').write_text('local\n')
        (self.repo / 'excluded').mkdir()
        (self.repo / 'excluded' / 'keep.txt').write_text('excluded\n')
        caught_up = json.loads(self.cli('journal', 'publish', '--apply').stdout)
        self.assertEqual(caught_up['pull']['relation'], 'behind')
        self.assertEqual(caught_up['pull']['kept_local_count'], 2)
        self.assertNotIn('kept_local', caught_up['pull'])
        self.assertEqual(caught_up['excluded_count'], 1)
        self.assertNotIn('excluded', caught_up)
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], caught_up['published_tip'])
        self.assertTrue((self.repo / 'ahead.txt').exists())
        self.assertEqual(self.git('show', 'HEAD:local.txt'), 'local')

        subprocess.run(['git', 'pull', '-q', '--ff-only'], cwd=other, check=True)
        (other / 'ahead.txt').write_text('ahead again\n')
        subprocess.run(['git', 'commit', '-q', '-am', 'ahead again'], cwd=other, check=True)
        subprocess.run(['git', 'push', '-q', 'origin', 'journal'], cwd=other, check=True)
        (self.repo / 'local.txt').write_text('local again\n')
        self.cli('journal', 'snapshot', '--apply')
        self.cli('journal', 'publish', '--apply')
        self.assertEqual(self.git('show', 'HEAD:ahead.txt'), 'ahead again')

    def test_publish_replays_unpublished_snapshots_after_remote_merge(self):
        (self.repo / 'local.txt').write_text('first\n')
        self.cli('journal', 'snapshot', '--apply')
        first = self.git('rev-parse', 'HEAD')
        (self.repo / 'local.txt').write_text('second\n')
        self.cli('journal', 'snapshot', '--apply')
        second = self.git('rev-parse', 'HEAD')
        self.publish_from_other_clone({'remote.txt': 'merged\n'}, merge_pr=True)
        # Remote deliberately removes an untouched path. Replaying a full local
        # tree here would resurrect it, whereas snapshot diffs must not.
        remote_tip = self.publish_from_other_clone({}, deleted=('notes.txt',))
        (self.repo / 'new.txt').write_text('fresh\n')
        self.arm_ref_guard()

        plan = json.loads(self.cli('journal', 'publish').stdout)
        self.assertEqual(plan['pull']['relation'], 'diverged')
        self.assertEqual(self.git('rev-parse', 'HEAD'), second)
        result = json.loads(self.cli('journal', 'publish', '--apply').stdout)

        self.assertEqual(list(result['pull']['recovery']['replayed']), [first, second])
        self.assertEqual(self.git('rev-parse', 'HEAD~3'), remote_tip)
        self.assertEqual(self.git('show', 'HEAD:local.txt'), 'second')
        self.assertEqual(self.git('show', 'HEAD:remote.txt'), 'merged')
        self.assertEqual(self.git('show', 'HEAD:new.txt'), 'fresh')
        self.assertFalse((self.repo / 'notes.txt').exists())
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0],
                         result['published_tip'])

    def test_snapshot_replays_before_recording_fresh_changes(self):
        first = self.local_commit()
        remote_tip = self.publish_from_other_clone({'remote.txt': 'merged\n'})
        (self.repo / 'new.txt').write_text('fresh\n')

        result = json.loads(self.cli('journal', 'snapshot', '--apply').stdout)

        self.assertIn(first, result['pull']['recovery']['replayed'])
        self.assertEqual(self.git('rev-parse', 'HEAD~2'), remote_tip)
        self.assertEqual(self.git('show', 'HEAD:new.txt'), 'fresh')
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0],
                         remote_tip)

    def test_automatic_replay_conflicts_preserve_local_state(self):
        for command in ('snapshot', 'publish'):
            with self.subTest(command=command):
                # Both commands must fail before recording any new snapshot.
                if command == 'snapshot':
                    head = self.local_commit('notes.txt', 'local\n')
                    remote_tip = self.publish_from_other_clone({'notes.txt': 'remote\n'})
                    (self.repo / 'fresh.txt').write_text('unfinished\n')
                    (self.repo / 'staged.txt').write_text('staged\n')
                    self.git('add', 'staged.txt')
                index = (self.repo / '.git' / 'index').read_bytes()
                status = self.git('status', '--porcelain')
                worktrees = self.git('worktree', 'list', '--porcelain')
                args = ('--path', 'fresh.txt') if command == 'snapshot' else ('--committed-only',)

                result = self.cli('journal', command, *args, '--apply', expected=2)

                self.assertIn('conflict', result.stderr)
                self.assertIn('notes.txt', result.stderr)
                self.assertIn(head, result.stderr)
                self.assertEqual(self.git('rev-parse', 'HEAD'), head)
                self.assertEqual((self.repo / '.git' / 'index').read_bytes(), index)
                self.assertEqual(self.git('status', '--porcelain'), status)
                self.assertEqual((self.repo / 'notes.txt').read_text(), 'local\n')
                self.assertEqual((self.repo / 'fresh.txt').read_text(), 'unfinished\n')
                self.assertEqual(self.git('worktree', 'list', '--porcelain'), worktrees)
                self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0],
                                 remote_tip)

    def test_publish_never_resurrects_remote_deletion_touched_by_snapshot(self):
        head = self.local_commit('notes.txt', 'local edit\n')
        remote_tip = self.publish_from_other_clone({}, deleted=('notes.txt',))
        index = (self.repo / '.git' / 'index').read_bytes()

        result = self.cli('journal', 'publish', '--apply', expected=2)

        self.assertIn('conflict', result.stderr)
        self.assertIn('notes.txt', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git' / 'index').read_bytes(), index)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'local edit\n')
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], remote_tip)
        self.assertNotIn('notes.txt', self.git('ls-tree', '--name-only', remote_tip).splitlines())

    def test_automatic_replay_rejects_delete_then_recreate_after_remote_deletion(self):
        (self.repo / 'notes.txt').unlink()
        self.cli('journal', 'snapshot', '--apply')
        (self.repo / 'notes.txt').write_text('recreated locally\n')
        self.cli('journal', 'snapshot', '--apply')
        head = self.git('rev-parse', 'HEAD')
        remote_tip = self.publish_from_other_clone({}, deleted=('notes.txt',))
        for command in ('snapshot', 'publish'):
            with self.subTest(command=command):
                index = (self.repo / '.git' / 'index').read_bytes()
                result = self.cli('journal', command, '--apply', expected=2)
                self.assertIn('conflict', result.stderr)
                self.assertIn('notes.txt', result.stderr)
                self.assertIn('refusing resurrection', result.stderr)
                self.assertEqual(self.git('rev-parse', 'HEAD'), head)
                self.assertEqual((self.repo / '.git' / 'index').read_bytes(), index)
                self.assertEqual((self.repo / 'notes.txt').read_text(), 'recreated locally\n')
                self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0],
                                 remote_tip)

    def test_publish_bootstraps_missing_remote_with_unpruned_tracking_ref(self):
        head = self.git('rev-parse', 'HEAD')
        subprocess.run(['git', '--git-dir', str(self.remote), 'update-ref', '-d',
                        'refs/heads/journal'], check=True)
        self.assertEqual(self.git('rev-parse', 'origin/journal'), head)

        result = json.loads(self.cli('journal', 'publish', '--committed-only', '--apply').stdout)

        self.assertEqual(result['pull']['relation'], 'remote-missing')
        self.assertIsNone(result['expected_remote_tip'])
        self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0], head)

    def test_recover_ref_rejection_preserves_unrefreshed_index_and_checkout(self):
        (self.repo / 'local.txt').write_text('local\n')
        self.cli('journal', 'snapshot', '--apply')
        head = self.git('rev-parse', 'HEAD')
        self.publish_from_other_clone({'remote.txt': 'remote\n'})
        index = (self.repo / '.git' / 'index').read_bytes()
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        real_git = module.git

        def reject_ref(repo_root, *args, **kwargs):
            if args[:2] == ('update-ref', 'refs/heads/journal'):
                return subprocess.CompletedProcess([], 1, '', 'injected ref rejection')
            return real_git(repo_root, *args, **kwargs)

        with mock.patch.object(module, 'git', side_effect=reject_ref):
            with self.assertRaisesRegex(module.SyncwheelError, 'ref lease lost'):
                module.journal_recover(self.repo, manifest, apply=True)

        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / '.git' / 'index').read_bytes(), index)
        self.assertEqual((self.repo / 'local.txt').read_text(), 'local\n')
        self.assertFalse((self.repo / 'remote.txt').exists())

    def test_publish_nothing_to_publish_never_pushes_or_moves_head(self):
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        before = self.git('rev-parse', 'HEAD')
        with mock.patch.object(module, 'run_authorized_push') as push:
            result = module.journal_publish(self.repo, manifest, apply=True)
        push.assert_not_called()
        self.assertFalse(result['changed'])
        self.assertEqual(result['published_tip'], before)
        self.assertEqual(self.git('rev-parse', 'HEAD'), before)

    def test_publish_uses_plain_fast_forward_push_after_replay(self):
        self.local_commit()
        self.publish_from_other_clone({'remote.txt': 'merged\n'})
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        real_push = module.run_authorized_push
        with mock.patch.object(module, 'run_authorized_push', wraps=real_push) as push:
            module.journal_publish(self.repo, manifest, apply=True, committed_only=True)
        command = push.call_args.args[1]
        self.assertEqual(command[:3], ['git', 'push', '--porcelain'])
        self.assertFalse(any(arg.startswith(('--force', '+')) for arg in command))

    def test_publish_bootstraps_missing_remote_journal_ref(self):
        subprocess.run(
            ['git', '--git-dir', str(self.remote), 'update-ref', '-d', 'refs/heads/journal'],
            check=True,
        )
        self.git('fetch', '-q', '--prune', 'origin')
        (self.repo / 'notes.txt').write_text('bootstrap\n')

        published = json.loads(self.cli('journal', 'publish', '--apply').stdout)

        self.assertEqual(published['expected_remote_tip'], None)
        self.assertEqual(published['published_tip'], self.git('rev-parse', 'HEAD'))
        self.assertEqual(
            self.git('ls-remote', 'origin', 'refs/heads/journal').split()[0],
            published['published_tip'],
        )

    def test_publish_push_rejection_stops(self):
        module = self.load_module()
        args = mock.Mock(repo=None, manifest=None, personal=None, apply=True)
        (self.repo / 'notes.txt').write_text('two\n')
        real_git = module.git

        def reject_push(repo_root, *git_args, **kwargs):
            if git_args and git_args[0] == 'push':
                return subprocess.CompletedProcess([], 1, '', 'stale info')
            return real_git(repo_root, *git_args, **kwargs)

        old_cwd = os.getcwd()
        os.chdir(self.repo)
        try:
            head = self.git('rev-parse', 'HEAD')
            with mock.patch.object(module, 'git', side_effect=reject_push):
                with self.assertRaisesRegex(module.SyncwheelError, 'push rejected'):
                    module.command_journal_publish(args)
        finally:
            os.chdir(old_cwd)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'two\n')
        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')
        self.assertEqual(self.git('status', '--porcelain'), 'M notes.txt')

    def publish_from_other_clone(self, files, deleted=(), merge_pr=False):
        other = self.root / 'other'
        if not other.exists():
            subprocess.run(['git', 'clone', '-q', str(self.remote), str(other)], check=True)
            subprocess.run(['git', 'checkout', '-q', 'journal'], cwd=other, check=True)
            subprocess.run(['git', 'config', 'user.name', 'Other'], cwd=other, check=True)
            subprocess.run(['git', 'config', 'user.email', 'other@example.invalid'], cwd=other, check=True)
        subprocess.run(['git', 'pull', '-q', '--ff-only'], cwd=other, check=True)
        if merge_pr:
            subprocess.run(['git', 'checkout', '-q', '-b', 'journal-change'], cwd=other, check=True)
        for name, content in files.items():
            (other / name).write_text(content)
            subprocess.run(['git', 'add', name], cwd=other, check=True)
        for name in deleted:
            subprocess.run(['git', 'rm', '-q', name], cwd=other, check=True)
        subprocess.run(['git', 'commit', '-q', '-m', 'remote update'], cwd=other, check=True)
        if merge_pr:
            subprocess.run(['git', 'checkout', '-q', 'journal'], cwd=other, check=True)
            subprocess.run(['git', 'merge', '-q', '--no-ff', '-m', 'Merge journal change',
                            'journal-change'], cwd=other, check=True)
        subprocess.run(['git', 'push', '-q', 'origin', 'journal'], cwd=other, check=True)
        return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=other, text=True).strip()

    def arm_ref_guard(self):
        (self.repo / '.syncwheel' / 'profile.local.json').unlink()
        self.cli('hooks', 'install', '--apply')
        guard = json.loads((self.repo / '.git' / 'syncwheel' / 'guard.json').read_text())
        self.assertEqual(guard['integrationBranch'], 'journal')

    def test_pull_fast_forwards_behind_branch_and_reports_aligned_or_ahead(self):
        head = self.git('rev-parse', 'HEAD')
        aligned = json.loads(self.cli('journal', 'pull', '--apply').stdout)
        self.assertEqual((aligned['relation'], aligned['changed']), ('aligned', False))

        tip = self.publish_from_other_clone({'remote.txt': 'remote\n'})
        planned = json.loads(self.cli('journal', 'pull').stdout)
        self.assertEqual((planned['relation'], planned['changed']), ('behind', False))
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)

        pulled = json.loads(self.cli('journal', 'pull', '--apply').stdout)
        self.assertEqual((pulled['relation'], pulled['changed']), ('behind', True))
        self.assertEqual(pulled['changed_paths'], ['remote.txt'])
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertEqual((self.repo / 'remote.txt').read_text(), 'remote\n')

        (self.repo / 'local.txt').write_text('local\n')
        self.cli('journal', 'snapshot', '--apply')
        ahead = json.loads(self.cli('journal', 'pull', '--apply').stdout)
        self.assertEqual((ahead['relation'], ahead['changed']), ('ahead', False))

    def test_pull_refuses_divergence_and_changes_that_differ_from_the_remote_tip(self):
        self.publish_from_other_clone({'notes.txt': 'remote\n'})
        (self.repo / 'notes.txt').write_text('local edit\n')
        head = self.git('rev-parse', 'HEAD')
        result = self.cli('journal', 'pull', '--apply', expected=2)
        self.assertIn('differ from the remote tip: notes.txt', result.stderr)
        self.assertIn('--park-conflicts', result.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'local edit\n')

        self.git('add', 'notes.txt')
        result = self.cli('journal', 'pull', '--apply', expected=2)
        self.assertIn('differ from the remote tip: notes.txt', result.stderr)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), 'notes.txt')
        self.git('reset', '-q', 'notes.txt')

        self.local_commit('notes.txt', 'local edit\n')
        result = self.cli('journal', 'pull', '--apply', expected=2)
        self.assertIn('diverged', result.stderr)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'local edit\n')

    def test_pull_accepts_local_changes_identical_to_the_remote_tip(self):
        (self.repo / 'gone.txt').write_text('gone\n')
        self.git('add', 'gone.txt')
        self.git('commit', '-q', '-m', 'seed deletion')
        self.git('push', '-q', 'origin', 'journal')
        tip = self.publish_from_other_clone(
            {'notes.txt': 'same\n', 'added.txt': 'added\n'}, deleted=('gone.txt',)
        )
        (self.repo / 'notes.txt').write_text('same\n')
        (self.repo / 'added.txt').write_text('added\n')
        (self.repo / 'gone.txt').unlink()
        (self.repo / 'excluded').mkdir()

        planned = json.loads(self.cli('journal', 'pull').stdout)
        self.assertEqual(planned['identical_dirty'], ['added.txt', 'gone.txt', 'notes.txt'])
        pulled = json.loads(self.cli('journal', 'pull', '--apply').stdout)

        self.assertTrue(pulled['changed'])
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_pull_moves_the_branch_under_an_armed_ref_guard(self):
        self.arm_ref_guard()
        tip = self.publish_from_other_clone({'remote.txt': 'remote\n'})
        self.git('fetch', '-q', 'origin')
        head = self.git('rev-parse', 'HEAD')

        refused = subprocess.run(
            ['git', 'merge', '--ff-only', 'origin/journal'], cwd=self.repo,
            text=True, capture_output=True,
        )
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn('refusing unauthorized primary integration ref move', refused.stderr)
        self.assertEqual(self.git('rev-parse', 'HEAD'), head)
        # The refused fast-forward already rewrote the index and worktree.
        self.assertEqual(self.git('diff', '--cached', '--name-only'), 'remote.txt')

        pulled = json.loads(self.cli('journal', 'pull', '--apply').stdout)

        self.assertTrue(pulled['changed'])
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_pull_keeps_local_changes_the_remote_did_not_touch(self):
        tip = self.publish_from_other_clone({'remote.txt': 'remote\n'})
        (self.repo / 'notes.txt').write_text('local edit\n')
        (self.repo / 'mine.txt').write_text('mine\n')

        pulled = json.loads(self.cli('journal', 'pull', '--apply').stdout)

        self.assertEqual(pulled['kept_local'], ['mine.txt', 'notes.txt'])
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'local edit\n')
        self.assertEqual((self.repo / 'mine.txt').read_text(), 'mine\n')

    def test_pull_treats_a_file_directory_clash_as_a_conflict(self):
        self.publish_from_other_clone({'clash': 'remote file\n'})
        (self.repo / 'clash').mkdir()
        (self.repo / 'clash' / 'inner.txt').write_text('local\n')
        result = self.cli('journal', 'pull', '--apply', expected=2)
        self.assertIn('clash/inner.txt', result.stderr)

    def test_park_conflicts_merges_disjoint_edits_back_into_the_worktree(self):
        lines = ''.join(f'line {number}\n' for number in range(1, 9))
        manifest_path = self.repo / '.syncwheel' / 'manifest.json'
        data = json.loads(manifest_path.read_text())
        data['journal']['max_file_bytes'] = 4096
        manifest_path.write_text(json.dumps(data, indent=2) + '\n')
        (self.repo / 'log.md').write_text(lines)
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'seed log')
        self.git('push', '-q', 'origin', 'journal')
        tip = self.publish_from_other_clone({'log.md': lines.replace('line 8', 'remote 8')})
        (self.repo / 'log.md').write_text(lines.replace('line 1', 'local 1'))

        pulled = json.loads(self.cli('journal', 'pull', '--apply', '--park-conflicts').stdout)

        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertFalse(pulled['resolution_required'])
        self.assertEqual(pulled['parked']['entries'][0]['status'], 'merged')
        merged = (self.repo / 'log.md').read_text()
        self.assertIn('local 1', merged)
        self.assertIn('remote 8', merged)
        published = json.loads(self.cli('journal', 'publish', '--apply').stdout)
        self.assertEqual(self.git('show', f"{published['published_tip']}:log.md") + '\n', merged)

    def test_park_conflicts_leaves_overlapping_edits_for_the_resolver(self):
        tip = self.publish_from_other_clone({'notes.txt': 'remote\n'})
        (self.repo / 'notes.txt').write_text('local\n')

        result = self.cli('journal', 'pull', '--apply', '--park-conflicts')
        pulled = json.loads(result.stdout)

        self.assertIn('unresolved conflicts parked', result.stderr)
        self.assertTrue(pulled['resolution_required'])
        entry = pulled['parked']['entries'][0]
        self.assertEqual((entry['path'], entry['status']), ('notes.txt', 'conflict'))
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'remote\n')
        self.assertEqual(Path(entry['ours']).read_text(), 'local\n')
        conflict = Path(entry['conflict']).read_text()
        self.assertIn('<<<<<<< local', conflict)
        self.assertIn('>>>>>>> remote', conflict)
        record = json.loads((Path(pulled['parked']['directory']) / 'conflicts.json').read_text())
        self.assertEqual(record['entries'][0]['status'], 'conflict')

    def test_scheduler_is_hermetic_dry_run_apply_status_remove(self):
        fake_bin = self.root / 'bin'
        fake_bin.mkdir()
        log = self.root / 'systemctl.log'
        systemctl = fake_bin / 'systemctl'
        unarmed = self.root / 'unarmed'
        systemctl.write_text(
            f'#!/bin/sh\necho "$@" >> "{log}"\n'
            f'if [ "$2" = show ]; then if [ -e "{unarmed}" ]; '
            'then echo infinity; else echo 123456; fi; fi\nexit 0\n'
        )
        systemctl.chmod(0o755)
        unit_dir = self.root / 'systemd'
        odd_executable = self.root / 'bin % space' / 'sync"wheel'
        odd_executable.parent.mkdir()
        odd_executable.write_text('#!/bin/sh\n')
        odd_executable.chmod(0o755)
        env = {
            'SYNCWHEEL_SYSTEMD_USER_DIR': str(unit_dir),
            'SYNCWHEEL_SYSTEMCTL': str(systemctl),
            'SYNCWHEEL_EXECUTABLE': str(odd_executable),
        }
        plan = json.loads(self.cli('journal', 'schedule', 'install', env=env).stdout)
        self.assertFalse(Path(plan['service_path']).exists())
        self.assertFalse(log.exists())
        self.cli('journal', 'schedule', 'install', '--apply', env=env)
        service = Path(plan['service_path']).read_text()
        timer = Path(plan['timer_path']).read_text()
        self.assertIn('bin %% space', service)
        self.assertIn('sync\\"wheel', service)
        self.assertIn(str(self.repo.resolve()), service)
        self.assertIn('OnActiveSec=30m', timer)
        self.assertIn('OnUnitInactiveSec=30m', timer)
        self.assertNotIn('Persistent=true', timer)
        legacy_timer = timer.replace('OnActiveSec=30m\n', '').replace(
            'OnUnitInactiveSec=30m\n', 'OnUnitInactiveSec=30m\nPersistent=true\n'
        )
        Path(plan['timer_path']).write_text(legacy_timer)
        self.cli('journal', 'schedule', 'install', '--apply', env=env)
        self.assertEqual(Path(plan['timer_path']).read_text(), timer)
        self.assertIn(f'--user restart {plan["unit_id"]}.timer', log.read_text())
        Path(plan['timer_path']).write_text('foreign\n')
        collision = self.cli('journal', 'schedule', 'install', '--apply', expected=2, env=env)
        self.assertIn('collision', collision.stderr)
        Path(plan['timer_path']).write_text(timer)
        Path(plan['service_path']).write_text('foreign\n')
        collision = self.cli('journal', 'schedule', 'remove', '--apply', expected=2, env=env)
        self.assertIn('collision', collision.stderr)
        Path(plan['service_path']).write_text(service)
        status = json.loads(self.cli('journal', 'schedule', 'status', env=env).stdout)
        self.assertTrue(status['installed'])
        self.assertTrue(status['enabled'])
        self.assertTrue(status['armed'])
        unarmed.touch()
        status = json.loads(self.cli('journal', 'schedule', 'status', env=env).stdout)
        self.assertTrue(status['enabled'])
        self.assertFalse(status['armed'])
        self.assertEqual(status['next_elapse_monotonic'], 'infinity')
        unarmed.unlink()
        self.cli('journal', 'schedule', 'remove', env=env)
        self.assertTrue(Path(plan['service_path']).exists())
        self.cli('journal', 'schedule', 'remove', '--apply', env=env)
        self.assertFalse(Path(plan['service_path']).exists())

    def test_scheduler_install_refuses_an_unresolvable_cli(self):
        bare_bin = self.root / 'bare-bin'
        bare_bin.mkdir()
        (bare_bin / 'git').symlink_to(shutil.which('git'))
        (bare_bin / 'python3').symlink_to(sys.executable)
        result = self.cli(
            'journal', 'schedule', 'install', '--apply', expected=2,
            env={'PATH': str(bare_bin)},
        )
        self.assertIn('stable syncwheel CLI is not resolvable', result.stderr)

    def test_scheduler_disable_failure_preserves_units(self):
        unit_dir = self.root / 'systemd-failure'
        systemctl = self.root / 'failing-systemctl'
        systemctl.write_text('#!/bin/sh\n[ "$2" = disable ] && exit 9\nexit 0\n')
        systemctl.chmod(0o755)
        env = {
            'SYNCWHEEL_SYSTEMD_USER_DIR': str(unit_dir),
            'SYNCWHEEL_SYSTEMCTL': str(systemctl),
            'SYNCWHEEL_EXECUTABLE': str(CLI),
        }
        installed = json.loads(self.cli(
            'journal', 'schedule', 'install', '--apply', env=env
        ).stdout)
        result = self.cli('journal', 'schedule', 'remove', '--apply', expected=2, env=env)
        self.assertIn('command failed', result.stderr)
        self.assertTrue(Path(installed['service_path']).exists())
        self.assertTrue(Path(installed['timer_path']).exists())

    def test_delivery_commands_are_forbidden(self):
        result = self.cli('stack', 'list', expected=2)
        self.assertIn('forbidden', result.stderr)
        result = self.cli('plan', expected=2)
        self.assertIn('forbidden', result.stderr)

    def test_manifest_requires_explicit_allowlist_and_size_but_defaults_interval(self):
        module = self.load_module()
        manifest_path = self.repo / '.syncwheel' / 'manifest.json'
        data = json.loads(manifest_path.read_text())
        del data['journal']['interval']
        manifest_path.write_text(json.dumps(data))
        manifest, _ = module.load_manifest(self.repo)
        self.assertEqual(manifest['journal']['interval'], '30m')
        del data['journal']['include']
        manifest_path.write_text(json.dumps(data))
        with self.assertRaisesRegex(module.SyncwheelError, 'journal.include'):
            module.load_manifest(self.repo)

    def test_primary_checkout_accepts_the_journal_branch(self):
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)

        primary = module.primary_checkout_state(self.repo, manifest)

        self.assertEqual(primary['branch'], 'journal')
        self.assertEqual(primary['expected_branch'], 'journal')
        self.assertTrue(primary['compliant'])


if __name__ == '__main__':
    unittest.main()


class JournalScopedOperationsTest(unittest.TestCase):
    setUp = JournalModeTest.setUp
    tearDown = JournalModeTest.tearDown
    git = JournalModeTest.git
    cli = JournalModeTest.cli
    load_module = JournalModeTest.load_module
    def test_committed_only_publish_leaves_dirty_files_uncommitted(self):
        (self.repo / 'notes.txt').write_text('committed\n')
        self.git('add', 'notes.txt')
        self.git('commit', '-qm', 'Record completed operation')
        tip = self.git('rev-parse', 'HEAD')
        (self.repo / 'notes.txt').write_text('unfinished\n')
        (self.repo / 'secret.env').write_text('PRIVATE_KEY=unfinished\n')
        planned = json.loads(self.cli('journal', 'publish', '--committed-only').stdout)
        self.assertEqual(planned['admitted'], [])
        result = json.loads(self.cli('journal', 'publish', '--committed-only', '--apply').stdout)
        self.assertEqual(result['published_tip'], tip)
        self.assertEqual(self.git('rev-parse', 'HEAD'), tip)
        self.assertEqual((self.repo / 'notes.txt').read_text(), 'unfinished\n')
        self.assertEqual(self.git('ls-remote', '--heads', 'origin', 'journal').split()[0], tip)

    def test_exact_snapshot_preserves_unrelated_staged_and_dirty(self):
        (self.repo / 'notes.txt').write_text('selected\n')
        (self.repo / 'staged.txt').write_text('staged\n')
        self.git('add', 'staged.txt')
        (self.repo / 'staged.txt').write_text('new unstaged bytes\n')
        (self.repo / 'other.env').write_text('unfinished secret\n')
        staged_before = self.git('ls-files', '--stage', '--', 'staged.txt')
        result = json.loads(self.cli('journal', 'snapshot', '--path', 'notes.txt', '--apply').stdout)
        self.assertTrue(result['changed'])
        self.assertEqual(self.git('diff-tree', '--no-commit-id', '--name-only', '-r', 'HEAD'), 'notes.txt')
        self.assertEqual(self.git('ls-files', '--stage', '--', 'staged.txt'), staged_before)
        self.assertEqual((self.repo / 'staged.txt').read_text(), 'new unstaged bytes\n')
        self.assertEqual(self.git('diff', '--cached', '--name-only'), 'staged.txt')
        again = json.loads(self.cli('journal', 'snapshot', '--path', 'notes.txt', '--apply').stdout)
        self.assertFalse(again['changed'])

    def test_exact_snapshot_rejects_traversal(self):
        result = self.cli('journal', 'snapshot', '--path', '../escape', expected=2)
        self.assertIn('exact repo-relative', result.stderr)

    def test_schedule_committed_only_uses_requested_command(self):
        module = self.load_module()
        manifest, _ = module.load_manifest(self.repo)
        service, _ = module.journal_unit_contents(self.repo, manifest, committed_only=True)
        self.assertIn('--committed-only --apply', service)

    def configure_delivery(self, tracking='git-tracked'):
        path = self.repo / '.syncwheel/manifest.json'
        path.write_text(json.dumps({
            'version': 3, 'repository_mode': 'delivery',
            'syncwheel_tracking': tracking,
            'defaults': {'canonical_remote': 'origin', 'publication_remote': 'origin',
                         'base_ref': 'origin/journal'},
            'integration': {'branch': 'journal', 'base': 'origin/journal', 'stacks': []},
            'stacks': [], 'channels': [], 'coordination': {'mode': 'disabled', 'id': 'mode-test', 'remote': 'origin',
                             'state_branch': 'syncwheel/state/mode-test'},
            'customMetadata': {'preserve': True},
        }))
        if tracking == 'local-only':
            self.load_module().ensure_syncwheel_metadata_excluded(self.repo, tracking)
            self.git('rm', '--cached', '.syncwheel/manifest.json')
        else:
            self.git('add', '.syncwheel/manifest.json')
        self.git('commit', '-qm', 'Configure delivery fixture')
        self.git('branch', 'main')
        return path

    def test_mode_migration_plan_apply_preserves_manifest_and_archives(self):
        path = self.configure_delivery()
        original = path.read_bytes()
        index_exclude = self.repo / '.git' / 'info' / 'exclude'
        before_exclude = index_exclude.read_bytes()
        ignore = self.repo / '.gitignore'
        args = ('repo', 'mode', 'set', 'journal', '--branch', 'main', '--reason', 'Converged linear history')
        planned = json.loads(self.cli(*args).stdout)
        self.assertEqual(path.read_bytes(), original)
        self.assertFalse(ignore.exists())
        self.assertEqual(index_exclude.read_bytes(), before_exclude)
        self.assertEqual(planned['manifest']['version'], 1)
        self.assertNotIn('coordination', planned['manifest'])
        applied = json.loads(self.cli(*args, '--apply').stdout)
        manifest = json.loads(path.read_text())
        self.assertEqual(self.git('branch', '--show-current'), 'main')
        self.assertEqual(manifest['customMetadata'], {'preserve': True})
        self.assertNotIn('integration', manifest)
        self.assertEqual(manifest['syncwheel_tracking'], 'git-tracked')
        self.assertIn('.syncwheel/ledger/', ignore.read_text().splitlines())
        self.assertEqual(index_exclude.read_bytes(), before_exclude)
        self.assertEqual(self.git('ls-files', '--', '.syncwheel/manifest.json'), '.syncwheel/manifest.json')
        self.assertEqual((Path(applied['archive']) / 'manifest.json').read_bytes(), original)
        self.assertTrue(applied['archive_refs'])

    def test_mode_migration_preserves_local_only_exclusions(self):
        path = self.configure_delivery(tracking='local-only')
        module = self.load_module()
        ignore = self.repo / '.gitignore'
        exclude = self.repo / '.git' / 'info' / 'exclude'
        before_exclude = exclude.read_bytes()
        self.assertIn(module.SYNCWHEEL_LOCAL_EXCLUDE_MARKER, before_exclude.decode())
        self.assertFalse(ignore.exists())
        self.assertEqual(self.git('check-ignore', '.syncwheel/manifest.json'), '.syncwheel/manifest.json')
        args = ('repo', 'mode', 'set', 'journal', '--branch', 'main', '--reason', 'Converged linear history')
        self.cli(*args)
        self.assertFalse(ignore.exists())
        self.assertEqual(exclude.read_bytes(), before_exclude)
        self.cli(*args, '--apply')
        manifest = json.loads(path.read_text())
        self.assertEqual(manifest['repository_mode'], 'journal')
        self.assertEqual(manifest['syncwheel_tracking'], 'local-only')
        self.assertFalse(ignore.exists())
        self.assertEqual(exclude.read_bytes(), before_exclude)
        self.assertEqual(self.git('check-ignore', '.syncwheel/manifest.json'), '.syncwheel/manifest.json')
        self.assertEqual(self.git('ls-files', '--', '.syncwheel/manifest.json'), '')
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_mode_migration_refuses_unconverged_target(self):
        self.configure_delivery()
        self.git('branch', '-f', 'main', 'HEAD^')
        result = self.cli('repo', 'mode', 'set', 'journal', '--reason', 'Migration', expected=2)
        self.assertIn('converge first', result.stderr)

    def test_committed_only_timer_upgrades_owned_service_and_removes_safely(self):
        systemctl = self.root / 'systemctl'
        systemctl.write_text('#!/bin/sh\nexit 0\n')
        systemctl.chmod(0o755)
        env = {'SYNCWHEEL_SYSTEMCTL': str(systemctl),
               'SYNCWHEEL_SYSTEMD_USER_DIR': str(self.root / 'units')}
        planned = json.loads(self.cli('journal', 'schedule', 'install', env=env).stdout)
        self.cli('journal', 'schedule', 'install', '--apply', env=env)
        self.cli('journal', 'schedule', 'install', '--committed-only', '--apply', env=env)
        service = Path(planned['service_path'])
        self.assertIn('--committed-only --apply', service.read_text())
        self.cli('journal', 'schedule', 'remove', '--apply', env=env)
        self.assertFalse(service.exists())

    def test_snapshot_repeated_paths_including_deletion(self):
        (self.repo / 'new.txt').write_text('new\n')
        (self.repo / 'notes.txt').unlink()
        (self.repo / 'unselected.txt').write_text('unfinished\n')
        result = json.loads(self.cli('journal', 'snapshot', '--path', 'new.txt',
                                    '--path', 'notes.txt', '--apply').stdout)
        self.assertTrue(result['changed'])
        self.assertEqual(set(self.git('diff-tree', '--no-commit-id', '--name-only', '-r', 'HEAD').splitlines()),
                         {'new.txt', 'notes.txt'})
        self.assertEqual((self.repo / 'unselected.txt').read_text(), 'unfinished\n')

    def test_mode_missing_stable_cli_refuses_before_branch_or_manifest_mutation(self):
        path = self.configure_delivery()
        original = path.read_bytes()
        module = self.load_module()
        args = module.build_parser().parse_args([
            'repo', 'mode', 'set', 'journal', '--repo', str(self.repo),
            '--reason', 'Converged journal migration', '--apply',
        ])
        with mock.patch.object(module, 'managed_hook_syncwheel_command', return_value=None):
            with self.assertRaisesRegex(module.SyncwheelError, 'stable resolvable'):
                module.command_repo_mode_set(args)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.git('branch', '--show-current'), 'journal')
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_mode_failures_restore_original_branch_manifest_and_guard(self):
        path = self.configure_delivery()
        original = path.read_bytes()
        module = self.load_module()
        args = module.build_parser().parse_args([
            'repo', 'mode', 'set', 'journal', '--repo', str(self.repo),
            '--reason', 'Converged journal migration', '--apply',
        ])
        environment = {'PATH': str(self.stable_cli_dir) + os.pathsep + os.environ['PATH']}
        for function in ('save_manifest', 'install_managed_push_hook', 'append_ledger_event'):
            with self.subTest(function=function), mock.patch.dict(os.environ, environment):
                owner = importlib.import_module('syncwheel_manifest_store') if function == 'save_manifest' else module
                real = getattr(owner, function)
                injected = []
                guard, _ = module.inspect_primary_guard(self.repo)
                def fail_after(*positional, **keywords):
                    value = real(*positional, **keywords)
                    is_apply = function != 'install_managed_push_hook' or keywords.get('apply')
                    if is_apply and not injected:
                        injected.append(True)
                        raise RuntimeError('injected migration interruption')
                    return value
                with mock.patch.object(owner, function, side_effect=fail_after):
                    with self.assertRaisesRegex(RuntimeError, 'injected migration'):
                        module.command_repo_mode_set(args)
                self.assertEqual(path.read_bytes(), original)
                self.assertEqual(self.git('branch', '--show-current'), 'journal')
                self.assertEqual(self.git('status', '--porcelain'), '')
                self.assertEqual(module.inspect_primary_guard(self.repo)[0], guard)
                self.assertFalse((self.repo / '.git/syncwheel/mode-migration-pending.json').exists())
        with mock.patch.dict(os.environ, environment):
            module.command_repo_mode_set(args)
        self.assertEqual(json.loads(path.read_text())['repository_mode'], 'journal')

    def test_mode_rollback_preserves_concurrent_guard_change_and_pending_receipt(self):
        self.configure_delivery()
        module = self.load_module()
        args = module.build_parser().parse_args([
            'repo', 'mode', 'set', 'journal', '--repo', str(self.repo),
            '--reason', 'Converged journal migration', '--apply',
        ])
        real = module.install_managed_push_hook
        concurrent_guard = None
        def change_guard_then_fail(*positional, **keywords):
            nonlocal concurrent_guard
            result = real(*positional, **keywords)
            if keywords.get('apply'):
                manifest, _ = module.load_manifest(self.repo)
                module.save_primary_guard(self.repo, manifest, enabled=False,
                                          reason='Concurrent owner decision')
                concurrent_guard = module.inspect_primary_guard(self.repo)[0]
                raise RuntimeError('concurrent guard writer')
            return result
        with mock.patch.dict(os.environ, {'PATH': str(self.stable_cli_dir) + os.pathsep + os.environ['PATH']}):
            with mock.patch.object(module, 'install_managed_push_hook', side_effect=change_guard_then_fail):
                with self.assertRaisesRegex(module.SyncwheelError, 'guard lease lost'):
                    module.command_repo_mode_set(args)
        self.assertEqual(module.inspect_primary_guard(self.repo)[0], concurrent_guard)
        self.assertTrue((self.repo / '.git/syncwheel/mode-migration-pending.json').exists())

    def test_mode_interrupted_pending_receipt_can_be_retried_natively(self):
        self.configure_delivery()
        module = self.load_module()
        args = module.build_parser().parse_args([
            'repo', 'mode', 'set', 'journal', '--repo', str(self.repo),
            '--reason', 'Converged journal migration', '--apply',
        ])
        real = module.save_manifest
        def interrupt_after_save(*positional, **keywords):
            real(*positional, **keywords)
            raise RuntimeError('simulated abrupt interruption')
        with mock.patch.dict(os.environ, {'PATH': str(self.stable_cli_dir) + os.pathsep + os.environ['PATH']}):
            with mock.patch.object(importlib.import_module('syncwheel_manifest_store'), 'save_manifest', side_effect=interrupt_after_save), mock.patch.object(
                module, 'restore_pending_mode_migration', side_effect=RuntimeError('process stopped')
            ):
                with self.assertRaisesRegex(module.SyncwheelError, 'pending recovery retained'):
                    module.command_repo_mode_set(args)
            self.assertTrue((self.repo / '.git/syncwheel/mode-migration-pending.json').exists())
            module.command_repo_mode_set(args)
        self.assertFalse((self.repo / '.git/syncwheel/mode-migration-pending.json').exists())
        self.assertEqual(self.git('branch', '--show-current'), 'main')
