from pathlib import Path
from tempfile import TemporaryDirectory

from sofia.permissions import PermissionManager
from sofia.tools import ToolRegistry


def test_destructive_terminal_command_is_blocked():
    with TemporaryDirectory() as directory:
        permissions = PermissionManager(Path(directory))
        permissions.set_mode("command_execution", "always")
        registry = ToolRegistry(permissions)
        result = registry.execute("terminal", {"command": "rm -rf /tmp/test"})
        assert result["ok"] is False
        assert "bloqueado" in result["output"].lower()
