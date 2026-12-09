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


def test_open_application_accepts_app_name_argument(monkeypatch):
    calls = []
    monkeypatch.setattr("sofia.tools.subprocess.Popen", lambda *args, **kwargs: calls.append(args[0]))

    with TemporaryDirectory() as directory:
        permissions = PermissionManager(Path(directory))
        permissions.set_mode("command_execution", "always")
        registry = ToolRegistry(permissions)

        result = registry.execute("open_application", {"app_name": "firefox"})

    assert result["ok"] is True
    assert calls == [["firefox"]]


def test_terminal_background_suffix_launches_without_shell(monkeypatch):
    calls = []
    monkeypatch.setattr("sofia.tools.subprocess.Popen", lambda *args, **kwargs: calls.append((args, kwargs)))

    with TemporaryDirectory() as directory:
        permissions = PermissionManager(Path(directory))
        permissions.set_mode("command_execution", "always")
        registry = ToolRegistry(permissions)

        result = registry.execute("terminal", {"command": "firefox &"})

    assert result["ok"] is True
    assert calls[0][0][0] == ["firefox"]
    assert calls[0][1]["start_new_session"] is True


def test_invalid_wait_duration_returns_recoverable_error():
    with TemporaryDirectory() as directory:
        registry = ToolRegistry(PermissionManager(Path(directory)))

        result = registry.execute("wait", {"seconds": "not-a-number"})

    assert result["ok"] is False
    assert "espera inválida" in result["output"].lower()


def test_inspect_environment_reports_real_directory(tmp_path):
    (tmp_path / "existing.txt").write_text("contenido", encoding="utf-8")
    permissions = PermissionManager(tmp_path)
    permissions.set_mode("screen_capture", "always")
    registry = ToolRegistry(permissions)

    result = registry.execute("inspect_environment", {"path": str(tmp_path)})

    assert result["ok"] is True
    assert result["output"]["path_exists"] is True
    assert "existing.txt" in result["output"]["entries"]


def test_screenshot_captures_all_monitors_with_private_file_permissions(monkeypatch, tmp_path):
    calls = []

    class FakeImage:
        def save(self, path):
            Path(path).write_bytes(b"image")

    def fake_grab(**kwargs):
        calls.append(kwargs)
        return FakeImage()

    monkeypatch.setattr("PIL.ImageGrab.grab", fake_grab)
    permissions = PermissionManager(tmp_path)
    permissions.set_mode("screen_capture", "always")
    registry = ToolRegistry(permissions)

    result = registry.execute("screenshot", {})
    screenshot = Path(result["output"])

    assert result["ok"] is True
    assert calls == [{"all_screens": True}]
    assert screenshot.stat().st_mode & 0o777 == 0o600
    screenshot.unlink()
