"""Handing a file to the desktop: show it in the file manager, chosen.

The file manager is asked over D-Bus (`org.freedesktop.FileManager1.ShowItems`, which
Dolphin, Nautilus, Nemo, Thunar and filehouse serve, starting if need be), so it opens
the folder with the file chosen. Without that service the folder is opened with the
desktop's default for folders. Nothing here waits for an answer.
"""

import logging
import os

from PySide6.QtCore import QObject, QUrl
from PySide6.QtDBus import QDBusConnection, QDBusMessage, QDBusPendingCallWatcher
from PySide6.QtGui import QDesktopServices

log = logging.getLogger(__name__)

BUS_NAME = "org.freedesktop.FileManager1"
OBJECT_PATH = "/org/freedesktop/FileManager1"
INTERFACE = "org.freedesktop.FileManager1"


def show_in_file_manager(path, connection=None, open_url=None, parent=None):
    """Show the file at `path` in the file manager, chosen there; its folder opened when
    no file manager answers. `connection` (the session bus) and `open_url` (how a folder
    is opened) are for tests; `parent` keeps the call's watcher alive."""
    open_url = open_url or QDesktopServices.openUrl
    folder = QUrl.fromLocalFile(os.path.dirname(path))
    bus = connection if connection is not None else QDBusConnection.sessionBus()
    if not bus.isConnected():
        open_url(folder)
        return
    message = QDBusMessage.createMethodCall(BUS_NAME, OBJECT_PATH, INTERFACE, "ShowItems")
    message.setArguments([[QUrl.fromLocalFile(path).toString()], ""])
    watcher = QDBusPendingCallWatcher(bus.asyncCall(message), parent or _keeper())

    def answered(call):
        if call.isError():
            log.info("No file manager to show %s in: %s", path, call.error().message())
            open_url(folder)
        call.deleteLater()

    watcher.finished.connect(answered)


_KEEPER = None


def _keeper():
    # A parent for the watchers when the caller gives none: kept for the app's life
    global _KEEPER
    if _KEEPER is None:
        _KEEPER = QObject()
    return _KEEPER
