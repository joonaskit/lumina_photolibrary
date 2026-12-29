"""The Develop view's session: one photo's edit, its renders, undo, presets and export.

Renders run in the Develop view's own worker process (core/edit/session.py), which
keeps the photo decoded. At most one render is in flight; while it runs, a newer
request replaces the waiting one, so the image follows a dragged control as fast
as renders come back and never falls behind. While a control moves the proxy is
rendered; when it stops, the screen-sized image. Zoomed in, the part of the photo in view
is then rendered from the full decode (`request_region`), and kept while a newer one is
made.

An edit is saved to the library when a change is committed (a control let go, a
point dropped, undo), not on every move. Undo and redo are a stack of committed
parameter states. An edit back at no change at all is removed from the library:
the photo is its original again.

A built-in style is applied as one change, and stays linked to the session until any
other change (#163): its amount can then be set, blended from the look before it
(`core/edit/styles.blend`), and each commit of the amount takes the place of the style's
step, so a drag back and forth is one step to undo. Small renders of each style on the
photo (`set_previews_wanted`) run on the Develop lane at low priority, so they never
hold up a render of the edit; hovering a style shows it on the photo without changing
the edit.

An export is a job of the ExportService (qt_models/exporting.py): it shows in the status
bar with Cancel, and is finished after a restart. It is rendered from the decode the
Develop process holds, not decoded again.
"""

import json
import os
from contextlib import contextmanager
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QFile, QObject, QTimer, Signal
from PySide6.QtGui import QImage

from lumina.core import colour_checker as _colour_checker
from lumina.core import db as dbm
from lumina.core import dcp as _dcp
from lumina.core import exporting
from lumina.core.edit import curves as _curves
from lumina.core.edit import history as _history
from lumina.core.edit import hsl as _hsl
from lumina.core.edit import look_files as _look_files
from lumina.core.edit import params as _params
from lumina.core.edit import pipeline as _pipeline
from lumina.core.edit import session as _session
from lumina.core.edit import styles as _styles
from lumina.qt_models import workers
from lumina.qt_models.exporting import ExportService

# What the Develop view asks of core's colour checker and camera profiles; the edit's
# records and ranges it takes from core/edit/params.py itself
patch_centres = _colour_checker.patch_centres
CHECKER_SAMPLE_SHARE = _colour_checker.SAMPLE_SHARE
PROFILE_FOLDERS = _dcp.default_folders
# Where each band sits on the hue circle, in degrees: for showing its colour
BAND_HUES = dict(zip(_params.BANDS, _hsl.CENTRES, strict=True))
PROXY, SCREEN, REGION = _session.PROXY, _session.SCREEN, _session.REGION
# The longer side of a style's preview, in pixels, and how long the edit must stay the same
# before they are rendered again
PREVIEW_SIDE = 160
_PREVIEW_DELAY_MS = 300


def curve_values(points, count):
    """The curve through `points` at `count` even steps from 0 to 1: for drawing it."""
    return _curves.evaluate(points, np.linspace(0.0, 1.0, count))


def _replaces(new, waiting):
    """Whether a request of kind `new` takes the place of the one waiting. A part of the
    photo never replaces what changes the look (the part is asked for again when the new
    look is shown); a proxy never replaces a screen render of the same look."""
    if new == REGION:
        return waiting == REGION
    return not (waiting == SCREEN and new == PROXY)


