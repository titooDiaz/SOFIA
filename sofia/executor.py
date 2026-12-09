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
        self._objective = ""
        self._plan: list[Any] = []
        self._pending: list[Any] = []
        self._completed_steps: list[dict[str, Any]] = []
        self._failures: list[dict[str, Any]] = []
        self._alternatives: list[dict[str, Any]] = []
        self._last_action: dict[str, Any] | None = None

    def stop(self) -> None:
        self._stop = True

    def run(
        self,
        instruction: str,
        cancel_event: threading.Event | None = None,
    ) -> dict[str, Any]:
        self._stop = False
        self._objective = instruction
        self._completed_steps = []
        self._failures = []
        self._alternatives = []
        self._last_action = None
        started = time.monotonic()
        actions: list[dict[str, Any]] = []
        planning_error = None
        plan: list[Any] = []
        for attempt in range(2):
            try:
                context: dict[str, Any] = {
                    "previous_actions": actions,
                    "planning_attempt": attempt + 1,
                }
                decision = self.provider.plan(instruction, context)
                candidate = decision.get("plan", []) if isinstance(decision, dict) else []
                if isinstance(candidate, dict):
                    candidate = [candidate]
                if isinstance(candidate, list):
                    plan = [step for step in candidate if isinstance(step, dict)]
                if plan:
                    break
            except RuntimeError as exc:
                planning_error = str(exc)

        if not plan:
            target = self._opening_target(instruction)
            if target:
                plan = [{
                    "description": f"Abrir {target}",
                    "tool": "open_application",
                    "arguments": {"application": target.lower()},
                }]
            else:
                result = {
                    "status": "error",
                    "message": "No pude planificar una acción verificable.",
                    "error": planning_error,
                    "plan": [],
                    "actions": actions,
                }
                self._save_task(result)
                return result
        self._plan = plan
        first_step = plan[0]
        if not isinstance(first_step, dict):
            result = {
                "status": "error",
                "message": "No pude planificar una acción verificable.",
                "plan": plan,
                "actions": actions,
            }
            self._save_task(result)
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
            self._save_task(result)
            return result

        pending = [first_step]
        self._pending = pending
        retries = 0
        failures: list[dict[str, Any]] = []
        verified_actions: list[dict[str, Any]] = []
        action_counts: dict[str, int] = {}
        while pending and len(actions) < self.max_steps:
            if self._stop or (cancel_event and cancel_event.is_set()):
                result = {"status": "stopped", "message": "Tarea detenida.", "plan": plan, "actions": actions}
                self._save_task(result)
                return result
            if time.monotonic() - started > self.timeout_seconds:
                result = {"status": "limit_reached", "message": "Se alcanzó el límite de tiempo.", "plan": plan, "actions": actions}
                self._save_task(result)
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
            action_signature = f"{tool}:{repr(sorted(arguments.items()))}"
            action_counts[action_signature] = action_counts.get(action_signature, 0) + 1
            result = self.tools.execute(tool, arguments)
            action_record = {
                "step": len(actions) + 1,
                "description": description,
                "tool": tool,
                "result": result,
            }
            self._last_action = action_record
            actions.append(action_record)
            if self._stop or (cancel_event and cancel_event.is_set()):
                stopped = {"status": "stopped", "message": "Tarea detenida.", "plan": plan, "actions": actions}
                self._save_task(stopped)
                return stopped
            if result.get("authorization_required"):
                output = {
                    "status": "waiting_authorization",
                    "message": "Necesito tu permiso para continuar.",
                    "plan": plan,
                    "actions": actions,
                }
                self._save_task(output)
                return output
            if not result.get("ok") and str(result.get("output", "")).startswith("Denied by policy:"):
                denied = {
                    "status": "error",
                    "message": "No tengo permiso para realizar esa acción.",
                    "plan": plan,
                    "actions": actions,
                }
                self._save_task(denied)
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
                self._save_task(result)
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
                self._save_task(result)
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
                self._save_task(failed)
                return failed
            if verification_error or review is None:
                failed = {
                    "status": "error",
                    "message": "No pude verificar visualmente el paso; no lo marcaré como completado.",
                    "verification_error": verification_error or "No hubo resultado de verificación.",
                    "plan": plan,
                    "actions": actions,
                }
                self._save_task(failed)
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
            if review["step_succeeded"]:
                self._completed_steps.append(action_record)
            self._pending = pending

            if self._stop or (cancel_event and cancel_event.is_set()):
                stopped = {"status": "stopped", "message": "Tarea detenida.", "plan": plan, "actions": actions}
                self._save_task(stopped)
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
                self._save_task(completed)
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
                self._save_task(blocked)
                return blocked

            if action_counts[action_signature] >= 3 and not review["step_succeeded"]:
                failures.append({"step": step, "error": "Acción repetida sin progreso."})
                self._failures = failures
                failed = {
                    "status": "error",
                    "message": "Detecté una acción repetida sin progreso; no continuaré en el mismo ciclo.",
                    "failures": failures,
                    "plan": plan,
                    "actions": actions,
                }
                self._save_task(failed)
                return failed

            if not review["step_succeeded"]:
                failures.append({"step": step, "error": result.get("output")})
                self._failures = failures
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
                    self._save_task(failed)
                    return failed
                retries += 1
            else:
                retries = 0

            next_action = review.get("next_action")
            if not isinstance(next_action, dict):
                if retries < self.retry_limit:
                    try:
                        replanned = self.provider.plan(
                            instruction,
                            {
                                "previous_actions": verified_actions,
                                "failed_step": step,
                                "verification": review,
                                "planning_attempt": 2,
                            },
                        )
                        replacement = replanned.get("plan", []) if isinstance(replanned, dict) else []
                        if isinstance(replacement, dict):
                            replacement = [replacement]
                        if isinstance(replacement, list):
                            replacement = [item for item in replacement if isinstance(item, dict)]
                        if replacement:
                            retries += 1
                            self._alternatives.append({
                                "failed_step": step,
                                "replacement": replacement,
                            })
                            pending = replacement
                            self._pending = pending
                            continue
                    except RuntimeError:
                        pass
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
                self._save_task(failed)
                return failed
            pending = [next_action]
            self._pending = pending

        if pending and len(actions) >= self.max_steps:
            self._report("Se alcanzó el límite de pasos antes de completar la tarea.")
            failed = {
                "status": "error",
                "message": "La tarea requiere más pasos; no pude confirmar el resultado.",
                "failures": failures,
                "plan": plan,
                "actions": actions,
            }
            self._save_task(failed)
            return failed
        if pending and time.monotonic() - started > self.timeout_seconds:
            failed = {
                "status": "error",
                "message": "La tarea tardó demasiado; no pude confirmar el resultado.",
                "failures": failures,
                "plan": plan,
                "actions": actions,
            }
            self._save_task(failed)
            return failed
        failed = {
            "status": "error",
            "message": "No pude confirmar visualmente el resultado.",
            "failures": failures,
            "plan": plan,
            "actions": actions,
        }
        self._save_task(failed)
        return failed

    def _save_task(self, result: dict[str, Any]) -> None:
        result.setdefault("objective", self._objective)
        result.setdefault("plan", self._plan)
        result.setdefault("pending", list(self._pending))
        result.setdefault("completed", list(self._completed_steps))
        result.setdefault("last_action", self._last_action)
        result.setdefault("errors", list(self._failures))
        result.setdefault("alternatives", list(self._alternatives))
        self.memory.save_task(result)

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
