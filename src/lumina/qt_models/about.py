"""The About page's details (core/about.py), read on a thread: running `exiftool -ver`
and reading the libraries' versions take a moment, which the window does not wait for."""

import PySide6
from PySide6.QtCore import QObject, Signal, qVersion

from lumina.core import about
from lumina.qt_models import workers


class AboutService(QObject):
    # [(name, version)] of what Lumina runs on, and [(name, value)] of where it keeps
    # its files
    ready = Signal(list, list)

    def __init__(self, database=None, model_root=None, parent=None):
        """`database` is the library's file and `model_root` the models folder, the
        defaults when None."""
        super().__init__(parent)
        self.database = database
        self.model_root = model_root

    def request(self):
        """Read the details again; `ready` gives them."""
        workers.submit(
            _read,
            self.database,
            self.model_root,
            on_done=self._on_read,
            on_error=self._on_error,
            owner=self,
            lane=workers.IO,
        )

    def _on_read(self, read):
        components, paths = read
        self.ready.emit(components, paths)

    def _on_error(self, error):
        self.ready.emit([("Details", f"could not be read ({error})")], [])


def _read(database, model_root):
    components = about.components()
    # Qt's, which core does not import, after Python's
    at = next((i + 1 for i, (name, _v) in enumerate(components) if name == "Python"), 0)
    components[at:at] = [("Qt", qVersion()), ("PySide6", PySide6.__version__)]
    return components, about.paths(database, model_root)