class DevelopSession(QObject):
    # The parameters shown changed: a move, a commit, undo, a preset
    params_changed = Signal(object)
    # A render came back: QImage, its histogram (4 x 256) and PROXY or SCREEN
    image_ready = Signal(object, object, str)
    # The photo was decoded: its width and height
    opened = Signal(int, int)
    # What is known of the photo's lens changed: see `lens_name`, `lens_state`
    lens_changed = Signal()
    # The names of the lenses that fit the camera, asked for by `request_lenses`
    lenses_ready = Signal(object)
    # The profiles the photo can be rendered with, asked for by `request_profiles`: a list
    # of (name, key), key "libraw", "standard" or a profile file's path
    profiles_ready = Signal(object)
    # Lumina made a profile and the edit uses it: what to tell the user
    profile_made = Signal(str)
    # Making a profile started or ended
    profile_busy_changed = Signal(bool)
    # A part of the photo rendered at the zoom came back: QImage, its (left, top) and the
    # size of the whole, in pixels of the image it is a part of
    region_ready = Signal(object, object, object)
    # A part of the photo started to be rendered, or no more is wanted or waiting
    region_loading_changed = Signal()
    # The original is being shown instead of the edit, or is not any more
    before_changed = Signal(bool)
    # The clipping warning is painted over the photo, or is not any more
    clipping_changed = Signal(bool)
    # The photo could not be opened or rendered: why
    failed = Signal(str)
    # The steps of the edit's history changed, or which of them is shown: undo, redo, a
    # commit, a step chosen in the list (see `history`)
    history_changed = Signal()
    # The open edit's snapshots changed (see `snapshots`)
    snapshots_changed = Signal()
    # An export ended: the destination, and None or why it failed
    exported = Signal(str, object)
    # An export found its destination taken at the last moment: the destination
    export_exists = Signal(str)
    # The style the edit is linked to and its amount (0 to 1), as (name, amount); None
    # once another change has ended the link
    style_linked = Signal(object)
    # A style's preview on the open photo: its name and the QImage
    style_preview_ready = Signal(str, object)
    # The styles shown changed: the user's styles folder was read again (#170)
    styles_changed = Signal()
    # The files in the user's styles folder that can't be read, each named, as a list
    style_errors = Signal(list)
    # Importing, saving, exporting or removing a style failed: why, naming the file
    style_file_failed = Signal(str)
    # Importing or exporting a preset failed: why, naming the file
    preset_file_failed = Signal(str)

    def __init__(self, service, parent=None, exporter=None):
        """`service` is the LibraryService; `exporter` the ExportService the photo is
        exported by, as a job (without one, the session has one of its own)."""
        super().__init__(parent)
        self.service = service
        self.exporter = exporter or ExportService(service, parent=self)
        self.exporter.ended.connect(self._on_export_ended)
        service.snapshots_changed.connect(self._on_snapshots_changed)
        # Export jobs this session queued: job id -> the destination
        self._exports = {}
        self.photo_id = None
        self.path = None
        # 0: the photo's own edit; more: a virtual copy
        self.copy = 0
        self.params = _params.Params()
        # What an edit of this photo starts as, and what a Reset goes back to: the lens
        # corrections on for a RAW file whose lens is known, else nothing (see `_on_opened`)
        self._baseline = _params.Params()
        # How the photo was taken, for finding its lens (lensdb.Shot), and the lens
        # profile the database has for it, if any; False before it is known
        self._shot = None
        self._lens = None
        self._lens_known = False
        self._lens_data = True
        # Whether the open photo is a RAW file, which has a camera profile; and the folders
        # the user keeps profiles in, asked for when they are needed (the UI's settings)
        self._raw = False
        self.profile_folders = list
        self._making_profile = False
        self._undo = []
        self._redo = []
        self._busy = False
        self._waiting = None
        self._token = 0
        self.screen_side = 2560
        # While the crop is being set, the whole photo is shown with the crop over it
        self._crop_view = False
        # While true, the photo as it is, without the edit, is shown: to compare
        self._before = False
        # While true, the renders have the clipping warning painted over them
        self._clipping = False
        # The open photo's (width, height) as decoded, before any turning of the edit
        self.size = None
        # A control is moving: what is shown is the proxy, and a part is not wanted
        self._moving = False
        # What the render in flight is of
        self._running = None
        # The style the edit is linked to, while no other change has been made: a _Link
        self._style = None
        self._styling = False
        # While a style is hovered: the edit with it, shown instead of the edit
        self._hover = None
        # Previews of the styles: whether they are wanted, what they were last asked for
        # (the photo and the edit without its look), and the renders not yet back
        self._previews_wanted = False
        self._preview_key = None
        self._preview_futures = []
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(_PREVIEW_DELAY_MS)
        self._preview_timer.timeout.connect(self._render_previews)
        self.params_changed.connect(lambda _params: self._schedule_previews())
        # The user's own styles, by the name shown (see `_name_user_styles`), and the
        # folder they are in; read on the IO lane by `reload_styles`
        self.styles_folder = _look_files.user_folder()
        self._user_styles = {}
        self._reading_styles = None
        self._read_styles_again = False

    # Opening and closing

    def open(self, photo_id, path, copy=0):
        """Edit the photo `photo_id` at `path` (it must be connected): its own edit, or
        virtual copy `copy`."""
        self.close()
        self.photo_id, self.path, self.copy = photo_id, path, copy
        self._end_style()
        self._hover = None
        self.exporter.opened_in_develop(path)
        self.size = None
        self._moving = False
        self._token += 1
        self._baseline = _params.Params()
        self._shot = self.service.lens_shot(photo_id)
        self._lens, self._lens_known, self._lens_data = None, False, True
        self._raw = False
        stored = self.service.edit_json(photo_id, copy)
        try:
            self.params = _params.from_json(stored) if stored else self._baseline
        except _params.NewerParams as error:
            # Read only, in a sense: nothing is saved over it
            self.photo_id = None
            self.failed.emit(f"This edit was made by a newer Lumina ({error})")
            return
        self._undo, self._redo = [], []
        self.history_changed.emit()
        self.snapshots_changed.emit()
        self.params_changed.emit(self.params)
        token = self._token
        workers.submit(
            _session.open_photo,
            path,
            self._shot,
            list(self.profile_folders()),
            on_done=lambda opened: self._on_opened(token, opened),
            on_error=lambda error: self._on_failed(token, error),
            owner=self,
            lane=workers.DEVELOP,
        )

    def close(self):
        """Stop editing: the decode in the worker is let go."""
        if self.path is None:
            return
        self._token += 1
        self._busy, self._waiting, self._running = False, None, None
        self._moving = False
        self._crop_view = False
        self._end_style()
        self._hover = None
        self._cancel_previews()
        if self._before:
            self._before = False
            self.before_changed.emit(False)
        self.photo_id = self.path = None
        self.exporter.opened_in_develop(None)
        self.copy = 0
        workers.submit(
            _session.close,
            on_done=lambda _r: None,
            on_error=lambda _e: None,
            owner=self,
            lane=workers.DEVELOP,
        )

    def is_open(self):
        return self.photo_id is not None

    def _on_opened(self, token, opened):
        if token != self._token:
            return
        self.size = (int(opened.size[0]), int(opened.size[1]))
        self._lens, self._lens_known, self._lens_data = opened.lens, True, opened.lens_data
        self._raw = opened.profile is not None
        if self._raw:
            # A RAW file has none of its lens's faults corrected and none of the camera's
            # look: new edits start with the corrections on and the camera's profile (or
            # Lumina's look). A photo with an edit keeps what the edit says
            lens = _params.Lens()
            if opened.lens is not None and opened.raw:
                lens = _params.Lens(enabled=True, profile=opened.lens)
            self._baseline = _params.Params(
                lens=lens, profile=_params.ColourProfile(*opened.profile)
            )
            # A copy made of a photo that had no edit holds the identity, which is not
            # where a RAW file's edit starts
            unedited = (
                self.params == _params.Params()
                if self.copy
                else self.params == _params.Params()
                and self.service.edit_json(self.photo_id) is None
            )
            if unedited:
                self.params = self._baseline
                self.params_changed.emit(self.params)
        self.lens_changed.emit()
        self.opened.emit(*self.size)
        self.request(SCREEN)
        self._schedule_previews()

    def _on_failed(self, token, error):
        if token != self._token:
            return
        self._busy, self._running = False, None
        self.failed.emit(getattr(error, "message", None) or str(error))

    # Changing the edit

    def preview(self, params):
        """A control is moving: show `params`, rendered small, without saving or undo."""
        if not self.is_open():
            return
        self._changing()
        same_look = self._shown(params) == self._shown(self.params) and self._hover is None
        self._hover = None
        self.params = params
        self.params_changed.emit(params)
        if not same_look:
            self._moving = True
            self.request(PROXY)

    def set_crop_view(self, on):
        """Show the whole photo, for setting the crop over it, or the cropped photo."""
        if on != self._crop_view:
            self._crop_view = on
            self.request(SCREEN)

    def _shown(self, params):
        # What is rendered: with the original wanted, no edit at all; in the crop view,
        # the photo without its crop, and without the masks, which are in the cropped
        # photo's coordinates
        if self._before:
            return _params.Params()
        if self._crop_view:
            return params.with_changes(crop=_params.Crop(), masks=())
        return params

    def set_before(self, on):
        """Show the photo as it is without the edit (`on`), or the edit again. Only what
        is shown: the edit and its controls are as they were."""
        if on != self._before:
            self._before = on
            self.before_changed.emit(on)
            self.request(SCREEN)

    def is_before(self):
        return self._before

    def set_clipping(self, on):
        """Paint where the photo is clipped over it (`on`): red where a colour is at its
        top, blue where all three are at 0. Only what is shown, kept from photo to
        photo; the histogram is always of the photo without it."""
        if on != self._clipping:
            self._clipping = on
            self.clipping_changed.emit(on)
            self.request(SCREEN)

    def is_clipping(self):
        return self._clipping

    def full_size(self):
        """The photo's (width, height) as the edit shows it at full size, or None before
        it is known."""
        if self.size is None:
            return None
        return _pipeline.output_size(*self.size, self._shown(self.params))

    def photo_aspect(self):
        """The open photo's width over its height as the edit turns it (the crop and the
        straightening do not change it), or None before it is known."""
        if self.size is None:
            return None
        width, height = self.size
        if self.params.rotate % 2:
            width, height = height, width
        return width / height

    def commit(self, params=None):
        """A change is done: keep it for undo, save it, and render it at screen size."""
        if not self.is_open():
            return
        params = params if params is not None else self.params
        before = self._committed()
        changed = params != before
        if changed:
            self._undo.append(before)
            self._redo.clear()
        self._set(params)
        # After the edit is set: the history names the step by what it now is
        if changed:
            self.history_changed.emit()

    def _committed(self):
        stored = self.service.edit_json(self.photo_id, self.copy)
        try:
            return _params.from_json(stored) if stored else self._baseline
        except _params.NewerParams:
            return _params.Params()

    def _set(self, params):
        self._changing()
        same_look = self._shown(params) == self._shown(self.params) and self._hover is None
        self._hover = None
        self._moving = False
        self.params = params
        self.params_changed.emit(params)
        self._save()
        if not same_look or not self._crop_view:
            self.request(SCREEN)

    def _save(self):
        # What a new edit starts as is no edit: the photo is its original (see `reset`). With
        # the lens corrections on to start with, an edit with them off is one to keep
        # A virtual copy stays whatever it holds: only the photo's own edit goes away
        if self.params == self._baseline and not self.copy:
            self.service.save_edit(self.photo_id, None)
        else:
            self.service.save_edit(self.photo_id, self.params.to_json(), self.copy)

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        if self._undo and self.is_open():
            self._redo.append(self.params)
            self._set(self._undo.pop())
            self.history_changed.emit()

    def redo(self):
        if self._redo and self.is_open():
            self._undo.append(self.params)
            self._set(self._redo.pop())
            self.history_changed.emit()

    def reset(self):
        """Back to where a new edit starts, as one step that can be undone."""
        self.commit(self._baseline)

    # The history list (#83)

    def history(self):
        """The edit's steps since it was opened, oldest first, and which of them is shown:
        ([name], index). The first is the edit as it was opened; those after the one shown
        are what Redo brings back."""
        states = [*self._undo, self.params, *reversed(self._redo)]
        return _history.labels(states), len(self._undo)

    def go_to(self, index):
        """Show step `index` of `history`: as that many undos (or redos) would, so Redo
        still brings back what came after it."""
        if not self.is_open():
            return
        index = max(0, min(index, len(self._undo) + len(self._redo)))
        current = self.params
        if index == len(self._undo):
            return
        while index < len(self._undo):
            self._redo.append(current)
            current = self._undo.pop()
        while index > len(self._undo):
            self._undo.append(current)
            current = self._redo.pop()
        self._set(current)
        self.history_changed.emit()

    # Snapshots (#83): named states of the edit, kept in the library beside it

    def snapshots(self):
        """[Snapshot] of the open edit, oldest first."""
        if not self.is_open():
            return []
        return self.service.snapshots(self.photo_id, self.copy)

    def save_snapshot(self, name):
        """Keep the edit as it is now as a snapshot called `name`."""
        if self.is_open():
            self.service.save_snapshot(self.photo_id, self.copy, name, self.params.to_json())

    def apply_snapshot(self, snapshot):
        """Put the edit back as the `snapshot` has it, as one step that can be undone."""
        if not self.is_open():
            return
        try:
            params = _params.from_json(snapshot.params)
        except _params.NewerParams as error:
            self.failed.emit(f"This snapshot was made by a newer Lumina ({error})")
            return
        self.commit(params)

    def delete_snapshot(self, snapshot):
        if self.is_open():
            self.service.delete_snapshot(self.photo_id, self.copy, snapshot.id)

    def _on_snapshots_changed(self, photo_id, copy):
        if self.is_open() and (photo_id, copy) == (self.photo_id, self.copy):
            self.snapshots_changed.emit()

    def baseline(self):
        """Where a new edit of the open photo starts, and a Reset goes back to."""
        return self._baseline

    def reset_fields(self, names):
        """Put the fields `names` of the edit back as a new edit starts, as one step that
        can be undone: a section's Reset."""
        self.commit(
            self.params.with_changes(**{name: getattr(self._baseline, name) for name in names})
        )

    # The camera profile

    def is_raw(self):
        """Whether the open photo is a RAW file (known once it is decoded): only those have
        a camera profile."""
        return self._raw

    def profile_name(self):
        """The name of the profile the edit renders with."""
        profile = self.params.profile
        return profile.name or {"libraw": "Neutral (LibRaw)", "standard": "Lumina Standard"}.get(
            profile.id, "Camera profile"
        )

    def request_profiles(self):
        """Ask for the profiles the photo can be rendered with: `profiles_ready` gives them."""
        if not self.is_open() or not self._raw:
            self.profiles_ready.emit([])
            return
        token = self._token
        workers.submit(
            _session.profile_choices,
            self._shot,
            list(self.profile_folders()),
            on_done=lambda choices: self._on_profiles(token, choices),
            on_error=lambda _error: self._on_profiles(token, []),
            owner=self,
            lane=workers.DEVELOP,
        )

    def _on_profiles(self, token, choices):
        if token == self._token:
            self.profiles_ready.emit(choices)

    def choose_profile(self, key, name=None):
        """Render with the profile `key`: "libraw", "standard", or a profile file's path
        (copied into the store first)."""
        if not self.is_open() or not self._raw:
            return
        if key in ("libraw", "standard"):
            self.commit(self.params.with_changes(profile=_params.ColourProfile(key, name or "")))
            return
        token = self._token
        workers.submit(
            _session.use_profile,
            os.fspath(key),
            on_done=lambda found: self._on_profile_stored(token, found),
            on_error=lambda error: self._on_failed(token, error),
            owner=self,
            lane=workers.DEVELOP,
        )

    def _on_profile_stored(self, token, found):
        if token == self._token:
            self.commit(self.params.with_changes(profile=_params.ColourProfile(*found)))

    def is_making_profile(self):
        return self._making_profile

    def _set_making(self, on):
        self._making_profile = on
        self.profile_busy_changed.emit(on)

    def fit_camera_look(self, limit=12):
        """Make a profile of the camera's own look from up to `limit` of its RAW files in
        the library and the JPEGs inside them, and render with it. Ends with
        `profile_made` or `failed`."""
        if not self.is_open() or not self._raw or self._making_profile or self._shot is None:
            return
        model = self._shot.model
        token = self._token
        self._set_making(True)

        def found(paths):
            if token != self._token:
                self._set_making(False)
                return
            if not paths:
                self._set_making(False)
                self.failed.emit(f"No RAW files of the {model} are connected to learn from")
                return
            workers.submit(
                _session.fit_camera_look,
                paths,
                model,
                on_done=lambda made: self._on_profile_made(token, made, "look", len(paths)),
                on_error=lambda error: self._on_making_failed(token, error),
                owner=self,
                priority=workers.LATER,
            )

        self.service.raw_files_of(
            model, limit, found, lambda error: self._on_making_failed(token, error)
        )

    def make_checker_profile(self, corners, linear=False):
        """Make a profile from the open photo of a colour target, `corners` the middles of
        its four corner patches as fractions of the photo as shown (dark skin, bluish
        green, black, white), and render with it. Ends with `profile_made` or `failed`."""
        if not self.is_open() or not self._raw or self._making_profile or self._shot is None:
            return
        token = self._token
        self._set_making(True)
        workers.submit(
            _session.checker_profile,
            self.path,
            self.params.to_json(),
            [tuple(map(float, c)) for c in corners],
            self._shot.model,
            linear,
            on_done=lambda made: self._on_profile_made(token, made, "target", 1),
            on_error=lambda error: self._on_making_failed(token, error),
            owner=self,
            lane=workers.DEVELOP,
        )

    def _on_profile_made(self, token, made, kind, count):
        self._set_making(False)
        if kind == "look":
            told = (
                f"Made “{made.name}” from {count} photos: {made.after:.1f} levels from their "
                f"JPEGs on average, against {made.before:.1f} with neutral colours."
            )
        else:
            told = (
                f"Made “{made.name}”: its colours are {made.before:.1f} ΔE00 from the target "
                f"on average, {made.after:.1f} at most."
            )
        if token == self._token:
            self.commit(
                self.params.with_changes(profile=_params.ColourProfile(made.ident, made.name))
            )
        self.profile_made.emit(f"{told} Saved as {made.path}")

    def _on_making_failed(self, token, error):
        self._set_making(False)
        self.failed.emit(getattr(error, "message", None) or str(error))

    # Auto

    def auto_tone(self):
        """Set the exposure and the Basic controls from the photo, as one step to undo."""
        self._ask_auto(_session.auto_tone, self._apply_tone)

    def auto_white_balance(self):
        """Set the temperature and tint that make the photo grey on average, as one step."""
        self._ask_auto(_session.auto_white_balance, self._apply_white_balance)

    def pick_white_balance(self, point):
        """Set the temperature and tint that make the photo grey at `point`, fractions of
        the photo as shown, as one step."""
        self._ask_auto(
            _session.white_balance_at,
            self._apply_white_balance,
            tuple(map(float, point)),
        )

    def _ask_auto(self, call, apply, *extra):
        if not self.is_open():
            return
        token = self._token
        workers.submit(
            call,
            self.path,
            self.params.to_json(),
            *extra,
            on_done=lambda found: token == self._token and apply(found),
            on_error=lambda error: self._on_making_failed_auto(token, error),
            owner=self,
            lane=workers.DEVELOP,
        )

    def _on_making_failed_auto(self, token, error):
        if token == self._token:
            self.failed.emit(getattr(error, "message", None) or str(error))

    def _apply_tone(self, found):
        exposure, basic = found
        self.commit(self.params.with_changes(exposure=exposure, basic=basic))

    def _apply_white_balance(self, found):
        if found is None:
            self.failed.emit("There is no light there to make grey")
            return
        temperature, tint = found
        self.commit(self.params.with_changes(temperature=temperature, tint=tint))

    # The lens

    def lens_name(self):
        """The name of the lens profile the edit has, else the one the database has for
        the photo, else None."""
        profile = self.params.lens.profile or self._lens
        return profile.name if profile is not None else None

    def lens_state(self):
        """What is known of the photo's lens: "waiting" (not yet), "known" (the database has
        it), "unknown" (it does not), or "no data" (there is no lens database at all)."""
        if not self._lens_known:
            return "waiting"
        if self._lens is not None:
            return "known"
        return "unknown" if self._lens_data else "no data"

    def detected_lens(self):
        """The profile the database has for the photo's own lens, or None."""
        return self._lens

    def request_lenses(self):
        """Ask for the lenses that fit the photo's camera: `lenses_ready` gives their names."""
        if not self.is_open() or self._shot is None:
            self.lenses_ready.emit([])
            return
        token = self._token
        workers.submit(
            _session.lens_names,
            self._shot,
            on_done=lambda names: self._on_lenses(token, names),
            on_error=lambda _error: self._on_lenses(token, []),
            owner=self,
            lane=workers.DEVELOP,
        )

    def _on_lenses(self, token, names):
        if token == self._token:
            self.lenses_ready.emit(names)

    def choose_lens(self, name):
        """Correct the photo as the lens called `name` (from `lenses_ready`) would need."""
        if not self.is_open() or self._shot is None:
            return
        token = self._token
        workers.submit(
            _session.lens_profile,
            self._shot,
            name,
            on_done=lambda profile: self._on_lens_chosen(token, profile),
            on_error=lambda error: self._on_failed(token, error),
            owner=self,
            lane=workers.DEVELOP,
        )

    def _on_lens_chosen(self, token, profile):
        if token != self._token or profile is None:
            return
        lens = replace(self.params.lens, enabled=True, profile=profile)
        self.commit(self.params.with_changes(lens=lens))
        self.lens_changed.emit()

    # Presets

    def presets(self):
        return [preset.name for preset in self.service.presets()]

    def apply_preset(self, name):
        document = self.service.preset(name)
        if document is None or not self.is_open():
            return
        try:
            self.commit(_params.apply_preset(self.params, json.loads(document)))
        except (ValueError, _params.NewerParams) as error:
            self.failed.emit(f"Preset “{name}” can't be used: {error}")

    def styles(self):
        """The styles, as (name, description, mine) in the order they are shown: the
        built-in ones, then the user's own (`mine`), each by a name of its own."""
        return [(style.name, style.description, False) for style in _styles.STYLES] + [
            (name, style.description, True) for name, style in self._user_styles.items()
        ]

    def _find_style(self, name):
        if name in self._user_styles:
            return self._user_styles[name]
        return _styles.style(name)

    def _all_styles(self):
        # (name shown, style)
        return [(style.name, style) for style in _styles.STYLES] + list(self._user_styles.items())

    def apply_style(self, name):
        """Put the style `name` over the edit's look, as one change. The edit is linked to
        it until another change: `set_style_amount` can then blend it in."""
        style = self._find_style(name)
        if style is None or not self.is_open():
            return
        before = self.params
        after = _params.apply_preset(before, style.document())
        steps = len(self._undo)
        with self._as_style():
            self.commit(after)
        self._style = _Link(name, before, after, 1.0, len(self._undo) > steps)
        self.style_linked.emit((name, 1.0))

    def style_link(self):
        """(name, amount) of the style the edit is linked to, or None."""
        return None if self._style is None else (self._style.name, self._style.amount)

    def preview_style_amount(self, amount):
        """The amount slider moves: show the linked style at `amount` (0 to 1), without
        saving or undo."""
        link = self._style
        if link is None or not self.is_open():
            return
        with self._as_style():
            self.preview(_styles.blend(link.before, link.after, amount))

    def set_style_amount(self, amount):
        """The amount slider is let go: the linked style at `amount`, saved, in the place
        of the style's step, so that it stays one step to undo."""
        link = self._style
        if link is None or not self.is_open():
            return
        params = _styles.blend(link.before, link.after, amount)
        with self._as_style():
            if link.stepped:
                self._set(params)
                # Back where it was before the style: no step at all
                if params == self._undo[-1]:
                    self._undo.pop()
                    link.stepped = False
                self.history_changed.emit()
            else:
                steps = len(self._undo)
                self.commit(params)
                link.stepped = len(self._undo) > steps
        link.amount = amount
        self.style_linked.emit((link.name, amount))

    @contextmanager
    def _as_style(self):
        # Changes made in this are the linked style's own: they keep the link
        self._styling = True
        try:
            yield
        finally:
            self._styling = False

    def _changing(self):
        # A change that is not the linked style's own ends the link
        if not self._styling:
            self._end_style()

    def _end_style(self):
        if self._style is not None:
            self._style = None
            self.style_linked.emit(None)

    def hover_style(self, name):
        """Show the edit with the style `name` on it, or the edit again (None): only what
        is shown, saving nothing and adding no step."""
        hover = None
        style = self._find_style(name) if name else None
        if style is not None and self.is_open():
            hover = _params.apply_preset(self.params, style.document())
        if hover != self._hover:
            self._hover = hover
            self.request(SCREEN)

    # Previews of the styles

    def set_previews_wanted(self, on):
        """Render the styles' previews, and again when the edit changes (`on`), or stop."""
        self._previews_wanted = on
        if on:
            self._schedule_previews()
        else:
            self._cancel_previews()

    def _schedule_previews(self):
        if self._previews_wanted and self.is_open() and self.size is not None:
            self._preview_timer.start()

    def _cancel_previews(self):
        self._preview_timer.stop()
        for future in self._preview_futures:
            future.cancel()
        self._preview_futures = []
        self._preview_key = None

    def _render_previews(self):
        if not (self._previews_wanted and self.is_open() and self.size is not None):
            return
        # A style replaces the whole look, so only the rest of the edit changes them
        base = _params.apply_preset(self.params, _params.preset(_params.Params(), _styles.LOOK))
        key = (self.path, self.copy, base.to_json())
        if key == self._preview_key:
            return
        self._cancel_previews()
        self._preview_key = key
        for name, style in self._all_styles():
            look = _params.apply_preset(base, style.document())
            self._preview_futures.append(
                workers.submit(
                    _session.render_small,
                    self.path,
                    look.to_json(),
                    PREVIEW_SIDE,
                    on_done=lambda rendered, name=name: self._on_preview(key, name, rendered),
                    on_error=lambda _error: None,
                    owner=self,
                    lane=workers.DEVELOP,
                    priority=workers.LATER,
                )
            )

    def _on_preview(self, key, name, rendered):
        if rendered is None or key != self._preview_key:
            return
        image = QImage(
            rendered.data,
            rendered.width,
            rendered.height,
            3 * rendered.width,
            QImage.Format.Format_RGB888,
        ).copy()
        self.style_preview_ready.emit(name, image)

    # The user's own styles, as files (#170)

    def reload_styles(self):
        """Read the user's styles folder again, on the IO lane; `styles_changed` follows
        when what is shown changes, and `style_errors` with the files that can't be read."""
        if self._reading_styles is not None and not self._reading_styles.done():
            # What changed meanwhile may not be in that read: once more after it
            self._read_styles_again = True
            return
        self._read_styles_again = False
        self._reading_styles = workers.submit(
            _look_files.read_folder,
            self.styles_folder,
            on_done=self._on_styles_read,
            on_error=self._on_styles_unread,
            owner=self,
            lane=workers.IO,
        )

    def _on_styles_read(self, result):
        self._reading_styles = None
        if self._read_styles_again:
            self.reload_styles()
        found, errors = result
        named = _name_user_styles(found)
        self.style_errors.emit(errors)
        if named == self._user_styles:
            return
        self._user_styles = named
        # The previews again, for the styles that came
        self._preview_key = None
        self._schedule_previews()
        self.styles_changed.emit()

    def _on_styles_unread(self, error):
        self._reading_styles = None
        self.style_errors.emit([f"{self.styles_folder}: {error}"])

    def user_style_names(self):
        """The names in the user's style files (not as shown), for a name being given."""
        return {style.name for style in self._user_styles.values()}

    def import_styles(self, paths, ask):
        """Copy the style files at `paths` into the user's styles folder, never changing
        them. Each is read on the IO lane; for one whose name is one of the user's styles
        already, `ask(name)` (on the window's thread) says "replace", "keep" (both) or
        "skip"."""
        paths = list(paths)
        workers.submit(
            _read_styles,
            paths,
            on_done=lambda read: self._add_styles(read, ask),
            on_error=lambda error: self.style_file_failed.emit(str(error)),
            owner=self,
            lane=workers.IO,
        )

    def _add_styles(self, read, ask):
        errors = [error for _style, error in read if error]
        writes = []
        for style, error in read:
            if error:
                continue
            write = self._placed(style, ask)
            if write is not None:
                writes.append(write)
        if errors:
            self.style_file_failed.emit("\n".join(errors))
        if writes:
            self._write_styles(writes)

    def _placed(self, style, ask):
        """(style, file name, replace) for writing `style` into the folder, or None when
        the user skips it: by `ask` when one of their styles has its name."""
        taken = next((each for each in self._user_styles.values() if each.name == style.name), None)
        if taken is not None:
            answer = ask(style.name)
            if answer == "skip":
                return None
            if answer == "replace":
                return (style, os.path.basename(taken.path), True)
        return (style, None, False)

    def save_style(self, name, description, ask):
        """Keep the look of the edit as it is now as the user's style `name`, a file in
        their styles folder; `ask` as for `import_styles` when they have one by that name."""
        if not self.is_open():
            return
        style = _look_files.Style(name, description, _look_files.look_of(self.params))
        write = self._placed(style, ask)
        if write is not None:
            self._write_styles([write])

    def _write_styles(self, writes):
        workers.submit(
            _write_styles,
            str(self.styles_folder),
            writes,
            on_done=self._on_styles_written,
            on_error=lambda error: self.style_file_failed.emit(str(error)),
            owner=self,
            lane=workers.IO,
        )

    def _on_styles_written(self, errors):
        if errors:
            self.style_file_failed.emit("\n".join(errors))
        self.reload_styles()

    def export_style(self, name, path, replace=False):
        """Write the style `name` to `path`, for sharing; over a file there only when
        `replace` (the user chose to replace it), else that fails, naming the file."""
        style = self._find_style(name)
        if style is None:
            return
        workers.submit(
            _export_style,
            style,
            path,
            replace,
            on_done=lambda error: error and self.style_file_failed.emit(error),
            on_error=lambda error: self.style_file_failed.emit(str(error)),
            owner=self,
            lane=workers.IO,
        )

    def remove_style(self, name):
        """Move the file of the user's style `name` to the trash. Built-in styles stay."""
        style = self._user_styles.get(name)
        if style is None:
            return
        workers.submit(
            _trash,
            style.path,
            on_done=lambda error: (
                error and self.style_file_failed.emit(error),
                self.reload_styles(),
            ),
            on_error=lambda error: self.style_file_failed.emit(str(error)),
            owner=self,
            lane=workers.IO,
        )

    def settings_document(self, sections):
        """The `sections` of the edit as it is now, to put over other photos."""
        return _params.preset(self.params, sections)

    def paste_settings(self, document):
        """Put the sections of `document` over the edit, as one change that can be undone."""
        if not self.is_open():
            return
        try:
            self.commit(_params.apply_preset(self.params, document))
        except _params.NewerParams as error:
            self.failed.emit(f"These settings can't be used: {error}")

    def save_preset(self, name, sections):
        """Keep `sections` of the current edit as the preset `name`."""
        document = _params.preset(self.params, sections)
        self.service.save_preset(name, json.dumps(document, sort_keys=True))

    def delete_preset(self, name):
        self.service.delete_preset(name)

    def import_presets(self, paths, ask):
        """Read preset files at `paths` into the library, never changing the files.

        Each file is read on the IO lane. For a preset whose name is already in the
        table, `ask(name)` says "replace", "keep" (both, with a numbered name) or
        "skip". A file that cannot be read is named in `preset_file_failed`.
        """
        paths = list(paths)
        workers.submit(
            _read_presets,
            paths,
            on_done=lambda read: self._add_presets(read, ask),
            on_error=lambda error: self.preset_file_failed.emit(str(error)),
            owner=self,
            lane=workers.IO,
        )

    def _add_presets(self, read, ask):
        errors = [error for _preset, error in read if error]
        taken = {preset.name for preset in self.service.presets()}
        for preset, error in read:
            if error:
                continue
            name = preset.name
            if name in taken:
                answer = ask(name)
                if answer == "skip":
                    continue
                if answer == "keep":
                    name = _free_preset_name(name, taken)
            taken.add(name)
            self.service.save_preset(name, json.dumps(preset.document, sort_keys=True))
        if errors:
            self.preset_file_failed.emit("\n".join(errors))

    def export_preset(self, name, path, replace=False):
        """Write the preset `name` to `path`, for sharing; over a file there only when
        `replace` (the user chose to replace it), else that fails, naming the file."""
        document = self.service.preset(name)
        if document is None:
            return
        workers.submit(
            _export_preset,
            _look_files.Preset(name, json.loads(document)),
            path,
            replace,
            on_done=lambda error: error and self.preset_file_failed.emit(error),
            on_error=lambda error: self.preset_file_failed.emit(str(error)),
            owner=self,
            lane=workers.IO,
        )

    def export_presets(self, folder):
        """Write every preset into `folder`, one `.lpreset` each, named after it.

        A name already in the folder gets a number; none of the existing files is
        overwritten. Failures are named in `preset_file_failed`.
        """
        presets = [(preset.name, json.loads(preset.params)) for preset in self.service.presets()]
        workers.submit(
            _export_presets,
            folder,
            presets,
            on_done=lambda errors: errors and self.preset_file_failed.emit("\n".join(errors)),
            on_error=lambda error: self.preset_file_failed.emit(str(error)),
            owner=self,
            lane=workers.IO,
        )

    # Rendering

    def request(self, kind):
        """Render the current parameters; the newest request waiting wins."""
        if self.is_open():
            self._enqueue((self._look(), kind, None))

    def request_region(self, zoom, centre, view):
        """Render the part of the photo in a view of `view` (width, height) device pixels
        at `zoom` (1.0: 100 %) with `centre` (fractions of the photo) in the middle. Not
        while a control moves: what is shown is then the proxy."""
        if self.is_open() and not self._moving:
            self._enqueue((self._look(), REGION, (zoom, tuple(centre), tuple(view))))

    def region_loading(self):
        """Whether a part of the photo is being rendered or waits to be."""
        return REGION in (self._running, self._waiting[1] if self._waiting else None)

    def _look(self):
        # What a render shows: the parameters (a hovered style's, while there is one), and
        # whether the warning is over them
        params = self._hover if self._hover is not None else self.params
        return (self._shown(params).to_json(), self._clipping)

    def _enqueue(self, job):
        before = self.region_loading()
        if not self._busy:
            self._start(job)
        elif self._waiting is None or _replaces(job[1], self._waiting[1]):
            self._waiting = job
        if self.region_loading() != before:
            self.region_loading_changed.emit()

    def _start(self, job):
        (params_json, warn), kind, spec = job
        self._busy, self._running = True, kind
        token = self._token
        if kind == REGION:
            call = (_session.render_region, self.path, params_json, *spec, warn)
        else:
            call = (_session.render, self.path, params_json, kind, self.screen_side, warn)
        workers.submit(
            *call,
            on_done=lambda rendered: self._on_rendered(token, job, rendered),
            on_error=lambda error: self._on_failed(token, error),
            owner=self,
            lane=workers.DEVELOP,
        )

    def _on_rendered(self, token, job, rendered):
        if token != self._token:
            return
        before = self.region_loading()
        self._busy, self._running = False, None
        image = QImage(
            rendered.data,
            rendered.width,
            rendered.height,
            3 * rendered.width,
            QImage.Format.Format_RGB888,
        ).copy()
        waiting, self._waiting = self._waiting, None
        if rendered.kind == REGION:
            # Only for the look that is shown: a part of an older one is dropped
            if job[0] == self._look() and not self._moving:
                self.region_ready.emit(image, rendered.corner, rendered.whole)
        else:
            self.image_ready.emit(image, rendered.histogram, rendered.kind)
        if waiting is not None:
            self._start(waiting)
        if self.region_loading() != before:
            self.region_loading_changed.emit()

    # Export

    def export(self, destination, options, replace=False):
        """Export the photo with the current edit, as a job: cancellable, and finished
        after a restart if the app quits first. Ends with `exported` or `export_exists`
        (the file appeared at the last moment and Replace was not chosen)."""
        if not self.is_open():
            return
        destination = os.path.abspath(os.fspath(destination))
        job = self.exporter.export_photo(self.photo_id, self.copy, destination, options, replace)
        self._exports[job] = destination

    def _on_export_ended(self, job, status):
        destination = self._exports.pop(job, None)
        if destination is None or status.state == dbm.CANCELLED:
            return
        failure = status.failures[0][1] if status.failures else None
        if failure == exporting.TAKEN:
            self.export_exists.emit(destination)
        elif status.state == dbm.DONE and failure is None:
            self.exported.emit(destination, None)
        else:
            self.exported.emit(destination, failure or status.message)


