"""Synthetic Linux POSIX ACLs with an actual filesystem capability probe."""
import os
from pathlib import Path
import struct
import tempfile


ACCESS = 'system.posix_acl_access'
DEFAULT = 'system.posix_acl_default'


def acl_bytes(permission=4, *, directory=False):
    entries = ((1, 7 if directory else 6, 0xffffffff), (2, permission, 12345),
               (4, 5 if directory else 4, 0xffffffff),
               (16, 5 if directory else 4, 0xffffffff), (32, 0, 0xffffffff))
    return struct.pack('<I', 2) + b''.join(struct.pack('<HHI', *entry) for entry in entries)


def supports_acl():
    if not hasattr(os, 'setxattr'):
        return False
    try:
        with tempfile.TemporaryDirectory(prefix='syncwheel-acl-probe-') as tmp:
            path = Path(tmp) / 'probe'
            path.write_bytes(b'probe')
            os.setxattr(path, ACCESS, acl_bytes())
            os.setxattr(tmp, DEFAULT, acl_bytes(directory=True))
            return (os.getxattr(path, ACCESS) == acl_bytes()
                    and os.getxattr(tmp, DEFAULT) == acl_bytes(directory=True))
    except OSError:
        return False


ACL_SUPPORTED = supports_acl()
