"""Culling: thumbs up and down, stars, colour labels, and undoing them, for the photo shown
or the ones chosen in the grid."""

from PySide6.QtCore import QObject, Signal

from lumina.core.dbtypes import NO_LABEL, PICKED, REJECTED
from lumina.ui import labels, settings, shortcuts, stars
from lumina.ui.window_common import _GRID, _NO_PHOTO, _VIEWER, FLAG_NAMES


class Culling(QObject):
    # A flag, rating or label given or cleared, in words: "IMG_1.CR3  ·  ★★★"
    marked = Signal(str)

    def __init__(self, nav, model, actions, rating_bar, messages, parent=None):
        """`actions` has the window's pick, reject, unflag, rate (a list, 0 to 5 stars),
        label ({label: action}), undo_flag and redo_flag actions; `rating_bar` is the
        toolbar's StarRating and `messages` the window's status bar."""
        super().__init__(parent)
        self.nav = nav
        self.model = model
        self.actions = actions
        self.rating_bar = rating_bar
        self.messages = messages
        nav.chosen_changed.connect(self.update_actions)

    def _changed(self):
        self.nav.chosen_changed.emit()
        self.nav.status_changed.emit()

    def _name(self, rows):
        return self.model.name(rows[0]) if len(rows) == 1 else f"{len(rows)} photos"

    def flag_photos(self, flag):
        """Thumbs up (PICKED), down (REJECTED) or neither for the photo shown, or the
        ones chosen in the grid; when they have it already, clear it."""
        page = self.nav.page()
        rows = self.nav.chosen_rows()
        name = self._name(rows)
        given = self.model.toggle_flag(rows, flag) if rows else None
        if given is not None:
            self.marked.emit(f"{name}  ·  {FLAG_NAMES.get(given, 'No flag')}")
        if given in (PICKED, REJECTED) and page == _VIEWER and settings.advance_after_flag():
            self.nav.step(1)
        self._changed()

    def rate_photos(self, number):
        """`number` stars (0 for none) for the photo shown, open or the ones chosen in the grid;
        when they have that many already, clear it."""
        page = self.nav.page()
        rows = self.nav.chosen_rows()
        name = self._name(rows)
        given = self.model.toggle_rating(rows, number) if rows else None
        if given is not None:
            self.marked.emit(f"{name}  ·  {stars.text(given) or 'No stars'}")
        if given and page == _VIEWER and settings.advance_after_flag():
            self.nav.step(1)
        self._changed()

    def label_photos(self, label):
        """The colour `label` (NO_LABEL for none) for the photo shown, or the ones chosen in
        the grid; when they have it already, clear it."""
        page = self.nav.page()
        rows = self.nav.chosen_rows()
        name = self._name(rows)
        given = self.model.toggle_label(rows, label) if rows else None
        if given is not None:
            self.marked.emit(f"{name}  ·  {labels.text(given) or 'No label'}")
        if given and page == _VIEWER and settings.advance_after_flag():
            self.nav.step(1)
        self._changed()

    def undo_flags(self):
        names = {"rating": "Rating", "label": "Label", "keywords": "Keywords"}
        what = names.get(self.model.last_change(), "Flag")
        if self.model.undo_flags():
            self.messages.showMessage(f"{what} change undone", 3000)
        self._changed()

    def redo_flags(self):
        if self.model.redo_flags():
            self.messages.showMessage("Change redone", 3000)
        self._changed()

    def update_actions(self, *_args):
        actions = self.actions
        rows = self.nav.chosen_rows()
        given = {self.model.flag(row) for row in rows}
        for action, flag in ((actions.pick, PICKED), (actions.reject, REJECTED)):
            shortcuts.enable(action, bool(rows), _NO_PHOTO)
            action.setChecked(given == {flag})
        shortcuts.enable(actions.unflag, bool(rows), _NO_PHOTO)
        given_stars = {self.model.rating(row) for row in rows}
        for action in actions.rate:
            shortcuts.enable(action, bool(rows), _NO_PHOTO)
        for number, action in enumerate(actions.rate[1:], 1):
            action.setCheckable(True)
            action.setChecked(given_stars == {number})
        given_labels = {self.model.label(row) for row in rows}
        for label, action in actions.label.items():
            shortcuts.enable(action, bool(rows), _NO_PHOTO)
            if label != NO_LABEL:
                action.setChecked(given_labels == {label})
        # Photos that differ show no stars, as neither flag button shows as set
        self.rating_bar.setEnabled(bool(rows))
        self.rating_bar.set_rating(next(iter(given_stars)) if len(given_stars) == 1 else 0)
        browsing = self.nav.page() in (_GRID, _VIEWER)
        shortcuts.enable(
            actions.undo_flag,
            browsing and self.model.can_undo_flags(),
            "Nothing to undo" if browsing else "In the grid and the viewer",
        )
        shortcuts.enable(
            actions.redo_flag,
            browsing and self.model.can_redo_flags(),
            "Nothing to redo" if browsing else "In the grid and the viewer",
        )
