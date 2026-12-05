from __future__ import annotations

import os
import sys
import threading


class OverlayController:
    """Transparent, click-through desktop indicator running on the GUI thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self._progress = 0.0
        self._active = False
        self._message = ""
        self._app = None
        self._window = None

    def start(self) -> None:
        if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
            os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
        try:
            from PyQt5.QtCore import QRectF, Qt, QTimer
            from PyQt5.QtGui import QColor, QFont, QPainter
            from PyQt5.QtWidgets import QApplication, QWidget
        except ImportError as exc:
            raise RuntimeError("Instala PyQt5 para mostrar el indicador de activación.") from exc

        self._app = QApplication.instance() or QApplication([])
        controller = self
        app = self._app

        class Overlay(QWidget):
            def __init__(self):
                super().__init__()
                flags = (
                    Qt.FramelessWindowHint
                    | Qt.WindowStaysOnTopHint
                    | Qt.Tool
                    | Qt.WindowTransparentForInput
                )
                if sys.platform.startswith("linux"):
                    flags |= Qt.X11BypassWindowManagerHint
                self.setWindowFlags(flags)
                self.setAttribute(Qt.WA_TranslucentBackground, True)
                self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
                self.setAttribute(Qt.WA_ShowWithoutActivating, True)
                self.setGeometry(app.primaryScreen().geometry())
                self.timer = QTimer(self)
                self.timer.timeout.connect(self.refresh)
                self.timer.start(16)
                self.hide()

            def refresh(self):
                progress, active, _ = controller._snapshot()
                self.setVisible(active or progress > 0)
                self.update()

            def paintEvent(self, event):
                progress, active, message = controller._snapshot()
                painter = QPainter(self)
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setCompositionMode(QPainter.CompositionMode_Source)
                painter.fillRect(self.rect(), Qt.transparent)
                painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

                if active:
                    for inset, alpha in ((16, 28), (9, 70), (3, 160)):
                        painter.setPen(QColor(103, 126, 255, alpha))
                        painter.setBrush(Qt.NoBrush)
                        painter.drawRoundedRect(
                            QRectF(inset, inset, self.width() - 2 * inset, self.height() - 2 * inset),
                            12,
                            12,
                        )

                if active or progress > 0:
                    size = 44
                    x = self.width() - size - 24
                    y = self.height() - size - 24
                    painter.setPen(QColor(180, 180, 190, 110))
                    painter.setBrush(Qt.NoBrush)
                    painter.drawEllipse(x, y, size, size)
                    painter.setPen(QColor(117, 140, 255, 245))
                    painter.drawArc(x, y, size, size, 90 * 16, int(-360 * progress * 16))
                    if message:
                        painter.setPen(QColor(245, 246, 250, 240))
                        painter.setFont(QFont("Sans Serif", 10))
                        painter.drawText(x - 250, y + 27, message[:45])
                painter.end()

        self._window = Overlay()

    def run(self) -> int:
        if self._app is None:
            raise RuntimeError("OverlayController.start() debe ejecutarse antes de run().")
        return self._app.exec_()

    def show_progress(self, progress: float) -> None:
        with self._lock:
            self._progress = max(0.0, min(progress, 1.0))
            if not self._active:
                self._message = ""

    def show_active(self, message: str = "Escuchando...") -> None:
        with self._lock:
            self._active = True
            self._progress = 1.0
            self._message = message

    def set_message(self, message: str) -> None:
        with self._lock:
            self._message = message

    def hide(self) -> None:
        with self._lock:
            self._active = False
            self._progress = 0.0
            self._message = ""

    def _snapshot(self) -> tuple[float, bool, str]:
        with self._lock:
            return self._progress, self._active, self._message
