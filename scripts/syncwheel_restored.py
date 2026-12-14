"""Ledger-owned retention of restored subjects until an explicitly named action."""

from pathlib import Path


RELEASED = 'delivered_worktree_restored_released'
DESK_IDENTITY = ('stack', 'path', 'branch', 'manifest', 'admin', 'identity', 'checkoutIdentity')


def same_subject(saved, current, *, desk=False):
    if not saved or not current:
        return False
    if not desk:
        from syncwheel_worktrees import governed_worktree_generation_token
        return saved['id'] == current['id'] and governed_worktree_generation_token(saved) == governed_worktree_generation_token(current)
    return all(saved.get(key) == current.get(key) for key in DESK_IDENTITY)


def restored_subjects(events):
    from syncwheel_delivered import DeliveredWorktrees
    return [operation for operation in DeliveredWorktrees.operations(events).values()
            if operation['state'] in {'restoring', 'restored'} and not operation.get('keep_released')]


def kept_lane(events, lane):
    return next((operation for operation in restored_subjects(events)
                 if same_subject(operation.get('saved_lane'), lane)), None)


def kept_subject(operation, record, lane=None, desk=None):
    if lane:
        return same_subject(operation.get('saved_lane'), lane)
    if desk:
        return same_subject(operation.get('saved_desk'), desk, desk=True)
    try:
        info = Path(record['path']).lstat()
        return [info.st_dev, info.st_ino] == operation['checkout_identity']
    except OSError:
        return False


def release_command(operation):
    if operation.get('saved_lane'):
        import shlex
        return 'syncwheel worktree release ' + shlex.quote(operation['saved_lane']['id']) + ' --reason restored-work-complete --apply'
    return 'syncwheel gc --apply --delivered --lane ' + operation['operation']
