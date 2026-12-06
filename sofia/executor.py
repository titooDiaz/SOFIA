from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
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
        retry_limit: int = 5,
        on_progress: Callable[[str], None] | None = None,
    ):
        self.provider = provider
        self.permissions = permissions
        self.memory = memory
        self.tools = ToolRegistry(permissions)
        self.max_steps = max_steps
        self.timeout_seconds = timeout_seconds
        self.retry_limit = retry_limit
        self.on_progress = on_progress
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(
        self,
        instruction: str,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        self._stop = False
        started = time.monotonic()
        actions: list[dict[str, Any]] = []
        try:
            decision = self.provider.plan(instruction, {"previous_actions": actions})
        except RuntimeError as exc:
            result = {
                "status": "error",
                "message": self._failure_message(instruction),
                "error": str(exc),
                "actions": actions,
            }
            self.memory.save_task(result)
            return result

        plan = decision.get("plan", []) if isinstance(decision, dict) else []
        if not isinstance(plan, list) or not plan:
            result = {
                "status": "error",
                "message": "No pude planificar una acción verificable.",
                "plan": [],
                "actions": actions,
            }
            self.memory.save_task(result)
            return result
        first_step = plan[0]
        if not isinstance(first_step, dict):
            result = {
                "status": "error",
                "message": "No pude planificar una acción verificable.",
                "plan": plan,
                "actions": actions,
            }
            self.memory.save_task(result)
            return result

        authorized, reason = self.permissions.check(
            "screen_capture",
            "Verificar cada paso con capturas temporales de todos los monitores",
            "SOFIA enviará capturas temporales de ambas pantallas al modelo Gemini configurado "
            "para confirmar el resultado. Las borrará después de analizarlas.",
        )
        if not authorized:
            waiting = reason == "authorization_required"
            result = {
                "status": "waiting_authorization" if waiting else "error",
                "message": (
                    "Autoriza la revisión de ambas pantallas en Permisos y vuelve a iniciar la tarea."
                    if waiting
                    else "No puedo verificar ambas pantallas porque el permiso está denegado."
                ),
                "plan": plan,
                "actions": actions,
            }
            self.memory.save_task(result)
            return result

        pending = [first_step]
        retries = 0
        failures: list[dict[str, Any]] = []
        verified_actions: list[dict[str, Any]] = []
        while pending and len(actions) < self.max_steps:
            if self._stop or (cancel_event and cancel_event.is_set()):
                result = {"status": "stopped", "message": "Tarea detenida.", "plan": plan, "actions": actions}
                self.memory.save_task(result)
                return result
            if time.monotonic() - started > self.timeout_seconds:
                result = {"status": "limit_reached", "message": "Se alcanzó el límite de tiempo.", "plan": plan, "actions": actions}
                self.memory.save_task(result)
                return result

            step = pending.pop(0)
            if not isinstance(step, dict):
                continue
            tool = str(step.get("tool", "none"))
            arguments = step.get("arguments", {})
            if not isinstance(arguments, dict):
                arguments = {}
            description = str(step.get("description", ""))
            self._report(f"Paso {len(actions) + 1}: {description or tool}.")
            result = self.tools.execute(tool, arguments)
            action_record = {
                "step": len(actions) + 1,
                "description": description,
                "tool": tool,
                "result": result,
            }
            actions.append(action_record)
            if self._stop or (cancel_event and cancel_event.is_set()):
                stopped = {"status": "stopped", "message": "Tarea detenida.", "plan": plan, "actions": actions}
                self.memory.save_task(stopped)
                return stopped
            if result.get("authorization_required"):
                output = {
                    "status": "waiting_authorization",
                    "message": "Necesito tu permiso para continuar.",
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(output)
                return output
            if not result.get("ok") and str(result.get("output", "")).startswith("Denied by policy:"):
                denied = {
                    "status": "error",
                    "message": "No tengo permiso para realizar esa acción.",
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(denied)
                return denied

            if tool == "screenshot":
                capture = result
            else:
                capture = self.tools.execute("screenshot", {})
            if capture.get("authorization_required"):
                result = {
                    "status": "waiting_authorization",
                    "message": "Necesito permiso para verificar ambas pantallas.",
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(result)
                return result
            screenshot_path = Path(str(capture.get("output", "")))
            if not capture.get("ok") or not screenshot_path.is_file():
                result = {
                    "status": "error",
                    "message": "No pude revisar ambas pantallas; no puedo confirmar el resultado.",
                    "verification_error": capture.get("output", "No se creó la captura."),
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(result)
                return result

            review = None
            verification_error = None
            cleanup_error = None
            try:
                review = self.provider.verify_step(
                    instruction,
                    step,
                    {"ok": result.get("ok"), "error": result.get("output") if not result.get("ok") else ""},
                    verified_actions,
                    str(screenshot_path),
                )
            except Exception as exc:
                verification_error = str(exc)
            finally:
                try:
                    screenshot_path.unlink(missing_ok=True)
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    cleanup_error = str(exc)

            if cleanup_error:
                failed = {
                    "status": "error",
                    "message": "No pude borrar la captura temporal; la tarea se detuvo.",
                    "verification_error": cleanup_error,
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(failed)
                return failed
            if verification_error or review is None:
                failed = {
                    "status": "error",
                    "message": "No pude verificar visualmente el paso; no lo marcaré como completado.",
                    "verification_error": verification_error or "No hubo resultado de verificación.",
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(failed)
                return failed

            if tool == "screenshot":
                action_record["result"] = {"ok": True, "output": "Captura temporal analizada"}
            action_record["verification"] = {
                "step_succeeded": review["step_succeeded"],
                "goal_complete": review["goal_complete"],
                "blocked": review["blocked"],
                "message": review["user_message"],
            }
            verified_actions.append({
                "step": action_record["step"],
                "description": description,
                "tool": tool,
                "step_succeeded": review["step_succeeded"],
                "goal_complete": review["goal_complete"],
            })

            if self._stop or (cancel_event and cancel_event.is_set()):
                stopped = {"status": "stopped", "message": "Tarea detenida.", "plan": plan, "actions": actions}
                self.memory.save_task(stopped)
                return stopped

            if review["goal_complete"]:
                completed = {
                    "status": "completed",
                    "message": self._short_message(
                        review["user_message"],
                        self._success_message(instruction),
                    ),
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(completed)
                return completed

            if review["blocked"]:
                blocked = {
                    "status": "waiting_user",
                    "message": self._short_message(
                        review["user_message"],
                        "La pantalla requiere que intervengas antes de continuar.",
                    ),
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(blocked)
                return blocked

            if not review["step_succeeded"]:
                failures.append({"step": step, "error": result.get("output")})
                if retries >= self.retry_limit:
                    failed = {
                        "status": "error",
                        "message": self._short_message(
                            review["user_message"],
                            self._failure_message(instruction),
                        ),
                        "failures": failures,
                        "plan": plan,
                        "actions": actions,
                    }
                    self.memory.save_task(failed)
                    return failed
                retries += 1
            else:
                retries = 0

            next_action = review.get("next_action")
            if not isinstance(next_action, dict):
                failed = {
                    "status": "error",
                    "message": self._short_message(
                        review["user_message"],
                        "No pude confirmar que la tarea terminó.",
                    ),
                    "failures": failures,
                    "plan": plan,
                    "actions": actions,
                }
                self.memory.save_task(failed)
                return failed
            pending = [next_action]

        if pending and len(actions) >= self.max_steps:
            self._report("Se alcanzó el límite de pasos antes de completar la tarea.")
            failed = {
                "status": "error",
                "message": "La tarea requiere más pasos; no pude confirmar el resultado.",
                "failures": failures,
                "plan": plan,
                "actions": actions,
            }
            self.memory.save_task(failed)
            return failed
        if pending and time.monotonic() - started > self.timeout_seconds:
            failed = {
                "status": "error",
                "message": "La tarea tardó demasiado; no pude confirmar el resultado.",
                "failures": failures,
                "plan": plan,
                "actions": actions,
            }
            self.memory.save_task(failed)
            return failed
        failed = {
            "status": "error",
            "message": "No pude confirmar visualmente el resultado.",
            "failures": failures,
            "plan": plan,
            "actions": actions,
        }
        self.memory.save_task(failed)
        return failed

    def _report(self, message: str) -> None:
        if self.on_progress:
            self.on_progress(message)

    @staticmethod
    def _opening_target(instruction: str) -> str | None:
        match = re.search(
            r"\b(?:abre|abrir|inicia|iniciar|lanza|lanzar|open|start|launch)\s+"
            r"(?:(?:el|la|un|una|the|a)\s+)?"
            r"(?:(?:navegador|browser|programa|app|aplicaci[oó]n)\s+)?"
            r"([a-z0-9][a-z0-9._+-]*)",
            instruction,
            re.IGNORECASE,
        )
        if not match:
            return None
        target = match.group(1)
        return target[:1].upper() + target[1:]

    @classmethod
    def _success_message(cls, instruction: str) -> str:
        target = cls._opening_target(instruction)
        return f"Listo, pude abrir {target}." if target else "Listo, terminé."

    @staticmethod
    def _short_message(message: str, fallback: str) -> str:
        words = message.split()
        return " ".join(words[:14]) if words else fallback

    @classmethod
    def _failure_message(cls, instruction: str) -> str:
        target = cls._opening_target(instruction)
        return (
            f"No pude abrir {target}; ocurrió un error."
            if target
            else "No pude completar la tarea; ocurrió un error."
        )
