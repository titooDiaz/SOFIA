from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Literal


Mode = Literal["always", "never", "ask"]

CATEGORIES = (
    "file_read", "file_write", "file_delete", "command_execution",
    "install_packages", "uninstall_packages", "internet_access",
    "download_files", "upload_files", "send_messages", "send_email",
    "microphone", "screen_capture", "document_access",
    "modify_settings", "system_administration", "external_accounts",
    "financial_operations", "github_operations",
)


class PermissionManager:
    """Persistent, category-granular authorization policy."""

    DEFAULTS: dict[str, Mode] = {
        "file_read": "ask",
        "file_write": "ask",
        "file_delete": "never",
        "command_execution": "ask",
        "install_packages": "ask",
        "uninstall_packages": "never",
        "internet_access": "ask",
        "download_files": "ask",
        "upload_files": "never",
        "send_messages": "ask",
        "send_email": "never",
        "microphone": "always",
        "screen_capture": "ask",
        "document_access": "ask",
        "modify_settings": "never",
        "system_administration": "never",
        "external_accounts": "ask",
        "financial_operations": "never",
        "github_operations": "never",
    }

    def __init__(self, state_dir: Path):
        self.path = state_dir / "permissions.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._modes = self._load()
        self.pending: list[dict] = []
        self._approved_once: set[str] = set()

    def _load(self) -> dict[str, Mode]:
        modes = dict(self.DEFAULTS)
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(stored, dict):
                    for category in CATEGORIES:
                        value = stored.get(category)
                        if value in {"always", "never", "ask"}:
                            modes[category] = value
            except (json.JSONDecodeError, OSError):
                pass
        return modes

    def save(self) -> None:
        with self._lock:
            self.path.write_text(json.dumps(self._modes, indent=2), encoding="utf-8")
            self.path.chmod(0o600)

    def set_mode(self, category: str, mode: Mode) -> None:
        if category not in CATEGORIES:
            raise ValueError("Unknown permission category")
        if mode not in {"always", "never", "ask"}:
            raise ValueError("Unknown permission mode")
        with self._lock:
            self._modes[category] = mode
        self.save()

    def modes(self) -> dict[str, Mode]:
        return dict(self._modes)

    def check(self, category: str, action: str, explanation: str = "") -> tuple[bool, str]:
        mode = self._modes.get(category, "ask")
        if mode == "always":
            return True, "allowed"
        if mode == "never":
            return False, f"Denied by policy: {category}"
        if category in self._approved_once:
            return True, "allowed"

        request_id = f"{category}:{len(self.pending) + 1}"
        request = {
            "id": request_id,
            "category": category,
            "action": action,
            "explanation": explanation,
        }
        self.pending.append(request)
        return False, "authorization_required"

    def respond(self, request_id: str, approved: bool) -> dict | None:
        for request in list(self.pending):
            if request["id"] == request_id:
                self.pending.remove(request)
                request["approved"] = approved
                if approved:
                    self._approved_once.add(request["category"])
                return request
        return None
