# Packaging

## Arch Linux and CachyOS

`PKGBUILD` builds the tag `v$pkgver` from GitHub into `lumina-photolibrary` (the name
`lumina` is taken in the AUR). It installs the module with Arch's Python packages, `lumina`
in `/usr/bin`, the desktop entry and the icon. Unlike `install.sh` there is no venv: Qt is
Arch's `pyside6`, which is fine because nothing from PyPI is in the same environment.

### Dependencies

Everything is in Arch's repositories except two, which are in the AUR:

| Package | Where |
| --- | --- |
| `pyside6`, `python-numpy`, `python-pillow`, `python-pillow-heif`, `python-opencv`, `perl-image-exiftool`, `lensfun` | extra |
| `python-onnxruntime` | extra, provided by `python-onnxruntime-cpu` (or `-cuda`, `-rocm`) |
| `python-tokenizers` | AUR on Arch; CachyOS's own repository |
| `python-rawpy` | AUR, built against Arch's `libraw` (0.22 reads CR3) |
| `python-gphoto2` (optional: tethering, importing from a camera) | extra |
| `rawtherapee` (optional: its DCP camera profiles) | extra |

makepkg does not build AUR packages, so build those two first:

```sh
paru -S --asdeps python-rawpy python-tokenizers     # or yay, or makepkg -si in each AUR clone
```

### Build and install

From this folder:

```sh
makepkg -si            # builds, runs check() (the whole test suite, ~5 min), installs
makepkg -si --nocheck  # without the tests
```

`check()` sets `LUMINA_REQUIRE_EXIFTOOL` and `LUMINA_REQUIRE_LENSFUN`, as CI does, so a
test that needs exiftool or lensfun fails instead of skipping.

To package unreleased changes, point `source` at your checkout for that build:
`source=("$pkgname::git+file://$PWD/..#branch=dev")`.

### A new version

Bump `pkgver` (and reset `pkgrel=1`) together with `pyproject.toml` and
`src/lumina/__init__.py`, and push the `v<version>` tag: the PKGBUILD builds the tag.
