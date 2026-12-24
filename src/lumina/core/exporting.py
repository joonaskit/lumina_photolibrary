"""Exporting many photos to a folder, as a job in the library's database.

One row a file (db.export_items), so a quit or a crash resumes where it was and a file
done is not made again. The rules it keeps:
- The originals are only read. A file is never written over unless the job was made with
  Replace, and that is decided when the file is written (`export.export` places it by an
  exclusive create), not only when the job is planned: a file that appears meanwhile is
  kept and named as a failure.
- A photo whose drive is not connected is waited for, not failed. A photo that cannot be
  exported is named, with why, and the rest go on.
- A cancel stops before the next file (or inside one, when the render can be stopped)
  and reports `cancelled`; a part file goes with it. `done` is reported only when every
  file was made or named as failed.
"""

import dataclasses
import json
import os

from lumina.core import db as dbm
from lumina.core import volumes
from lumina.core.dbtypes import EXPORTING
from lumina.core.edit import export as _export
from lumina.core.edit import params as _params
from lumina.core.edit.export_options import ExportOptions, suggested_name
from lumina.core.errors import NotConnected, PhotoError
from lumina.core.library import _Job

# An item's `state`
TO_DO, EXPORTED, NOT_EXPORTED = 0, 1, 2
# Why a file was not written: one was there, and the job was not made with Replace
TAKEN = "already exists, and Replace was not chosen"


def destinations(photos, folder, options):
    """The files to write: [(photo id, copy, destination)] for `photos`, [(Photo, copy, the
    photo's path)], named as `export_options.suggested_name` says, numbered in this order.
    Two photos that would have one name get "-2", "-3" and so on, as does a name that is
    the original of another of them; a name that is the photo's own, in its own folder,
    gets "-edit": an export never writes to the original."""
    originals = {os.path.realpath(source) for _photo, _copy, source in photos}
    taken, planned = set(), []
    for number, (photo, copy, source) in enumerate(photos, 1):
        name = suggested_name(source, options, copy, photo, number)
        stem, extension = os.path.splitext(name)

        def free(candidate):
            path = os.path.realpath(os.path.join(folder, candidate))
            return candidate.casefold() not in taken and path not in originals

        candidate = name
        if not free(candidate):
            own = _same_file(os.path.join(folder, name), source)
            candidate = f"{stem}-edit{extension}" if own else f"{stem}-2{extension}"
            again = 2
            while not free(candidate):
                again += 1
                candidate = f"{stem}-{again}{extension}"
        taken.add(candidate.casefold())
        planned.append((photo.id, copy, os.path.join(folder, candidate)))
    return planned


def _same_file(path, other):
    return os.path.realpath(path) == os.path.realpath(other)


def queue(library, entries, folder, options, replace=False, mounts=None):
    """Queue an export of `entries` [(photo id, copy)] to `folder` and return the job's
    id. `mounts` (volumes.read_mounts()) lets a photo's own folder be told from the
    destination."""
    options.check()
    rows = {row.id: row for row in library.photo_rows([photo for photo, _copy in entries])}
    photos = []
    for photo_id, copy in entries:
        row = rows.get(photo_id)
        if row is None:
            continue
        source = volumes.resolve(row.volume_key, row.path, mounts) if mounts else None
        photos.append((row, copy, source or row.path))
    folder = os.path.abspath(os.path.expanduser(folder))
    return library.add_export_job(
        json.dumps(dataclasses.asdict(options)),
        replace,
        folder,
        destinations(photos, folder, options),
    )


def queue_file(library, photo_id, copy, destination, options, replace=False):
    """Queue an export of one photo (its virtual copy `copy`) to the file `destination`,
    named as the user chose, and return the job's id."""
    options.check()
    destination = os.path.abspath(os.path.expanduser(os.fspath(destination)))
    return library.add_export_job(
        json.dumps(dataclasses.asdict(options)),
        replace,
        os.path.dirname(destination),
        [(photo_id, copy, destination)],
    )


def render(source, params, destination, options, replace, should_stop=lambda: False):
    """Render one photo and write it (a function of its own, so that it can run in a
    worker process, where the job's `should_stop` can't go)."""
    return _export.export(source, params, destination, options, replace, should_stop)


def render_blind(source, params, destination, options, replace):
    """`render` without a `should_stop`, for a worker process (a function can't be sent
    there): a cancel waits for the file being written."""
    return _export.export(source, params, destination, options, replace)


def run(library, job_id, mounts, should_stop=lambda: False, report=None, render=render):
    """Run export job `job_id` to its end and return its state. Raises NotConnected,
    leaving the job queued, when a photo's drive is not mounted. `render(source, params,
    destination, options, replace, should_stop)` writes one file (see `render`)."""
    report = report or (lambda phase, done, total, changed: None)
    job = _Job(library, job_id, report)
    options_json, replace, folder = library.export_job(job_id)
    options = ExportOptions(**json.loads(options_json))
    items = library.export_items(job_id)
    waiting = [item for item in items if item.state == TO_DO]
    for item in waiting:
        if volumes.resolve(item.volume_key, item.path, mounts) is None:
            raise NotConnected(item.path)
    total = len(items)
    done = total - len(waiting)
    library.update_job(job_id, state=dbm.RUNNING, phase=EXPORTING, done=done, total=total)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as error:
        message = f"Cannot write to {folder}: {error.strerror or error}"
        library.add_failures(job_id, [(folder, message)])
        job.end(dbm.FAILED_JOB, message)
        return dbm.FAILED_JOB
    failed = sum(1 for item in items if item.state == NOT_EXPORTED)
    for item in waiting:
        if should_stop():
            job.end(dbm.CANCELLED, "Cancelled")
            return dbm.CANCELLED
        source = volumes.resolve(item.volume_key, item.path, mounts)
        try:
            _export_item(library, item, source, options, replace, should_stop, render)
        except _export.ExportCancelled:
            job.end(dbm.CANCELLED, "Cancelled")
            return dbm.CANCELLED
        except _Failed as error:
            library.set_export_item(item.id, NOT_EXPORTED, error.message)
            library.add_failures(job_id, [(error.path, error.message)])
            failed += 1
        else:
            library.set_export_item(item.id, EXPORTED)
        done += 1
        job.progress(EXPORTING, done, total, changed=True)
    job.progress(EXPORTING, done, total, force=True)
    job.end(dbm.DONE, _summary(total - failed, failed))
    return dbm.DONE


class _Failed(Exception):
    def __init__(self, path, message):
        super().__init__(message)
        self.path, self.message = path, message


def _export_item(library, item, source, options, replace, should_stop, render):
    stored = library.edit(item.photo_id, item.copy)
    try:
        params = _params.from_json(stored) if stored else _params.Params()
    except _params.NewerParams as error:
        raise _Failed(source, str(error)) from error
    try:
        render(source, params, item.destination, options, replace, should_stop)
    except _export.ExportExists as error:
        raise _Failed(error.path, TAKEN) from error
    except PhotoError as error:
        _gone_or(source, error)
    except OSError as error:
        _gone_or(source, PhotoError(error.filename or source, error.strerror or str(error)))


def _gone_or(source, error):
    """The source gone since the job began is a drive unplugged: the job waits. Anything
    else is the file's own failure, named."""
    if not os.path.exists(source):
        raise NotConnected(source) from error
    raise _Failed(error.path, error.message) from error


def _summary(exported, failed):
    text = f"Exported {exported} file{'' if exported == 1 else 's'}"
    if failed:
        text += f", {failed} could not be exported"
    return text
