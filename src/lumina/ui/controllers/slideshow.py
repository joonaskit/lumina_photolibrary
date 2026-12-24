"""A slideshow of the photos the grid shows (#85): the viewer, with only the photo on the
screen and a timer that steps. The viewer's keys work as ever: the arrows step, and flags
and ratings are the shown photo's."""

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

from lumina.ui import settings, shortcuts
from lumina.ui.window_common import _GRID, _VIEWER


class Slideshow(QObject):
    def __init__(self, nav, model, screen, culling, note, actions, parent=None):
        """`screen` is the Screen, `note` the ViewNote on the viewer; `actions` has the
        window's slideshow, pause and capture actions. The parent is the window."""
        super().__init__(parent)
        self.nav = nav
        self.model = model
        self.screen = screen
        self.note = note
        self.actions = actions
        self._running = False
        self._paused = False
        self._from = _GRID
        # The row of the photo shown, for when the grid no longer has the photo
        self._row = 0
        self._capture_keys = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.advance)
        nav.page_changed.connect(self._on_page_changed)
        nav.viewed_changed.connect(self._on_viewed_changed)
        nav.viewer.settled.connect(self._wait)
        culling.marked.connect(self._on_marked)
        self._show_actions()

    def delay(self):
        """Milliseconds a photo is shown, from when its image is there."""
        return settings.slideshow_delay() * 1000

    def is_running(self):
        return self._running

    def is_paused(self):
        return self._paused

    def is_waiting(self):
        """Whether the next photo comes by itself."""
        return self._timer.isActive()

    def toggle(self):
        if self._running:
            self.stop()
        else:
            self.start()

    def start(self):
        """From the photo in the viewer, or the grid's current one, else its first."""
        page = self.nav.page()
        if page == _VIEWER:
            row, copy = self.nav.viewed_row(), self.nav.viewed_copy
        elif page == _GRID and self.model.rowCount():
            row = self.nav.current_row() or 0
            copy = self.model.copy(row)
        else:
            return
        if row is None:
            return
        self._running, self._paused, self._from = True, False, page
        # Space is the camera's too, on the whole window: of two only neither would run
        self._capture_keys = self.actions.capture.shortcuts()
        self.actions.capture.setShortcuts(
            [key for key in self._capture_keys if key != QKeySequence("Space")]
        )
        self.nav.set_back(_VIEWER, self.stop)
        self.nav.viewer.view.reset_zoom()
        self.nav.show_photo(row, copy)
        self.screen.set_slideshow(True)
        self._show_actions()

    def stop(self):
        """End it, back where it was started from, at the photo shown."""
        if not self._running:
            return
        self._end()
        if self._from == _GRID and self.nav.page() == _VIEWER:
            self.nav.show_grid()

    def _end(self):
        self._running = self._paused = False
        self._timer.stop()
        self.note.hide()
        self.nav.set_back(_VIEWER, None)
        self.actions.capture.setShortcuts(self._capture_keys)
        self.screen.set_slideshow(False)
        self._show_actions()

    def cancel(self):
        """The window closes: no more photos."""
        self._timer.stop()
        self._running = False

    def toggle_pause(self):
        if not self._running:
            return
        self._paused = not self._paused
        self.note.tell("Paused" if self._paused else "Playing")
        if self._paused:
            self._timer.stop()
        else:
            self._wait()
        self._show_actions()

    def advance(self):
        """On to the next photo, after the last to the first."""
        if not self._running:
            return
        if self._is_covered() or self.model.is_loading():
            self._wait()
            return
        count = self.model.rowCount()
        if not count:
            self.stop()
            return
        if self.nav.viewed_row() is None:
            # Gone from the grid: what is in its place now is the next
            target = self._row % count
        else:
            row = self.model.row_of(self.nav.viewed_id, self.nav.viewed_copy)
            target = (row + 1) % count
        self.nav.show_photo(target, self.model.copy(target))

    def _is_covered(self):
        """Whether a dialog, a menu, the shortcuts or the palette is over the photo."""
        return (
            QApplication.activeModalWidget() is not None
            or QApplication.activePopupWidget() is not None
            or shortcuts.layer_open(self.parent())
        )

    def _wait(self):
        if self._running and not self._paused:
            self._timer.start(self.delay())

    def _on_viewed_changed(self):
        # The delay starts once the photo's image is there (the viewer's `settled`)
        self._timer.stop()
        row = self.nav.viewed_row()
        if row is not None:
            self._row = row

    def _on_page_changed(self, page):
        if self._running and page != _VIEWER:
            self._end()
        self._show_actions()

    def _on_marked(self, text):
        # The toolbar and the status bar, which tell of it otherwise, are hidden
        if self._running:
            self.note.tell(text)

    def _show_actions(self):
        actions = self.actions
        shortcuts.enable(
            actions.slideshow, self.nav.page() in (_GRID, _VIEWER), "In the grid and the viewer"
        )
        actions.slideshow.setText("End Slideshow" if self._running else "Slideshow")
        shortcuts.enable(actions.pause, self._running, "In a slideshow")
        actions.pause.setText("Resume Slideshow" if self._paused else "Pause Slideshow")