class _Link:
    """The style an edit is linked to: its name, the edit before and after it, the amount
    it is at, and whether its step is in the undo stack (none when it changed nothing)."""

    def __init__(self, name, before, after, amount, stepped):
        self.name, self.before, self.after = name, before, after
        self.amount, self.stepped = amount, stepped


# The user's style files (#170): run on the IO lane


def _name_user_styles(found):
    """The user's styles by the name each is shown by: its own, "Name (mine)" when a
    built-in style has it, and the file's name added when another of theirs has it."""
    built_in = {style.name for style in _styles.STYLES}
    named = {}
    for style in found:
        name = f"{style.name} (mine)" if style.name in built_in else style.name
        if name in named or name in built_in:
            name = f"{style.name} (mine, {os.path.basename(style.path)})"
        named[name] = style
    return named


def _read_styles(paths):
    """[(style, None) or (None, why)] for the files at `paths`, each read, none changed."""
    read = []
    for path in paths:
        try:
            read.append((_look_files.read(path, kind=_look_files.KIND_STYLE), None))
        except _look_files.StyleFileError as error:
            read.append((None, str(error)))
    return read


def _write_styles(folder, writes):
    """Write each (style, file name or None for a new one, replace) into `folder`. Returns
    the errors, each naming its file; never over a file unless `replace`."""
    os.makedirs(folder, exist_ok=True)
    errors = []
    for style, name, over in writes:
        # A new file never takes the place of one made meanwhile: another name is chosen
        for _attempt in range(100):
            file_name = name or _look_files.file_name(style.name, folder)
            path = os.path.join(folder, file_name)
            try:
                _look_files.write(path, style, replace=over)
                break
            except FileExistsError:
                if name is not None:
                    errors.append(f"{path}: is there already")
                    break
            except _look_files.StyleFileError as error:
                errors.append(str(error))
                break
    return errors


