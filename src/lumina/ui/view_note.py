"""A few words over a photo that go away by themselves: "Paused", "★★★"."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel

from lumina.integration import style

_SHOWN_MS = 1500


class ViewNote(QLabel):
    def __init__(self, view):
        """At the bottom middle of `view`; the pointer goes through it."""
        super().__init__(view)
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_SHOWN_MS)
        self._timer.timeout.connect(self.hide)
        style.follow_density(
            self,
            lambda: self.setContentsMargins(
                style.gap(14), style.gap(8), style.gap(14), style.gap(8)
            ),
        )
        self.hide()

    def tell(self, text):
        self.setText(text)
        self.adjustSize()
        view = self.parentWidget()
        self.move((view.width() - self.width()) // 2, view.height() - self.height() - style.px(32))
        self.show()
        self.raise_()
        self._timer.start()
