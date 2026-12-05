from pathlib import Path
from tempfile import TemporaryDirectory

from sofia.permissions import PermissionManager


def test_permission_modes_persist_and_never_denies():
    with TemporaryDirectory() as directory:
        manager = PermissionManager(Path(directory))
        manager.set_mode("file_delete", "never")
        assert manager.check("file_delete", "delete file")[0] is False


def test_permission_modes_load_from_disk():
    with TemporaryDirectory() as directory:
        manager = PermissionManager(Path(directory))
        manager.set_mode("command_execution", "always")
        reloaded = PermissionManager(Path(directory))
        assert reloaded.modes()["command_execution"] == "always"


def test_ask_permission_requires_approval():
    with TemporaryDirectory() as directory:
        manager = PermissionManager(Path(directory))
        allowed, reason = manager.check("file_write", "write test.txt")
        assert allowed is False
        assert reason == "authorization_required"
        assert manager.pending