def _export_style(style, path, replace):
    """Write `style` to `path`: None, or why not, naming the file."""
    try:
        _look_files.write(path, style, replace=replace)
    except FileExistsError:
        return f"{path}: is there already, and was not replaced"
    except _look_files.StyleFileError as error:
        return str(error)
    return None


def _free_preset_name(name, taken):
    """A name like `name` that no preset has: "Name 2", "Name 3", …"""
    candidate, number = name, 2
    while candidate in taken:
        candidate, number = f"{name} {number}", number + 1
    return candidate


def _read_presets(paths):
    """[(preset, None) or (None, why)] for the files at `paths`, each read, none changed."""
    read = []
    for path in paths:
        try:
            read.append((_look_files.read(path, kind=_look_files.KIND_PRESET), None))
        except _look_files.StyleFileError as error:
            read.append((None, str(error)))
    return read


def _export_preset(preset, path, replace):
    """Write `preset` to `path`: None, or why not, naming the file."""
    try:
        _look_files.write(path, preset, replace=replace, kind=_look_files.KIND_PRESET)
    except FileExistsError:
        return f"{path}: is there already, and was not replaced"
    except _look_files.StyleFileError as error:
        return str(error)
    return None


def _export_presets(folder, presets):
    """Write each (name, document) into `folder` as a `.lpreset`, named after it.

    Returns the errors, each naming its file; a name there already gets a number, and
    none of the files is overwritten.
    """
    os.makedirs(folder, exist_ok=True)
    errors = []
    for name, document in presets:
        file_name = _look_files.file_name(name, folder, kind=_look_files.KIND_PRESET)
        path = os.path.join(folder, file_name)
        try:
            _look_files.write(
                path, _look_files.Preset(name, document), kind=_look_files.KIND_PRESET
            )
        except FileExistsError:
            errors.append(f"{path}: is there already")
        except _look_files.StyleFileError as error:
            errors.append(str(error))
    return errors


def _trash(path):
    """Move the file at `path` to the trash, never deleting it: None, or why not."""
    if not QFile.moveToTrash(path)[0]:
        return f"{path}: can't be moved to the trash"
    return None
