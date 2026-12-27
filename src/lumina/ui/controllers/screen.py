"""Room for the photo (#85): the window fullscreen (F), and its toolbar and side panels
hidden (Tab), in the viewer and the Develop view. The grid always has its panels, and a
fullscreen F asked for ends there."""

from PySide6.QtCore import QObject, Qt, QTimer

from lumina.ui import shortcuts
from lumina.ui.window_common import _DEVELOP, _GRID, _VIEWER

# Milliseconds until the grid has its place again after the window changed size
_SETTLED_MS = 200


class Screen(QObject):
    def __init__(self, window, nav, develop, info, parts, status_bar, actions, parent=None):
        """`develop` is the DevelopView and `info` the InfoPanelPart; `parts` are the
        widgets to hide with the panels, `status_bar` is hidden in a slideshow only.
        `actions` has the window's fullscreen, panels and info actions."""
        super().__init__(parent)
        self.window = window
        self.nav = nav
        self.develop = develop
        self.info = info
        self.parts = parts
        self.status_bar = status_bar
        self.actions = actions
        self._hidden = False
        self._showing = False
        # Whether the window is fullscreen because F asked, not the desktop
        self._asked = False
        # Whether it was fullscreen before the slideshow
        self._was_full = False
        nav.page_changed.connect(self.update)

    def _viewing(self):
        return self.nav.page() in (_VIEWER, _DEVELOP)

    def is_bare(self):
        """Whether the photo is without the toolbar and the panels."""
        return self._viewing() and (self._hidden or self._showing)

    def _set_full(self, on):
        # Only this bit: a maximized window is maximized again afterwards
        state = self.window.windowState()
        full = Qt.WindowState.WindowFullScreen
        self.window.setWindowState(state | full if on else state & ~full)

    def toggle_fullscreen(self):
        if self._viewing():
            self._asked = not self.window.isFullScreen()
            self._set_full(self._asked)

    def toggle_panels(self):
        if self._viewing() and not self._showing:
            self._hidden = not self._hidden
            self.update()

    def set_slideshow(self, on):
        """Only the photo, fullscreen, while a slideshow runs; then as it was."""
        if on == self._showing:
            return
        self._showing = on
        if on:
            self._was_full = self.window.isFullScreen()
            self._set_full(True)
        else:
            self._set_full(self._was_full)
        self.update()

    def update(self, *_args):
        viewing, bare = self._viewing(), self.is_bare()
        if not viewing and self._asked:
            self._asked = False
            self._set_full(False)
        if bare and not self.develop.panel_scroll.isHidden():
            # The focus would go to whatever is next, not to the photo
            focus = self.window.focusWidget()
            if focus is not None and self.develop.panel_scroll.isAncestorOf(focus):
                self.develop.setFocus()
        for part in (*self.parts, self.develop.panel_scroll):
            part.setVisible(not bare)
        self.status_bar.setVisible(not self._showing)
        self.info.set_room(not bare)
        actions = self.actions
        where = "In the viewer and the Develop view"
        shortcuts.enable(actions.fullscreen, viewing, where)
        shortcuts.enable(
            actions.panels,
            viewing and not self._showing,
            "In a slideshow" if self._showing else where,
        )
        shortcuts.enable(
            actions.info,
            self.nav.page() in (_GRID, _VIEWER) and not bare,
            "The panels are hidden (Tab)" if bare else "In the grid and the viewer",
        )
        if self.nav.page() == _GRID:
            QTimer.singleShot(_SETTLED_MS, self, self._keep_place)

    def _keep_place(self):
        """The grid's current photo in view, after panels or the window changed size."""
        grid = self.nav.grid
        if self.nav.page() == _GRID and grid.currentIndex().isValid():
            grid.scrollTo(grid.currentIndex())
