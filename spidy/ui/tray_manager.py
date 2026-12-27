"""Windows system tray icon and context menu."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from spidy.ui import theme
from spidy.utils import paths


class TrayManager(QObject):
    """Owns the tray icon, its menu and user-triggered actions."""

    openRequested = Signal()
    pauseRequested = Signal()
    resumeRequested = Signal()
    testRequested = Signal()
    exitRequested = Signal()

    def __init__(self, *, icon: Optional[QIcon] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.available = QSystemTrayIcon.isSystemTrayAvailable()
        self._tray = QSystemTrayIcon(icon or theme.load_icon("app_icon.ico"), self)
        self._tray.setToolTip(f"{paths.APP_NAME} — Running")

        self._menu = QMenu()
        self.open_action = QAction(f"Open {paths.APP_NAME}", self._menu)
        self.pause_action = QAction("Pause notifications", self._menu)
        self.resume_action = QAction("Resume notifications", self._menu)
        self.test_action = QAction("Show test notification", self._menu)
        self.exit_action = QAction("Exit", self._menu)

        open_font = self.open_action.font()
        open_font.setBold(True)
        self.open_action.setFont(open_font)

        self._menu.addAction(self.open_action)
        self._menu.addSeparator()
        self._menu.addAction(self.pause_action)
        self._menu.addAction(self.resume_action)
        self._menu.addSeparator()
        self._menu.addAction(self.test_action)
        self._menu.addSeparator()
        self._menu.addAction(self.exit_action)
        self._tray.setContextMenu(self._menu)

        self.open_action.triggered.connect(self.openRequested.emit)
        self.pause_action.triggered.connect(self.pauseRequested.emit)
        self.resume_action.triggered.connect(self.resumeRequested.emit)
        self.test_action.triggered.connect(self.testRequested.emit)
        self.exit_action.triggered.connect(self.exitRequested.emit)
        self._tray.activated.connect(self._on_activated)

    # ------------------------------------------------------------ accessors
    @property
    def tray_icon(self) -> QSystemTrayIcon:
        return self._tray

    @property
    def menu(self) -> QMenu:
        return self._menu

    @property
    def is_visible(self) -> bool:
        return self._tray.isVisible()

    def show(self) -> None:
        if self.available and not self._tray.isVisible():
            self._tray.show()

    def hide(self) -> None:
        if self._tray.isVisible():
            self._tray.hide()
        self._menu.hide()

    def set_running(self, running: bool) -> None:
        self.pause_action.setEnabled(bool(running))
        self.resume_action.setEnabled(not running)
        self._tray.setToolTip(
            f"{paths.APP_NAME} — Running" if running else f"{paths.APP_NAME} — Paused"
        )

    # -------------------------------------------------------------- events
    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.openRequested.emit()
