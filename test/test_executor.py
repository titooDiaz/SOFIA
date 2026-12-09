from pathlib import Path
import threading

from sofia.executor import TaskExecutor
from sofia.permissions import PermissionManager


class FakeProvider:
    def __init__(self, reviews=None):
        self.calls = 0
        self.reviews = list(reviews or [
            {
                "step_succeeded": False,
                "goal_complete": False,
                "blocked": False,
                "user_message": "",
                "next_action": {
                    "description": "Abrir Firefox de nuevo",
                    "tool": "terminal",
                    "arguments": {"command": "firefox"},
                },
            },
            {
                "step_succeeded": True,
                "goal_complete": False,
                "blocked": False,
                "user_message": "",
                "next_action": {
                    "description": "Verificar que abrió",
                    "tool": "wait",
                    "arguments": {"seconds": 1},
                },
            },
            {
                "step_succeeded": True,
                "goal_complete": True,
                "blocked": False,
                "user_message": "Listo, pude abrir Firefox.",
                "next_action": None,
            },
        ])

    def plan(self, instruction, context):
        self.calls += 1
        if self.calls == 1:
            return {
                "plan": [
                    {"description": "Abrir Firefox", "tool": "open_application", "arguments": {"app_name": "firefox"}},
                    {"description": "Verificar que abrió", "tool": "wait", "arguments": {"seconds": 1}},
                ]
            }
        return {
            "plan": [
                {"description": "Abrir Firefox de nuevo", "tool": "terminal", "arguments": {"command": "firefox"}}
            ]
        }

    def verify_step(self, instruction, step, result, previous_actions, screenshot_path):
        return self.reviews.pop(0)


class FakeMemory:
    def __init__(self):
        self.tasks = []

    def save_task(self, task):
        self.tasks.append(task)


class FakeTools:
    def __init__(self, screenshot_dir: Path):
        self.calls = []
        self.screenshot_dir = screenshot_dir
        self.screenshots = []

    def execute(self, tool, arguments):
        self.calls.append(tool)
        if tool == "screenshot":
            path = self.screenshot_dir / f"capture-{len(self.screenshots)}.png"
            path.write_bytes(b"fake screenshot")
            self.screenshots.append(path)
            return {"ok": True, "output": str(path)}
        if tool == "open_application":
            return {"ok": False, "output": "Nombre de aplicación inválido"}
        return {"ok": True, "output": "Listo"}


def screen_permissions(tmp_path: Path, mode="always"):
    permissions = PermissionManager(tmp_path)
    permissions.set_mode("screen_capture", mode)
    return permissions


def test_failed_action_is_replanned_then_pending_steps_continue(tmp_path: Path):
    provider = FakeProvider()
    memory = FakeMemory()
    messages = []
    executor = TaskExecutor(
        provider,
        screen_permissions(tmp_path),
        memory,
        retry_limit=1,
        on_progress=messages.append,
    )
    tools = FakeTools(tmp_path)
    executor.tools = tools

    result = executor.run("Abre Firefox y verifica")

    assert result["status"] == "completed"
    assert result["message"] == "Listo, pude abrir Firefox."
    assert tools.calls == [
        "open_application", "screenshot",
        "terminal", "screenshot",
        "wait", "screenshot",
    ]
    assert len(provider.reviews) == 0
    assert all(not path.exists() for path in tools.screenshots)
    assert memory.tasks == [result]


def test_task_reports_unrecovered_failure_after_retry_limit(tmp_path: Path):
    provider = FakeProvider(reviews=[{
        "step_succeeded": False,
        "goal_complete": False,
        "blocked": False,
        "user_message": "",
        "next_action": None,
    }])
    memory = FakeMemory()
    executor = TaskExecutor(provider, screen_permissions(tmp_path), memory, retry_limit=0)
    tools = FakeTools(tmp_path)
    executor.tools = tools

    result = executor.run("Abre Firefox")

    assert result["status"] == "error"
    assert result["message"] == "No pude abrir Firefox; ocurrió un error."
    assert len(result["failures"]) == 1
    assert tools.calls == ["open_application", "screenshot"]
    assert memory.tasks[0]["objective"] == "Abre Firefox"
    assert "completed" in memory.tasks[0]


def test_cancellation_stops_before_next_action(tmp_path: Path):
    cancel_event = threading.Event()
    executor = TaskExecutor(FakeProvider(), screen_permissions(tmp_path), FakeMemory())

    class CancellingTools:
        def __init__(self):
            self.calls = []

        def execute(self, tool, arguments):
            self.calls.append(tool)
            cancel_event.set()
            return {"ok": True, "output": "Listo"}

    tools = CancellingTools()
    executor.tools = tools

    result = executor.run("Abre Firefox", cancel_event=cancel_event)

    assert result["status"] == "stopped"
    assert tools.calls == ["open_application"]


def test_screenshot_permission_is_required_before_actions(tmp_path: Path):
    provider = FakeProvider()
    executor = TaskExecutor(
        provider,
        PermissionManager(tmp_path),
        FakeMemory(),
    )
    tools = FakeTools(tmp_path)
    executor.tools = tools

    result = executor.run("Abre Firefox")

    assert result["status"] == "waiting_authorization"
    assert "ambas pantallas" in result["message"]
    assert tools.calls == []


def test_login_blocker_does_not_claim_task_success(tmp_path: Path):
    provider = FakeProvider(reviews=[{
        "step_succeeded": True,
        "goal_complete": False,
        "blocked": True,
        "user_message": "Chrome requiere iniciar sesión. Inicia sesión para continuar.",
        "next_action": None,
    }])
    executor = TaskExecutor(provider, screen_permissions(tmp_path), FakeMemory())
    tools = FakeTools(tmp_path)
    executor.tools = tools

    result = executor.run("Busca teclados en Mercado Libre")

    assert result["status"] == "waiting_user"
    assert result["message"].startswith("Chrome requiere iniciar sesión.")
    assert tools.calls == ["open_application", "screenshot"]


def test_empty_initial_plan_uses_safe_open_application_fallback(tmp_path: Path):
    class EmptyProvider:
        def plan(self, instruction, context):
            return {"plan": [], "message": "", "final": False}

        def verify_step(self, instruction, step, result, previous_actions, screenshot_path):
            return {
                "step_succeeded": True,
                "goal_complete": True,
                "blocked": False,
                "user_message": "Listo.",
                "next_action": None,
            }

    executor = TaskExecutor(
        EmptyProvider(),
        screen_permissions(tmp_path),
        FakeMemory(),
    )
    tools = FakeTools(tmp_path)
    executor.tools = tools

    result = executor.run("Abre Firefox")

    assert result["status"] == "completed"
    assert tools.calls == ["open_application", "screenshot"]
