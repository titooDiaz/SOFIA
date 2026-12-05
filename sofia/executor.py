from __future__ import annotations

import time
from typing import Any

from .gemini import GeminiProvider
from .memory import TaskMemory
from .permissions import PermissionManager
from .tools import ToolRegistry


class TaskExecutor:
    def __init__(
        self,
        provider: GeminiProvider,
        permissions: PermissionManager,
        memory: TaskMemory,
        max_steps: int = 60,
        timeout_seconds: int = 900,
    ):
        self.provider = provider
        self.permissions = permissions
        self.memory = memory
        self.tools = ToolRegistry(permissions)
        self.max_steps = max_steps
        self.timeout_seconds = timeout_seconds
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self, instruction: str) -> dict[str, Any]:
        self._stop = False
        started = time.monotonic()
        actions: list[dict[str, Any]] = []
        failures: list[dict[str, Any]] = []
        try:
            decision = self.provider.plan(instruction, {"previous_actions": actions})
        except RuntimeError as exc:
            return {"status": "error", "message": str(exc), "actions": actions}

        plan = decision.get("plan", []) if isinstance(decision, dict) else []
        if not isinstance(plan, list) or not plan:
            plan = [{"id": "reply", "description": "Responder al usuario", "tool": "none", "arguments": {}}]

        for index, step in enumerate(plan[: self.max_steps], start=1):
            if self._stop:
                result = {"status": "stopped", "message": "Tarea detenida.", "plan": plan, "actions": actions}
                self.memory.save_task(result)
                return result
            if time.monotonic() - started > self.timeout_seconds:
                result = {"status": "limit_reached", "message": "Se alcanzó el límite de tiempo.", "plan": plan, "actions": actions}
                self.memory.save_task(result)
                return result

            if not isinstance(step, dict):
                continue
            tool = str(step.get("tool", "none"))
            arguments = step.get("arguments", {})
            if not isinstance(arguments, dict):
                arguments = {}
            result = self.tools.execute(tool, arguments)
            actions.append({
                "step": index,
                "description": str(step.get("description", "")),
                "tool": tool,
                "result": result,
            })
            if result.get("authorization_required"):
                output = {"status": "waiting_authorization", "message": "Se requiere autorización.", "plan": plan, "actions": actions}
                self.memory.save_task(output)
                return output
            if not result.get("ok"):
                failures.append({
                    "step": step,
                    "error": result.get("output"),
                    "authorization_required": result.get("authorization_required", False),
                })
                retry = self.provider.plan(
                    instruction,
                    {"failed_step": step, "error": result.get("output"), "previous_actions": actions},
                )
                retry_plan = retry.get("plan", []) if isinstance(retry, dict) else []
                if isinstance(retry_plan, list) and retry_plan:
                    plan = plan[index:] + retry_plan
                continue

        if failures:
            failed = {
                "status": "error",
                "message": "La tarea terminó con errores no recuperados.",
                "failures": failures,
                "plan": plan,
                "actions": actions,
            }
            self.memory.save_task(failed)
            return failed

        completed = {
            "status": "completed",
            "message": str(decision.get("message", "Listo, ya terminé")),
            "plan": plan,
            "actions": actions,
        }
        self.memory.save_task(completed)
        return completed
