"""Year, camera, lens, flag, rating, label, edit state, merge, sharpness and keyword, above the
grid: what is shown; then the order it is shown in. Clear at the right end shows
everything again, in the same order. The row wraps when the window is narrow."""

from PySide6.QtCore import QLocale, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QWidget,
)

from lumina.core import keywords as keywordm
from lumina.core.dbtypes import (
    BY_EDITED,
    BY_IMPORTED,
    BY_NAME,
    BY_RATING,
    BY_SIZE,
    BY_TIME,
    HDR,
    LABELS,
    NO_LABEL,
    PANORAMA,
    PICKED,
    REJECTED,
    RELEVANCE,
    UNFLAGGED,
)
from lumina.integration import style
from lumina.qt_models.library_model import (
    BLURRY,
    EDITED,
    MERGED,
    NOT_MERGED,
    NOT_RATED,
    UNEDITED,
)
from lumina.ui.flow_layout import FlowLayout

FLAG_CHOICES = (
    ("All flags", None),
    ("Thumbs up", PICKED),
    ("Not flagged", UNFLAGGED),
    ("Thumbs down", REJECTED),
)

RATING_CHOICES = (
    ("Any rating", None),
    ("★ 1 or more", 1),
    ("★★ 2 or more", 2),
    ("★★★ 3 or more", 3),
    ("★★★★ 4 or more", 4),
    ("★★★★★ 5", 5),
    ("Not rated", NOT_RATED),
)

LABEL_CHOICES = (
    ("Any label", None),
    *((label.capitalize(), label) for label in LABELS),
    ("No label", NO_LABEL),
)

EDIT_CHOICES = (
    ("Edited and unedited", None),
    ("Edited", EDITED),
    ("Unedited", UNEDITED),
)

MERGE_CHOICES = (
    ("Merged and unmerged", None),
    ("Merges", MERGED),
    ("HDR", HDR),
    ("Panoramas", PANORAMA),
    ("Not merges", NOT_MERGED),
)

SORT_CHOICES = (
    ("By capture time", BY_TIME),
    ("By file name", BY_NAME),
    ("By rating", BY_RATING),
    ("By date imported", BY_IMPORTED),
    ("By last edited", BY_EDITED),
    ("By file size", BY_SIZE),
)
RELEVANCE_CHOICE = ("By relevance", RELEVANCE)

# Each order's words (ascending, descending), and the way it goes when chosen: the one
# most often wanted
SORT_WAYS = {
    BY_TIME: ("Oldest first", "Newest first", False),
    BY_NAME: ("A to Z", "Z to A", False),
    BY_RATING: ("Fewest stars first", "Most stars first", True),
    BY_IMPORTED: ("Imported earliest first", "Imported latest first", True),
    BY_EDITED: ("Edited earliest first", "Edited latest first", True),
    BY_SIZE: ("Smallest first", "Largest first", True),
}

# Blurry is measured against the best photo of the photo's stack, so only stacks have any
SHARPNESS_CHOICES = (
    ("Sharp and blurry", None),
    ("Blurry in stacks", BLURRY),
)


# The cells the grid would show if the choice were made
COUNT_ROLE = Qt.ItemDataRole.UserRole + 1
_FILTERS = (
    "year",
    "camera",
    "lens",
    "flag",
    "rating",
    "label",
    "edit",
    "merge",
    "sharpness",
    "keyword",
)


