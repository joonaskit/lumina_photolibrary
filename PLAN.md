# Lumina plan

A self-hosted desktop photo library with semantic search and a small non-destructive editor, for large libraries (1 TB+) including Canon `.CR3` RAW files. Everything runs locally; nothing is uploaded.

This is the source of truth for design, current decisions and what comes next. Update it when a decision changes. How each feature was built (measurements, rationale, what was left open) is in [docs/history.md](docs/history.md); it is a record, not kept in step with the code.

## Decisions

| Area | Decision |
|---|---|
| Form | Desktop app, one Python process (plus worker processes). No HTTP server. |
| UI | PySide6, Qt Widgets (same as `../filehouse`). |
| Language | Python 3.12+. No Rust or custom GPU code for now. |
| Metadata and edits | SQLite. No PostgreSQL. |
| Vectors | No vector store: float16 blobs in the library database, searched by numpy in memory (decided in Phase 4 by benchmark). No server. |
| RAW | `rawpy` (LibRaw): embedded JPEG for indexing, full linear decode for editing. |
| EXIF | `exiftool`, long-running `-stay_open` process. |
| Embeddings | SigLIP 2 (`google/siglip2-base-patch16-224`, multilingual, Apache 2.0), fp16 ONNX through ONNX Runtime on the CPU. Weights downloaded once, with consent, not bundled. |
| Editing | Non-destructive: edit parameters in SQLite, rendered from the original. |
| Layout and tooling | Same as filehouse: `src/` layout, setuptools, ruff, pytest, pytest-qt offscreen, layer-rules test. |
| Layer rules | `ui/` shares a small domain model with `core/` and imports it directly: the edit (`core/edit/params.py`), the library's records and constants (`core/dbtypes.py`), keyword paths, smart collections' queries, export options and the errors the UI tells of. Those modules are plain data, importing only the standard library and each other; the rest of `core/` is reached through `qt_models/`. Decided over translating to view types in `qt_models/`, which would duplicate the edit for no gain (#109). |
| PySide6 source | PyPI `PySide6-Essentials` in a plain venv (Widgets without WebEngine). Tested on Python 3.14 with PySide6 6.12, rawpy 0.27.1 (LibRaw 0.22.1). |
| Theme | Same as filehouse: `integration/theme.py` reads Quickshell Island's `theme.json` over the same built-in defaults, `integration/style.py` maps it to the palette, font and a shapes-only stylesheet, `integration/theme_watcher.py` follows changes live. The two apps look alike with the shell running or not. The scheme, accent and corners can be chosen by hand instead (`integration/appearance.py`; [docs/history.md](docs/history.md), *Appearance chosen by hand*). |
| Jobs outside the window | Shown in the Quickshell Island while they run, with Cancel, through its activities API (`integration/island.py`, a port of filehouse's client to QtDBus), and a desktop notification when one fails or a long one ends while Lumina is not the active app (`integration/notifications.py`, sent with `gdbus call`: PySide6 cannot send `Notify`'s unsigned arguments). `ui/job_reports.py` decides what each job's status looks like there and when it is worth telling; a job reaches the island after 3 s, so the watcher's rescans stay in the status bar. Each can be turned off in the settings (General, Desktop), at once. Chosen over the taskbar's `com.canonical.Unity.LauncherEntry` progress, which the shell's dock does not show; that can still be added for plain Plasma (#86). The status bar tells every job as before, with the time left for scans, indexing, imports and exports (`jobs.Estimate`). |
| File dialogs | The desktop's, through the file chooser portal (`QT_QPA_PLATFORMTHEME=xdgdesktopportal`, set at start unless the user chose a theme): PyPI's Qt cannot load Plasma's dialogs and would draw its own. Whatever serves the portal (Plasma, or filehouse) gives the dialog, with its places and devices. |
| Worker processes | `concurrent.futures.ProcessPoolExecutor` with the `forkserver` context (not `fork`: Qt's threads). The forkserver re-imports the main module, so every entry point has an `if __name__ == "__main__"` guard. |
| Scheduling | One scheduler (`qt_models/workers.py`) runs all work on lanes, declared in one place: a lane is a pool of processes or threads for one kind of work (decoding, the Develop process, the embed and query processes, merges, the window's short reads, searches, a thread per kind of job and per chore). A lane takes requests by priority (`NOW` the photo looked at, `SOON` what is in view, `LATER` exports and profile fitting), then in order, and a request still waiting can be cancelled. When a worker dies, the requests in flight with it run again one at a time before anything else, so only the one to blame fails. Work is stopped with one `Token` type (a job's has the app's quitting as its parent), and work that runs once at a time and again if asked meanwhile uses `Coalescing`. Scans, indexing, imports, merges and exports are run by one `JobRunner` (`qt_models/jobs.py`) from the `jobs` table, reporting one `JobStatus`; each service only describes its jobs (#110). |

## Open decisions

- **Platforms.** Linux first (Fedora/KDE). On Arch and CachyOS a pacman package (`packaging/PKGBUILD`) runs on the distribution's Python, Qt (`pyside6`) and libraries instead of a venv from PyPI, with `python-rawpy` and `python-tokenizers` from the AUR. Windows and macOS only if the app is distributed, which also brings signing and installers (#37, #38).
- **Sidecar conflicts.** When both the library and a sidecar changed since they last agreed, the newer whole state wins, compared by wall clock, so a machine whose clock is ahead wins (#103). The edits it replaces are kept as virtual copies, and a sidecar with a damaged or newer edit is refused, named. A per-group time, or a change counter with a machine id, would merge instead of replacing.
- **Deleting rejected photos.** Allowed or not, given that originals are read-only (#88).

## Architecture

```
ui/  →  qt_models/  →  core/
          integration/ (theme, desktop hand-off, island, notifications)
```

- `core/` imports no Qt. Plain Python, numpy, rawpy, sqlite3, onnxruntime. Reports through callbacks.
- `qt_models/` is the only place that runs core work on threads or processes and turns callbacks into queued Qt signals.
- `ui/` never touches the DB, rawpy or exiftool directly. From `core/` it imports only the domain model: `edit/params.py`, `dbtypes.py`, `keywords.py`, `smart.py`, `edit/export_options.py` and `errors.py`.
- `tests/test_layers.py` enforces the import rules, and that the domain model imports only the standard library and itself.

A new grid filter follows the edit-state filter through every layer: its combo in `ui/filters.py`, the signal wired in `ui/main_window.py`, `set_edit_filter` in `ui/controllers/browser.py` and `qt_models/library_model.py`, and the smart collection's `edit` in `core/smart.py` and `ui/controllers/collecting.py` (where the filters make a query and where a saved query sets the filters). Undo (`LibraryModel.undo_flags`) covers flags, ratings and keywords only; stack operations are not undoable.

`core/` modules (the main ones):

- `raw.py`: `load_preview(path)` (embedded JPEG, EXIF orientation applied; falls back to `postprocess(half_size=True)` when there is no JPEG) and `load_linear(path)` (16-bit linear, for editing).
- `metadata.py`: batched exiftool wrapper: capture time, GPS, camera, lens, orientation.
- `fingerprint.py`: content id (size plus the first and last 64 KiB), the same for a moved or renamed file.
- `thumbs.py`: WebP thumbnails, cache keyed by content id, invalidated on edit.
- `db.py`: schema and migrations (photos, edits, keywords, jobs).
- `scanner.py`: the walk: photo files under a folder, unreadable folders reported.
- `volumes.py`: volume id and path from the filesystem root, from `/proc/self/mountinfo`.
- `library.py`: the scan job: incremental (mtime+size, content id on change), missing files and volumes marked, not deleted.
- `embed.py`: CLIP encoder, batching, text and image.
- `search.py`: text query, filters, ranking.
- `edit/params.py`: versioned edit parameters (JSON) and migrations.
- `edit/curves.py`: monotone spline (PCHIP) to 1D LUT.
- `edit/pipeline.py`: render(linear image, params, size) for proxy and full passes.
- `export.py`: JPEG/TIFF/PNG output with colour profile and resize.
- `hdr.py`: HDR merge of brackets (#27), with `linear_tiff.py` for its float TIFF.
- `panorama.py`: panoramas (#28); `derived.py`, what it and `hdr.py` share.

## RAW and CR3

- LibRaw reads CR3 since 0.20. Newer bodies (R5 II, R1) need a recent LibRaw: pin a recent `rawpy` and check the bundled LibRaw version.
- `extract_thumb()` may return a JPEG or a bitmap. Check `thumb.format`; fall back to a half-size decode.
- CR3 has a full-size preview JPEG (`PRVW`) and a small one (`THMB`). Use the larger one for indexing.
- C-RAW and HEIF previews on newer bodies: test with real files from the bodies the user owns.
- rawpy does not expose EXIF. Orientation comes from the EXIF tag or `raw.sizes.flip`.
- Canon lens corrections and picture-style profiles are not in LibRaw. Lens corrections come from lensfun's data (#55, see *Lens corrections* in [docs/history.md](docs/history.md)); the camera's look from camera profiles (DCP) or Lumina's own, or one fitted from the camera's JPEGs (#56, see *Camera profiles* in the same).
- Originals are never written to.

## Editing

Scope (first version): exposure, white balance, **Basic tone (contrast, highlights, shadows, whites, blacks)**, **vibrance and saturation**, **HSL (eight bands) and colour grading**, **texture, clarity and dehaze**, **sharpening and noise reduction**, **vignette and grain**, **tone curve (RGB and per channel)**, **matte look**, crop/rotate, export. Out of scope for now: spot removal and healing (#141), AI masks. Local masks are designed below (#60). (Lens corrections came later, #55.)

Model:

- An edit is a small JSON parameter set with a schema version, stored per photo. Rendered image = `render(original, params)`.
- Undo/redo is a stack of parameter states. Presets are saved parameter subsets. Virtual copies are extra edit rows.
- Sidecar XMP export uses our own namespace, no Adobe `crs:` compatibility promise.

Pipeline:

- Decode once to linear 16-bit with rawpy (`output_bps=16`, `gamma=(1,1)`, `no_auto_bright=True`), cache it. Work in linear float32, convert to display space last.
- Order: white balance → exposure → curves/matte → colour → geometry → output transform.
- Curves are 1D LUTs built from monotone splines, applied with `np.take` or `np.interp`.
- Matte look = raised black point, optionally lowered white point, optional shadow desaturation, expressed as part of the curve so it stays one editable thing.
- Proxy render (~2 MP) while a control moves, debounced, on a worker thread, cancelled when a newer request arrives. Full-resolution render on release and at 100% zoom.
- Memory: a 45 MP linear float32 image is about 540 MB. Keep full-resolution renders tiled or 16-bit and the proxy in float32.
- If NumPy is too slow: `QOpenGLWidget` with a GLSL shader (curve as a 1D texture), still inside PySide6.

**Local adjustments (#60), design.** Phase 1 is built (linear and radial masks with the v1 adjustments; see *Local adjustments, phase 1* in [docs/history.md](docs/history.md)); the rest is built in the phases below, each a working feature.

- **What a mask is.** A `Mask` in `Params.masks` (schema 12, the migration adds an empty tuple): a kind (`linear`, `radial`, `brush`), its shape, `invert`, `feather`, `enabled`, a name, and its own `Local` adjustments. Shapes are in the cropped, straightened image's coordinates, as fractions of its width and height (a radius or brush size as a fraction of the long side), so the proxy and the full render agree. The cost: a changed crop moves the masks over the content. Accepted, as #60 asks; to be seen when it is used. Brush strokes are polylines of such points with a size, feather, flow and erase flag, not bitmaps; a stroke is simplified when it is released, and a mask has a cap on its points. A cap on masks per edit too (16).
- **Where in the pipeline.** After geometry, tone, colour, HSL and grading, before the steps that look at neighbours (`_adjust`, in the first pass: the same rows, still 16-bit sRGB between passes). Each mask in list order computes `out += w * (adjusted(out) - out)`, `w` being its weight in [0, 1]; overlapping masks compose. Weights are computed per chunk of `colour.ROWS` rows from the chunk's position (`first` in `_adjust`), never as a full plane, so the 45 MP memory rule holds and `render(region=...)` gives the same pixels as the whole. A mask with every adjustment at zero, or disabled, costs nothing and is left out of the `Plan`.
- **Adjustments in v1** reuse what exists, on the rows of one mask: exposure, temperature and tint as linear gains (`channel_gains`, through the encode and decode tables), contrast, highlights, shadows, whites and blacks as a per-mask LUT from `basic.points` (no new curve code), vibrance and saturation through `colour.adjust_rows`. Texture, clarity, dehaze, sharpening and noise reduction look at neighbours: left for phase 4, as an amount map the existing steps take (the global result weighted by the mask), not a second render per mask.
- **Weights.** Linear: a signed distance along a line between two points, smoothstep over the feather. Radial: an ellipse (centre, two radii, angle), feather inside and out. Both are formulas, free at any resolution. Brush: stamps along the strokes, clipped to the chunk's rows, the strokes ordered with erasers taking away; it is the one that costs by area and by the number of points, so it is measured at the proxy size (2 MP) before anything is built on it. Range refinement (luminance, then colour) multiplies the weight by a function of the pixel's own value, read before the mask's adjustment.
- **Edit model.** Masks are part of the edit: undo, virtual copies, the sidecar and export need nothing new. They are left out of presets and of paste by default (they depend on the picture's content), and Reset and Auto leave them alone. A mask's adjustments change as one undo step per drag, like the other controls.
- **UI.** A Masks section in the Develop panel: a list (name, eye, delete), Add Linear / Radial / Brush, and the selected mask's sliders. On the photo: handles for the line and the ellipse, a brush cursor with its size and feather, and an overlay (the weight as a tint, toggled with `O`) drawn from the proxy's weights. The overlay and the handles are in the view's coordinates and use the palette, no literal colours. The tint is drawn with Qt gradients that follow the render's formulas (`ui/mask_frame.py`), not from the render's weights: `ui/` may not import `core/edit/masks.py`. A brush mask's tint will need the weights from the render, through `qt_models/`. Offscreen screenshots with a real photo before handing over.
- **Phases.** (1, done) Params and migration, the weights of linear and radial, the v1 adjustments, the Masks section with handles and overlay, tests. (2) Brush. (3) Range refinement. (4) The neighbour-looking steps, local. AI masks, if ever, produce a bitmap weight and are a different kind of mask.
- **Tests.** Params round trip and migration from 11; a mask at zero changes nothing; a gradient's weight at known points; the proxy and the full render agree within a tolerance; a `region` render equals the same part of the whole; masks overlapping compose in order; the layer test still holds (`Mask` and `Local` are plain data in `params.py`).
- **Risks.** The proxy's speed with many brush strokes; masks following the crop; the Develop panel getting long (the Masks section is collapsed until used).

Display colour management (monitor ICC) and output profiles (sRGB, Display P3, Adobe RGB) via `lcms2`/Pillow `ImageCms` in a later phase.

## Where it stands

Built, in the order it was built (details in [docs/history.md](docs/history.md)):

| Area | State |
|---|---|
| Library | Folders, scan job, volumes and unplugged drives, watcher, filters, grid, viewer, stacks, virtual copies, thumbs up/down, ratings, keywords, collections, XMP sidecars, database backups, import from card and camera. |
| Search | SigLIP 2 on the CPU, vectors in SQLite, text search, similar photos. |
| Develop | Exposure, white balance, Basic tone, colour, HSL, grading, curves, matte, presence, sharpening, noise reduction, vignette, grain, lens corrections, camera profiles (DCP, fitted, colour checker), perspective, crop, zoom, copy and paste, presets, export (JPEG, PNG, TIFF). |
| Merges | HDR (#27) and panoramas (#28), untested on many real shots. A merged photo has an HDR or PANO pill in the grid, after the stack's and the copies' badges, and says what it was made from in the viewer's status line (#133). |
| Camera | Tethered folder, USB tethering, live view with focus (#57 to #59). |
| Auto | Auto tone (Light section) and auto white balance (As Shot, Auto, Pick…) from the photo, #96: `core/edit/auto.py` measures a view of the photo without the controls it sets (`auto.analysis`, linear, two stops past white kept) and gives the values; each is one undoable step, done on the Develop worker. Tone: the median goes part of the way to middle grey, highlights bring back light past white, shadows and blacks set the ends, contrast opens a flat photo. White balance: grey world over unclipped pixels, narrowed to the nearest neutral, or the median around a click. A sunset is cooled by Auto, as with any grey world: As Shot undoes it. |
| Culling help | Sharpness (#89): a score per photo, "Pick Sharpest of Each Stack", "Reject the Rest…" and a Blurry filter. Eyes closed, the AF point and the sort by sharpness are left (below). |
| Jobs list | #132: `ui/job_list.py`. A button in the status bar (shown when more than one job runs, when one runs that has no widget of its own such as scoring, or when a job failed) opens a list of every job with its progress and Cancel. `JobReports.tell` feeds it with the JobStatus the island gets; a job is listed at once, a waiting one with its message, an ended one only when it has failures, until dismissed (in memory, not across a restart). Cancel is the service's: it stops the running job and drops those waiting. The scan, merge, import, export and search widgets stay as they are. |
| App | Settings, density, appearance, shortcut overlay and command palette (#76, #77), jobs in the island and notifications (#86). |

## Next

A code review (#113 and the issues it points to) found that the app grew in breadth faster than in depth. **Robustness comes before new features.** The order, with the reason for each step and where it stands:

1. **Data safety** (done on the `canary` branch, each with its fault test, #112):
   #99 atomic migrations; #102 an unplugged drive or card waits instead of failing photos for good; #101 a file that hangs exiftool is named, not the folder's scan; #100 a worker that dies fails only the file that did it; #104 the small fixes; #103 a sidecar conflict keeps the edits it replaces and a bad edit refuses the sidecar (the merge design waits for its open decision).
2. **A large library stays usable.** Done: #111 (ranges on the indexed time, schema 13, the watcher scans only the directories that changed), #105 (an edit saved updates its row; flags and ratings already did), and the 100,000-photo tests of #112 (`tests/ui/test_scale.py`). #106 (done): removing a folder, stacking bursts and finding RAW files run on threads, and the unfinished jobs are one query. The window's writes (flags, ratings, keywords, collections, edits, copies, pasted settings, stacks, presets) run on one writer thread (`_Writer` in `qt_models/library.py`) in the order queued and report through signals; one that gives something back (a copy's number, a collection's id, a paste's result, the keywords made) gives it to an `on_done` callback, and a refusal (a collection's name taken) to `on_error`. Reads of what they change call `settle()` first, and the grid's query settles on its own thread. Adding keywords the library has already changes the grid's rows at once; only new keywords wait for the writer to make them. A camera session is written on the writer thread too, with its collection in one transaction; the session is running meanwhile and its process starts once it is written. `Library.photos()` gives when each edit was saved (`PhotoRow.edited`), not its JSON: a thumbnail reads the edit when it is to be made. Measured at 200,000 photos (a third edited): the query takes 0.8 s on its thread, 0.56 s of it in SQLite (which lets go of the GIL) and 0.2 s building the rows, and 91 MB (194 MB with the JSON); the window takes the rows in in 0.18 s. A process would send the rows back pickled, to be read on the window's thread, so the query stays on a thread. Scans and Find Similar stay on threads too: measured, they hold up the window's thread 1.5 ms and 11 ms at most. A search ranks with numpy, whose sort lets go of the GIL (8 ms instead of 26 ms at 200,000 photos).
3. **Export as a job (#107)**, done: "Export Selected…" in the grid and Export in the Develop view queue a job (schema 14), one row a file, resumable, cancellable between files, never over an existing file unless Replace, every failure naming its file. The Develop view's export is a job of one file with the name chosen, rendered in the Develop process from the decode held there (another process decodes it only when the photo was closed meanwhile). Presets, names and watermarks (#97) come next on this base.
4. **Structure**, once the above has shown what is needed: #108 (done: every write goes through `Library.transaction()`, which nests with savepoints, and `volume_id()` no longer commits on its own; `Library` is made of one class per area in `core/stores/`, records in `core/dbtypes.py`; `photo()`, `photo_rows()` and `photos_near()` give `Photo` records, `presets()` `Preset`, `choices()` `Choices`; `MainWindow` builds the widgets and actions and connects them to a controller per page and per feature in `ui/controllers/`, which are handed the widgets and services they use and share the `Navigator` (page, photo looked at, photos chosen) instead of the window's `self`; shared constants in `ui/window_common.py`), #109 (done: the shared domain model above; `qt_models/` no longer re-exports core's names, only its services' own options and the few core functions the UI calls), #110 (done: one scheduler with lanes and priorities, the retry from #100 built in, and the job runner shared by scan, indexing, import, merge and export; see *Scheduling* above).
5. **The backlog** (#76 to #98, #60, #62, #49), chosen by what the author needs while using the app. Cheap and visible first: #79 sort, #80 counts, #95 colour labels, #81 clipping warnings, #82 type a value and reset; #96 auto tone and white balance, #81 clipping warnings, #82 type a value and reset and #83 history and snapshots are done (below).

New features that touch the database, jobs or export wait for step 4 where they can.

**Badges on thin photos and merged photos (#135, #133).** A panorama's thumbnail is a thin strip and a portrait photo a narrow one, too small for the flag, stars and warning, which were skipped; a first fix that moved the badges only when a photo was too thin did not hold (the style sizes a cell's decoration to the photo, so there was no cell to move them to, and the name sat under the photo, wherever that was). Now every cell has the same layout: `_CellDelegate.initStyleOption` gives the style the photo centred on a transparent square the size of the grid's icons (kept by cache key), so the name, the stars, the flag and the other badges are in the same place whatever the photo's shape, and the badges' corners are the square's (`badge_rect`; `photo_rect` is where the photo is within it, for the stack cue). The merge's kind comes with the grid's rows (`PhotoRow.derived`, a subquery on the `derived (volume_id, path)` index, the newest if a name was made twice), not a query a cell. The pill says "HDR" or "PANO" and not the panorama's projection; the status line says "HDR merge of 3 photos" or "Panorama of 5 photos" (`Library.derived_of`). A "Merges" filter is left for later.

**Sharpness (#89), what was decided.** `core/sharpness.py` scores a photo as the variance of the Laplacian of its indexing preview, scaled to 1024 px on the long side and lightly blurred against grain, in the most detailed tile of a 4 x 4 grid (so a sharp subject against a soft background scores as sharp as it is). The score says nothing across scenes, so it is only compared within a stack. Stored by content id in the `sharpness` table (schema 15; no row = not scored, NULL score = could not be read, with the reason). `core/focus.py` is the resumable job (the same shape as indexing for search), run by `SharpnessService` after the start, every scan and when a drive comes, on its own thread and in its own low-priority process lane; the grid reads the scores again when it ends. It is told in the island and in a notification when it runs long (`describe_scoring`, with Cancel), not in a status bar widget of its own: the jobs button (below) says so. Pick Sharpest puts the sharpest on top (`Library.pick_best`, via `set_stack_top`); within 5 % of the best a thumbs up, then stars, then the first taken decide; a stack with a photo not scored is left as it is and counted. Reject the Rest asks first and sets only the thumbs-down flag (undoable like any flag), never deleting or moving a file (#88). The Blurry filter shows photos under half the best score of their stack and lists them flat, whatever the stack's top is; photos outside a stack never match. Left for later: eyes closed (a face model, to be shared with #94), the AF point from the maker notes, a sort by sharpness (a key for #79) and showing the score (#78). Picking the top is not an undo step, as setting a stack's top by hand is not.

**Events and On This Day (#92), what was decided.** An event is a run of photos with no gap of 6 hours or more (fixed, no setting), computed by a pure function in `core/events.py` from the sorted times and never stored, so there is no manual rename, merge or split. The time is the local wall-clock `COALESCE(captured, file_time)`; `captured_offset` is ignored, so a flight across time zones can shift a photo by hours. Photos with no time are in no event. A stack, and an HDR or panorama merge, counts once at its top photo's time. Events are computed over the whole library, and a folder or filter only decides which photos show. Named by date range in the user's locale ("4–9 Mar 2026"); the place comes with #90. The sidebar gets an Events section, a node per year (newest first, the current year expanded) with the events of 10 photos or more; an event filters the grid by a time range on `Filter`. "On This Day" is a sidebar entry (local clock, earlier years only, newest first, 29 Feb only on 29 Feb, hidden when empty), queried as one range per year so the time index is used; the empty search is unchanged. Events are computed on a worker thread at the start and after a scan, import, time edit or stack change. The sidebar's Events section is a tree of year rows (opened by an arrow in their text, the current year open at first) over the events, indented by spaces as the keywords are: the style paints a branch in the highlight colour behind a chosen row, so the tree draws none. `LibraryService.refresh_events` runs on the IO lane, coalesced, after `photos_changed` and at the start, and `events_changed` gives the events of 10 photos or more and the days. Headers in the grid when sorted by time are #138, after #79.

**Clipping warnings in Develop (#81), what was decided.** A histogram of what is shown sits at the top of the Develop panel, above Show Original (`ui/histogram.py`, the same widget as over the live view's frame). Its top corners are triangles, the shadows' at the left and the highlights' at the right, lit in the colours that clip there (added: red and green show yellow, all three white) once 0.2 % of the pixels of a colour are at that end, the live view's threshold. `J`, the Show Clipping action, or a click on either triangle paints the warning on the photo: red where a colour is at 255, blue where all three are at 0 (`core/edit/clipping.py`, which the live view's overlay uses too). It is painted into the render by the worker (`render(..., warn)` and `render_region`), not drawn over it, so the zoomed parts and the proxy have it with nothing to line up; the histogram is taken before it is painted. It costs two comparisons a pixel, so it stays on while a control moves. It is a view setting of the session, kept from photo to photo and not saved.

**Typing a value, a section's Reset, its mark (#82), what was decided.** A click on a slider's value puts a field in its place (`ValueSlider.start_typing`): Enter or clicking away sets what was typed, Escape leaves the value, and the value is clamped to the range and rounded to the slider's step; it is one commit, and none when it is the same. The first number in the text is read, so "+0.70 EV" and a decimal comma work. Shift held while dragging moves the handle a tenth as fast (`controls.FINE`), from where the pointer was when Shift was pressed, so it never jumps; Shift, not Alt, because Alt with a drag moves the window on many Linux desktops. Each section that sets the edit has its fields in `SECTION_FIELDS` (`ui/develop_view.py`): while any differs from where a new edit of the photo starts (`DevelopSession.baseline()`, which for a RAW file has its lens corrections and camera profile), the heading is marked with a dot, folded or not, and a Reset link at the heading's right end puts those fields back as one undo step (`reset_fields`). Crop & Rotate's Reset takes the whole geometry back (turns, flips, perspective, straightening, crop); its Reset Crop and the curve's Reset Curve stay. The masks are marked but have no Reset there: each has its own delete, and the panel's Reset leaves them alone.

**History list and snapshots (#83), what was decided.** The History section lists the undo stack, newest at the top: the edit as it was opened ("Opened"), each step, and the steps Redo brings back (in italics, in the placeholder colour). A click on a step is that many undos or redos (`DevelopSession.go_to`), so Redo still works; a new change drops what came after, as after an undo. The history is the session's, as the undo stack is: it starts again when a photo is opened. A step is named by comparing the edit before and after it (`core/edit/history.py`), not by whoever made the change, so every way an edit changes is named alike: one value changed gives its name and value ("Exposure +0.70", "Contrast +20"), more in one or two groups the groups ("Light", "Light, Matte"; exposure counts as Light), more than that "Several changes"; the crop, curves, masks, profile, rotation and perspective are named only as a whole. Snapshots are named states of an edit kept in their own table (`snapshots`, schema 16), by photo and copy as the edits are, not inside the edit: a Reset, undo, a paste or the sidecar's edit leave them as they are, and making one is not an undo step. Applying one is a commit (one undo step); its parameters are read as any stored edit is, with the migrations of their version. A virtual copy removed takes its snapshots with it (`delete_copy`), so a new copy given the same number starts with none; going back to no edit at all keeps them. They are not written to sidecars. The Snapshots section has New… (a name, "Snapshot N" offered), Apply (or a double-click) and Delete (asked first).

**A narrow window (#143).** The window's minimum width is its widest page's, and a long row of controls made it 1657 px, so a tiling compositor could not give it half a screen. The filters above the grid and the live view's controls are in a `FlowLayout` (`ui/flow_layout.py`) that wraps onto another row instead: a widget keeps its size hint's width, trailing widgets (Clear and Save…, the live view's overlays) sit at the right end of their row, and a separator at a row's start or end is left out. Its minimum width is the widest widget's, and its height follows the width. A row of controls that can grow (a combo of the library's values, a list of buttons) goes in one. `tests/ui/test_narrow_window.py` keeps the window's minimum under `HALF_A_SCREEN` (900 px), with the camera bar too.

## Risks

- Python render speed on 24–45 MP images: mitigated by proxy rendering and cached stages, GPU shader as fallback.
- First index of 1 TB takes hours: the job queue must be resumable and throttled.
- rawpy/LibRaw lagging behind new Canon bodies.
- Wheels (`rawpy`, `onnxruntime`) for the chosen Python version.
- Model size and licence if the app is ever distributed.

## Safety rules

- Never write to, rename or delete original photos.
- Edits and metadata live in the Lumina database (and optional sidecars), never in the originals.
- A missing file or volume marks the record unavailable. It never deletes the record or its edits.
- Export never overwrites an existing file unless the user chose Replace.
