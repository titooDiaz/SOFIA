from __future__ import annotations

import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .permissions import PermissionManager


BLOCKED_TOKENS = {
    "rm", "rmdir", "mkfs", "dd", "shutdown", "reboot", "poweroff",
    "halt", "sudo", "su", "passwd", "chown", "chmod",
}


class ToolRegistry:
    def __init__(self, permissions: PermissionManager):
        self.permissions = permissions

    def execute(self, tool: str, arguments: dict) -> dict:
        if tool == "terminal":
            return self._terminal(str(arguments.get("command", "")))
        if tool == "open_application":
            application = arguments.get("application") or arguments.get("app_name", "")
            return self._open_application(str(application))
        if tool == "mouse_move":
            return self._pyautogui_action("moveTo", arguments)
        if tool == "mouse_click":
            return self._pyautogui_action("click", arguments)
        if tool == "keyboard_type":
            return self._pyautogui_action("write", arguments)
        if tool == "keyboard_hotkey":
            return self._pyautogui_action("hotkey", arguments)
        if tool == "wait":
            try:
                seconds = min(max(float(arguments.get("seconds", 1)), 0), 10)
            except (TypeError, ValueError) as exc:
                return {"ok": False, "output": f"Duración de espera inválida: {exc}"}
            time.sleep(seconds)
            return {"ok": True, "output": f"Esperado {seconds:g}s"}
        if tool == "screenshot":
            return self._screenshot()
        if tool == "inspect_environment":
            return self._inspect_environment(arguments)
        if tool == "none":
            return {"ok": True, "output": "No requiere herramienta."}
        return {"ok": False, "output": f"Herramienta desconocida: {tool}"}

    def _terminal(self, command: str) -> dict:
        allowed, reason = self.permissions.check(
            "command_execution", f"Ejecutar comando: {command}",
            "SOFIA necesita ejecutar una acción en la terminal.",
        )
        if not allowed:
            return {"ok": False, "output": reason, "authorization_required": reason == "authorization_required"}

        try:
            argv = shlex.split(command)
        except ValueError as exc:
            return {"ok": False, "output": str(exc)}
        if not argv:
            return {"ok": False, "output": "Comando vacío"}
        background = argv[-1] == "&"
        if background:
            argv = argv[:-1]
            if not argv:
                return {"ok": False, "output": "Comando vacío"}
        if any(token in BLOCKED_TOKENS for token in (part.lower().rstrip(";") for part in argv)):
            return {"ok": False, "output": "Comando bloqueado por seguridad"}

        try:
            if background:
                subprocess.Popen(
                    argv,
                    cwd=Path.home(),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return {"ok": True, "output": f"Comando iniciado en segundo plano: {argv[0]}"}
            completed = subprocess.run(
                argv,
                cwd=Path.home(),
                capture_output=True,
                text=True,
                timeout=30,
                shell=False,
            )
            return {
                "ok": completed.returncode == 0,
                "output": completed.stdout.strip() or completed.stderr.strip(),
                "exit_code": completed.returncode,
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "output": "El comando excedió 30 segundos"}
        except OSError as exc:
            return {"ok": False, "output": str(exc)}

    def _open_application(self, application: str) -> dict:
        if not application or any(char in application for char in ";&|`$<>"):
            return {"ok": False, "output": "Nombre de aplicación inválido"}
        allowed, reason = self.permissions.check(
            "command_execution", f"Abrir aplicación: {application}",
            "SOFIA necesita abrir una aplicación.",
        )
        if not allowed:
            return {"ok": False, "output": reason, "authorization_required": reason == "authorization_required"}
        try:
            for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
                try:
                    command = cmdline.read_bytes().replace(b"\x00", b" ").lower()
                    if application.lower().encode() in command:
                        return {"ok": True, "output": f"La aplicación ya está abierta: {application}"}
                except (OSError, PermissionError):
                    continue
        except OSError:
            pass
        try:
            subprocess.Popen([application], cwd=str(Path.home()), start_new_session=True)
            return {"ok": True, "output": f"Aplicación iniciada: {application}"}
        except (FileNotFoundError, OSError) as exc:
            return {"ok": False, "output": str(exc)}

    def _pyautogui_action(self, action: str, arguments: dict) -> dict:
        allowed, reason = self.permissions.check(
            "screen_capture",
            f"Controlar escritorio con: {action}",
            "SOFIA necesita controlar el escritorio.",
        )
        if not allowed:
            return {"ok": False, "output": reason, "authorization_required": reason == "authorization_required"}
        try:
            import pyautogui
        except ImportError:
            return {"ok": False, "output": "pyautogui no está instalado"}

        try:
            if action == "moveTo":
                pyautogui.moveTo(int(arguments["x"]), int(arguments["y"]), duration=0.15)
            elif action == "click":
                pyautogui.click(int(arguments["x"]), int(arguments["y"]), button=str(arguments.get("button", "left")))
            elif action == "write":
                text = str(arguments.get("text", ""))[:500]
                pyautogui.write(text, interval=0.02)
            elif action == "hotkey":
                keys = str(arguments.get("keys", "")).split("+")
                if any(key.lower().strip() in {"delete", "poweroff", "reboot"} for key in keys):
                    return {"ok": False, "output": "Combinación bloqueada"}
                pyautogui.hotkey(*[key.strip() for key in keys])
            return {"ok": True, "output": f"Acción ejecutada: {action}"}
        except (KeyError, TypeError, ValueError) as exc:
            return {"ok": False, "output": str(exc)}

    def _inspect_environment(self, arguments: dict) -> dict:
        allowed, reason = self.permissions.check(
            "screen_capture",
            "Inspeccionar el estado visible y local del computador",
            "SOFIA necesita observar ventanas y archivos antes de actuar.",
        )
        if not allowed:
            return {"ok": False, "output": reason, "authorization_required": reason == "authorization_required"}
        path_value = str(arguments.get("path", Path.home()))
        path = Path(path_value).expanduser()
        try:
            entries = sorted(
                entry.name for entry in path.iterdir()
            ) if path.is_dir() else []
        except OSError as exc:
            entries = []
            path_error = str(exc)
        else:
            path_error = ""
        executables = {}
        for name in arguments.get("applications", []) if isinstance(arguments.get("applications"), list) else []:
            if isinstance(name, str):
                executables[name] = shutil.which(name)
        return {
            "ok": True,
            "output": {
                "home": str(Path.home()),
                "cwd": str(Path.cwd()),
                "path": str(path),
                "path_exists": path.exists(),
                "path_is_dir": path.is_dir(),
                "entries": entries[:200],
                "executables": executables,
                "error": path_error,
            },
        }

    def _screenshot(self) -> dict:
        allowed, reason = self.permissions.check(
            "screen_capture", "Capturar la pantalla",
            "SOFIA necesita verificar visualmente el resultado.",
        )
        if not allowed:
            return {"ok": False, "output": reason, "authorization_required": reason == "authorization_required"}
        path: Path | None = None
        try:
            from PIL import ImageGrab

            image = ImageGrab.grab(all_screens=True)
            with tempfile.NamedTemporaryFile(
                prefix="sofia-screen-",
                suffix=".png",
                dir="/tmp",
                delete=False,
            ) as capture:
                path = Path(capture.name)
            image.save(path)
            return {"ok": True, "output": str(path)}
        except Exception as exc:
            if path:
                try:
                    path.unlink(missing_ok=True)
                except OSError as cleanup_error:
                    return {"ok": False, "output": f"{exc}; no se pudo borrar la captura: {cleanup_error}"}
            return {"ok": False, "output": str(exc)}