class _CountDelegate(QStyledItemDelegate):
    """A choice with its count, in the open list only: the closed combo draws the item's
    text, so the filters' row is no wider for the counts."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        count = index.data(COUNT_ROLE)
        if count is not None:
            option.text = f"{option.text} ({QLocale().toString(count)})"


class FilterBar(QWidget):
    # Something was chosen: read `values()`
    changed = Signal()
    # A flag to show only, or None for all
    flag_changed = Signal(object)
    # NOT_RATED, or a number of stars to show those with that many or more, or None for all
    rating_changed = Signal(object)
    # A colour label to show only, NO_LABEL for the photos without one, or None for all
    label_changed = Signal(object)
    # EDITED or UNEDITED to show only those, or None for all
    edit_changed = Signal(object)
    # MERGED, NOT_MERGED, HDR or PANORAMA to show only those, or None for all
    merge_changed = Signal(object)
    # BLURRY to show only the blurry photos of stacks, or None for all
    sharpness_changed = Signal(object)
    # A keyword path to show only the photos given it or one below it, or None for all
    keyword_changed = Signal(object)
    # Save the filters as a smart collection
    save_requested = Signal()
    # The order chosen: a key of SORT_KEYS or RELEVANCE, and whether it is reversed
    sort_changed = Signal(str, bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        # Wraps onto another row rather than set the window's minimum width
        layout = FlowLayout(self)
        self._searching = False
        # As LibraryModel counts them, or None before the first count
        self._counts = None
        self.year = self._combo("All years")
        self.camera = self._combo("All cameras")
        self.lens = self._combo("All lenses")
        # Not the library's choices: the same whatever the folder
        self.flag = self._fixed_combo(FLAG_CHOICES, self.flag_changed)
        self.rating = self._fixed_combo(RATING_CHOICES, self.rating_changed)
        self.label = self._fixed_combo(LABEL_CHOICES, self.label_changed)
        self.edit = self._fixed_combo(EDIT_CHOICES, self.edit_changed)
        self.merge = self._fixed_combo(MERGE_CHOICES, self.merge_changed)
        self.merge.setToolTip("HDR merges and panoramas, or the photos that are not merges")
        self.sharpness = self._fixed_combo(SHARPNESS_CHOICES, self.sharpness_changed)
        self.sharpness.setToolTip(
            "Photos much less sharp than the sharpest of their stack, to reject or review"
        )
        self.keyword = self._fixed_combo((("Any keyword", None),), self.keyword_changed)
        self.keyword.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.keyword.setMaximumWidth(style.px(240))
        for combo in (self.year, self.camera, self.lens):
            layout.addWidget(combo)
        # What the photos are, then what was done with them
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedWidth(1)
        layout.add_separator(divider)
        for combo in self._done_combos():
            layout.addWidget(combo)
            combo.currentIndexChanged.connect(self._update_clear)
        for combo in (self.year, self.camera, self.lens):
            combo.currentIndexChanged.connect(self._update_clear)
        # What is shown, then its order
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedWidth(1)
        layout.add_separator(divider)
        self.sort = QComboBox()
        self.sort.setObjectName("row")
        self.sort.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.sort.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.sort.setToolTip("The order of the photos")
        for text, key in SORT_CHOICES:
            self.sort.addItem(text, key)
        self.sort.currentIndexChanged.connect(self._sort_chosen)
        layout.addWidget(self.sort)
        self.direction = QPushButton()
        self.direction.setObjectName("row")
        self.direction.clicked.connect(self._flip)
        layout.addWidget(self.direction)
        self._descending = False
        self._show_direction()
        self.clear_button = QPushButton("Clear")
        # Rounded for its height in the row, not a dialog's button's
        self.clear_button.setObjectName("row")
        self.clear_button.setToolTip("Show every photo again")
        self.clear_button.clicked.connect(self.clear)
        layout.add_trailing(self.clear_button)
        self.save_button = QPushButton("Save…")
        self.save_button.setObjectName("row")
        self.save_button.setToolTip("Save these filters as a smart collection")
        self.save_button.clicked.connect(self.save_requested)
        layout.add_trailing(self.save_button)
        # As tall and as round as the toolbar's cards and search field, whatever the font
        for combo in self._combos():
            combo.setObjectName("row")
            combo.setItemDelegate(_CountDelegate(combo))
        style.follow_density(self, lambda: self._fit(layout))
        self._update_clear()

    def set_counts(self, counts):
        """Tell each choice how many cells it would show ({filter: {choice: cells}}, a
        keyword's path casefolded; a choice not there would show none)."""
        self._counts = counts
        self._show_counts(_FILTERS)

    def _show_counts(self, names):
        if self._counts is None:
            return
        for name in names:
            combo = getattr(self, name)
            counted = self._counts[name]
            for index in range(combo.count()):
                value = combo.itemData(index)
                if name == "keyword" and value is not None:
                    value = value.casefold()
                combo.setItemData(index, counted.get(value, 0), COUNT_ROLE)
            # The open list is as wide as the combo unless told: wide enough for the counts
            view = combo.view()
            view.setMinimumWidth(
                view.sizeHintForColumn(0)
                + 2 * view.frameWidth()
                + view.verticalScrollBar().sizeHint().width()
            )

    def _fit(self, layout):
        layout.setContentsMargins(0, 0, 0, style.gap(8))
        layout.setSpacing(style.gap(8))
        for widget in (*self._combos(), self.sort, self.clear_button, self.save_button):
            widget.setFixedHeight(style.row_height())
        self.direction.setFixedSize(style.row_height(), style.row_height())

    def _combos(self):
        return (self.year, self.camera, self.lens, *self._done_combos())

    def _done_combos(self):
        """The choices of what was done with the photos, after the divider, each with a
        signal of its own."""
        return (
            self.flag,
            self.rating,
            self.label,
            self.edit,
            self.merge,
            self.sharpness,
            self.keyword,
        )

    def _update_clear(self):
        active = any(combo.currentIndex() for combo in self._combos())
        self.clear_button.setEnabled(active)
        self.save_button.setEnabled(active or self._searching)

    def set_searching(self, on):
        """Whether a search is on, which a smart collection can save too."""
        self._searching = on
        self._update_clear()

    def clear(self):
        """Every filter back to all, each signal once for what changed."""
        before = self.values()
        changed = [combo for combo in self._done_combos() if combo.currentIndex()]
        for combo in self._combos():
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self._update_clear()
        if self.values() != before:
            self.changed.emit()
        signals = {
            self.flag: self.flag_changed,
            self.rating: self.rating_changed,
            self.label: self.label_changed,
            self.edit: self.edit_changed,
            self.merge: self.merge_changed,
            self.sharpness: self.sharpness_changed,
            self.keyword: self.keyword_changed,
        }
        for combo in changed:
            signals[combo].emit(None)

    # The order

    def sort_value(self):
        """(key, descending): a key of SORT_KEYS or RELEVANCE, and whether reversed."""
        return self.sort.currentData(), self._descending

    def set_sort(self, key, descending):
        """Show the order `key` (of SORT_KEYS), reversed when `descending`; no signal."""
        self.sort.blockSignals(True)
        self.sort.setCurrentIndex(max(self.sort.findData(key), 0))
        self.sort.blockSignals(False)
        self._descending = bool(descending)
        self._show_direction()

    def show_relevance(self, on):
        """While searching, the search's own order is offered, and chosen; no signal."""
        index = self.sort.findData(RELEVANCE)
        self.sort.blockSignals(True)
        if on and index < 0:
            self.sort.insertItem(0, *RELEVANCE_CHOICE)
            self.sort.setCurrentIndex(0)
        elif not on and index >= 0:
            self.sort.removeItem(index)
        self.sort.blockSignals(False)
        self._show_direction()

    def _sort_chosen(self, _index):
        key = self.sort.currentData()
        self._descending = SORT_WAYS[key][2] if key in SORT_WAYS else False
        self._show_direction()
        self.sort_changed.emit(key, self._descending)

    def _flip(self):
        key = self.sort.currentData()
        if key not in SORT_WAYS:
            return
        self._descending = not self._descending
        self._show_direction()
        self.sort_changed.emit(key, self._descending)

    def _show_direction(self):
        ways = SORT_WAYS.get(self.sort.currentData())
        # A search's own order goes one way: best first
        self.direction.setEnabled(ways is not None)
        self.direction.setText("↓" if self._descending else "↑")
        self.direction.setToolTip(
            ways[self._descending] if ways is not None else "Best match first"
        )

    def _fixed_combo(self, choices, changed):
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        for text, value in choices:
            combo.addItem(text, value)
        combo.currentIndexChanged.connect(lambda _index: changed.emit(combo.currentData()))
        return combo

    def keyword_value(self):
        """A keyword path, or None for any."""
        return self.keyword.currentData()

    def set_keywords(self, paths):
        """The keywords to choose from, as paths by name; a choice still there stays
        chosen. Signals `keyword_changed` when the chosen one went."""
        current = self.keyword.currentData()
        self.keyword.blockSignals(True)
        while self.keyword.count() > 1:
            self.keyword.removeItem(1)
        for path in paths:
            depth = len(keywordm.levels(path)) - 1
            self.keyword.addItem("\u2003" * depth + keywordm.leaf(path), path)
            self.keyword.setItemData(self.keyword.count() - 1, path, Qt.ItemDataRole.ToolTipRole)
        index = self.keyword.findData(current) if current is not None else 0
        self.keyword.setCurrentIndex(max(index, 0))
        self.keyword.blockSignals(False)
        self._show_counts(("keyword",))
        self._update_clear()
        if self.keyword.currentData() != current:
            self.keyword_changed.emit(self.keyword.currentData())

    def set_keyword(self, path):
        """Choose keyword `path` (None for any); signals `keyword_changed` if that is a
        change. A keyword that is not in the list is not chosen."""
        index = self.keyword.findData(path) if path is not None else 0
        self.keyword.setCurrentIndex(max(index, 0))

    def apply(self, values):
        """Choose year, camera, lens, flag, rating, label, edit state, merge, sharpness and
        keyword from the dict `values` (keys "year", "camera", "lens", "flag", "rating",
        "label", "edit", "merge", "sharpness", "keyword"; a missing one is any); a choice
        that is not there is any. Signals once for the year, camera and lens together."""
        before = self.values()
        for name in ("year", "camera", "lens"):
            combo = getattr(self, name)
            combo.blockSignals(True)
            combo.setCurrentIndex(max(combo.findData(values.get(name)), 0))
            combo.blockSignals(False)
        for name in ("flag", "rating", "label", "edit", "merge", "sharpness", "keyword"):
            combo = getattr(self, name)
            combo.setCurrentIndex(max(combo.findData(values.get(name)), 0))
        self._update_clear()
        if self.values() != before:
            self.changed.emit()

    def edit_value(self):
        """EDITED or UNEDITED to show only those, or None for all."""
        return self.edit.currentData()

    def merge_value(self):
        """MERGED, NOT_MERGED, HDR or PANORAMA to show only those, or None for all."""
        return self.merge.currentData()

    def sharpness_value(self):
        """BLURRY to show only the blurry photos of stacks, or None for all."""
        return self.sharpness.currentData()

    def rating_value(self):
        """NOT_RATED, a number of stars, or None for all."""
        return self.rating.currentData()

    def label_value(self):
        """A colour label, NO_LABEL, or None for all."""
        return self.label.currentData()

    def flag_value(self):
        """The flag to show only, or None for all."""
        return self.flag.currentData()

    def _combo(self, everything):
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setMinimumWidth(style.px(120))
        # A long lens name is cut short rather than making the row wider than the window
        combo.setMaximumWidth(style.px(280))
        # Never narrower than its text
        combo.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        combo.addItem(everything, None)
        combo.currentIndexChanged.connect(lambda _index: self.changed.emit())
        return combo

    def values(self):
        """(year, camera, lens): each None for any."""
        return tuple(combo.currentData() for combo in (self.year, self.camera, self.lens))

    def set_choices(self, years, cameras, lenses):
        """What there is to choose from. A choice still there stays chosen; one that is
        not goes back to "All". Signals `changed` once, if a choice went."""
        before = self.values()
        for combo, values in ((self.year, years), (self.camera, cameras), (self.lens, lenses)):
            current = combo.currentData()
            combo.blockSignals(True)
            while combo.count() > 1:
                combo.removeItem(1)
            for value in values:
                combo.addItem(value, value)
            index = combo.findData(current) if current is not None else 0
            combo.setCurrentIndex(max(index, 0))
            combo.blockSignals(False)
        self._show_counts(("year", "camera", "lens"))
        self._update_clear()
        if self.values() != before:
            self.changed.emit()
