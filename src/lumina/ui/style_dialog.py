"""The user's own styles as files (#170): naming a look kept as a style, and what to do
when a style comes in with the name of one they have."""

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from lumina.integration import style


class StyleDialog(QDialog):
    """A name and a description for the look of the edit, kept as a style. Says when the
    name is one of the user's styles already; what then is asked when it is saved."""

    def __init__(self, taken, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Save Look as Style")
        self._taken = set(taken)
        layout = QVBoxLayout(self)
        layout.setSpacing(style.gap(8))
        layout.addWidget(QLabel("Name:"))
        self._name = QLineEdit()
        self._name.setPlaceholderText("My style")
        layout.addWidget(self._name)
        layout.addWidget(QLabel("What it looks like (optional):"))
        self._description = QLineEdit()
        layout.addWidget(self._description)
        self._note = QLabel()
        self._note.setWordWrap(True)
        layout.addWidget(self._note)
        note = QLabel(
            "Keeps the look: tone, colour, HSL, black and white, grading, curves, matte, "
            "vignette and grain. Not the exposure, white balance or framing."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)
        layout.addWidget(self._buttons)
        self._name.textChanged.connect(self._check)
        self._check()

    def name(self):
        return self._name.text().strip()

    def description(self):
        return self._description.text().strip()

    def _check(self):
        name = self.name()
        self._buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(bool(name))
        self._note.setText(
            f"You have a style called “{name}”: you'll be asked whether to replace it."
            if name in self._taken
            else ""
        )
        self._note.setVisible(name in self._taken)


def ask_on_clash(parent, word="style"):
    """`ask(name)` for a style or preset coming in with the name of one of the user's:
    "replace", "keep" (both) or "skip", asked in a message box."""

    def ask(name):
        box = QMessageBox(parent)
        box.setWindowTitle(f"{word.capitalize()} Already There")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"You have a {word} called “{name}” already.")
        box.setInformativeText("Replace it with this one, keep both, or skip this one?")
        replace = box.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
        keep = box.addButton("Keep Both", QMessageBox.ButtonRole.AcceptRole)
        skip = box.addButton("Skip", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(skip)
        box.exec()
        clicked = box.clickedButton()
        if clicked is replace:
            return "replace"
        if clicked is keep:
            return "keep"
        return "skip"

    return ask
