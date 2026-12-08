"""Opening from outside: the file manager, or a second `lumina PATH`."""

import os

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QMessageBox

from lumina.ui.quick_view import QuickView


class Opening(QObject):
    def __init__(self, nav, model, service, browser, sidebar, parent=None):
        """`browser` is the Browser. The parent is the window, which comes forward for what
        is opened in it."""
        super().__init__(parent)
        self.nav = nav
        self.model = model
        self.service = service
        self.browser = browser
        self.sidebar = sidebar
        # Windows of photos not in the library
        self.quick_views = []
        # A photo asked for that the library does not have yet (its folder is being
        # scanned), opened as it arrives
        self._opening = None
        # The folder whose scan the photo asked for waits for, or None. Until the scan
        # ends, a grid load without the photo may have been read before the scan wrote it.
        self._scan_of = None
        # Rows a scan wrote arrive as inserted; a load that ends has all there is
        model.rowsInserted.connect(lambda: self._open_arrived())
        model.loading_changed.connect(lambda loading: loading or self._open_arrived(loaded=True))

    def open_paths(self, paths):
        """Show what the command line or the file manager asked for: a folder is added
        to the library and shown, a photo is opened. The window comes forward for what
        is in the library; a photo that is not is shown in a window of its own."""
        for path in paths:
            if os.path.isdir(path):
                self.parent().present()
                self.browser.add_folder(path)
            else:
                self.open_photo(path)

    def open_photo(self, path):
        """Open the photo at `path` in the viewer, if its folder is in the library; else
        in a window of its own that asks whether to add the folder. Anything that is not
        a photo is told so."""
        if not self.service.is_photo_file(path):
            QMessageBox.warning(
                self.parent(), "Cannot Open", f"{path}\n\nThis is not a photo Lumina can open."
            )
            return
        folder, photo = self.service.locate_photo(path)
        if folder is None:
            self.show_quick(path)
            return
        self.parent().present()
        self._opening = os.path.realpath(path)
        # Not in the library yet: it comes with the folder's scan
        self._scan_of = folder if photo is None else None
        self.sidebar.select(folder)
        self._open_arrived()

    def show_quick(self, path):
        view = QuickView(os.path.realpath(path))
        view.add_requested.connect(lambda folder, view=view: self._add_from_quick(view, folder))
        view.destroyed.connect(lambda _=None, view=view: self._forget_quick(view))
        self.quick_views.append(view)
        view.show()
        view.raise_()
        view.activateWindow()

    def _forget_quick(self, view):
        if view in self.quick_views:
            self.quick_views.remove(view)

    def _add_from_quick(self, view, folder):
        path = view.path
        view.close()
        self.parent().present()
        folder_id = self.browser.add_folder(folder)
        if folder_id is not None:
            self._opening = path
            self._scan_of = folder_id
            self._open_arrived()

    def on_job_ended(self, _status):
        if self._scan_of is not None:
            if self.service.scan_pending(self._scan_of):
                return
            self._scan_of = None
        self._open_arrived(scanned=True)

    def _open_arrived(self, loaded=False, scanned=False):
        """The photo asked for, once the grid has it. The grid fills while the folder is
        scanned. Once the scan has ended (or when there is none to wait for), it is given
        up when the grid has loaded and the library has the photo but the grid not (a
        filter hides it), or when the library still has no such photo. While the scan
        runs, a load is no answer: its rows may be older than the photo."""
        path = self._opening
        if path is None:
            return
        _folder, photo = self.service.locate_photo(path)
        row = self.model.row_of(photo) if photo is not None else None
        if row is not None:
            self._opening = self._scan_of = None
            self.nav.show_photo(row)
        elif self._scan_of is not None:
            return
        elif photo is None:
            if scanned:
                self._opening = None
        elif loaded or (scanned and not self.model.is_loading()):
            self._opening = None
