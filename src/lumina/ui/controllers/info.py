"""The info panel's part (#78): which photo it tells of (the viewer's, or the grid's
current one), when it shows (I, remembered; beside the grid and the viewer, not the
Develop view, which has a panel of its own), and its pixel size, read from the file."""

from PySide6.QtCore import QObject, QTimer

from lumina.integration import desktop
from lumina.ui import settings
from lumina.ui.window_common import _GRID, _VIEWER

# Pixel sizes kept, by (path, file size, modification time)
_SIZES_KEPT = 500


class InfoPanelPart(QObject):
    def __init__(self, panel, nav, model, service, action, parent=None):
        """`panel` is the InfoPanel, `action` the checkable action that shows it."""
        super().__init__(parent)
        self.panel = panel
        self.nav = nav
        self.model = model
        self.service = service
        self.action = action
        # Whether there is room for it: not while the panels are hidden (Screen)
        self._room = True
        self._sizes = {}
        # The (path, size, mtime) whose pixel size is being read, and the one shown
        self._reading = None
        self._shown = None
        # Many changes come at once (a selection dragged, a scan's rows): one update
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.update)
        action.setChecked(settings.info_panel_shown())
        action.toggled.connect(self._on_toggled)
        panel.show_requested.connect(lambda path: desktop.show_in_file_manager(path, parent=self))
        # Shown or hidden with the page at once, never a moment beside the Develop view
        nav.page_changed.connect(self.update)
        for signal in (
            nav.status_changed,
            nav.chosen_changed,
            model.modelReset,
            model.refreshed,
            service.keywords_changed,
            service.collections_changed,
        ):
            signal.connect(self.schedule)
        self.update()

    def photo_id(self):
        """The photo the panel tells of: the one viewed, or the grid's current one."""
        page = self.nav.page()
        if page == _VIEWER:
            return self.nav.viewed_id
        if page == _GRID:
            row = self.nav.current_row()
            return self.model.photo_id(row) if row is not None else None
        return None

    def schedule(self, *_args):
        self._timer.start()

    def _wanted(self):
        return self._room and self.action.isChecked() and self.nav.page() in (_GRID, _VIEWER)

    def set_room(self, room):
        if room != self._room:
            self._room = room
            self.update()

    def _on_toggled(self, on):
        settings.set_info_panel_shown(on)
        self.update()

    def update(self):
        shown = self._wanted()
        self.panel.setVisible(shown)
        self._shown = None
        if not shown:
            return
        photo_id = self.photo_id()
        info = self.service.photo_info(photo_id) if photo_id is not None else None
        self.panel.set_info(info)
        if info is None or info.location is None or not info.photo.available:
            return
        key = self._shown = (info.location, info.photo.size, info.photo.mtime_ns)
        if key in self._sizes:
            self.panel.set_pixel_size(self._sizes[key])
        elif self._reading != key:
            self._reading = key
            self.service.read_pixel_size(
                info.location,
                on_done=lambda size: self._on_size(key, tuple(size)),
                on_error=lambda error: self._on_size(key, _why(error)),
            )

    def _on_size(self, key, size):
        """`size` is (width, height), or why it could not be read."""
        if self._reading == key:
            self._reading = None
        if len(self._sizes) >= _SIZES_KEPT:
            self._sizes.clear()
        if isinstance(size, tuple):
            self._sizes[key] = size
        if self._shown == key:
            self.panel.set_pixel_size(size)


def _why(error):
    message = getattr(error, "message", None)
    return f"Could not be read: {message}" if message else "Could not be read"
