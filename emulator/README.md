# emulator

A reproducible, cross-platform environment around pinned SH3-Emu ([sh3-emu])
sources. Nothing is vendored and no ROM is included: the pinned upstream tree
is fetched on demand, verified and built locally.

The launcher targets the HP 620LX on a user-supplied ROM. macOS on Apple
silicon is the first target; Linux and Windows (MSYS2 UCRT64) are supported by
the same scripts.

## What setup creates

| Path | What it is |
| --- | --- |
| `../upstream/` | The pinned sh3-emu tree (git-ignored), with a `.hb620lx-pin.json` marker |
| `../build/cache/` | Downloaded tarballs (git-ignored) |
| `../upstream/headless` | The headless emulator used for tests and scripts |
| `../upstream/sh3emu` | The windowed emulator, only with `--gui` |

`pins.json` records the repository, commit, tarball SHA-256 and tree SHA-256.
The **tree digest is authoritative**: it hashes the sorted relative paths and
contents of every extracted file, so a GitHub re-archive of the same commit
still verifies. A mismatching tree is refused; nothing from it is built.

## Requirements

| Platform | Install |
| --- | --- |
| macOS | `xcode-select --install`; `brew install sdl3 libslirp` for the windowed app |
| Debian/Ubuntu | `sudo apt install build-essential pkg-config zlib1g-dev`; add `libsdl3-dev libslirp-dev` for the windowed app |
| Windows | MSYS2 UCRT64: `pacman -S make mingw-w64-ucrt-x86_64-{gcc,pkgconf,zlib}`; add `sdl3` for the windowed app |

Python 3 (already used by the ROM validator) and `make` are required. The
headless build needs only a C compiler and zlib.

## Install

```sh
./emulator/setup.sh                 # fetch, verify, build the headless emulator
./emulator/setup.sh --gui           # also build the windowed app (needs SDL3)
./emulator/setup.sh --offline IMG   # use a local tarball, still verified
./emulator/setup.sh --force         # replace an existing ../upstream tree
```

Setup is idempotent: a second run with a matching marker only rebuilds.
`python3 emulator/hb620lx.py setup ...` is the same command.

## Check a ROM

```sh
python3 emulator/hb620lx.py check /path/to/nk-hp620lx.bin
```

The report separates three different things:

| Line | Meaning |
| --- | --- |
| `structure:` | Does the image satisfy sh3-emu's ROM-header rules (so the emulator will load it)? This is the only pass/fail verdict. |
| `identity:` | Does the image contain `hpvga.dll`, which is how sh3-emu recognises a 620LX? |
| `chips:` | CRC32/SHA1 of the four 4 MiB MAME chip halves compared with the reference hashes. **Advisory only.** |

Chip-half mismatches never reject a structurally valid image: they usually
mean a different flash layout, a partial dump or second-bank uncertainty.
Validation is also **not** hardware qualification; a passing image has been
checked against emulator rules, not against a physical 620LX.

## Run

```sh
python3 emulator/hb620lx.py run /path/to/nk-hp620lx.bin
python3 emulator/hb620lx.py run ROM --headless --seconds=36 --png=shot.png
python3 emulator/hb620lx.py run ROM --card /path/to/card.img
```

- Cold boot is the default. The windowed app gets `--fresh` unless you pass
  `--state=FILE` or `--no-fresh`.
- No card is inserted unless `--card` is given.
- The windowed app is used when it is built; otherwise the headless build runs.
  `--gui` and `--headless` force a choice.
- Any option the launcher does not know is passed to the emulator unchanged,
  for example `run ROM --tap=24:320:120:0.8` or `--net`.

## CompactFlash images

sh3-emu opens a card image read-write. The launcher therefore never gives it
your image:

1. It hashes the input image and copies it to a temporary directory.
2. It inserts only the copy.
3. It hashes the input again, reports the result and deletes the copy.

Changes made to the card during a run are discarded by design. Use sh3-emu
directly if you need a card that persists between runs. The ROM itself is only
ever read.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 2 | Usage error |
| 3 | ROM missing, unreadable or not a regular file |
| 4 | ROM failed structural checks (override with `--allow-invalid-rom`) |
| 5 | Emulator binary not found; run `setup.sh` |
| 6 | Card image problem, or the input image changed unexpectedly |
| 7 | Setup failure (download, integrity check, extraction or build) |

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `headless is not built in ...` | `./emulator/setup.sh` |
| `the windowed emulator needs SDL3` | Install SDL3, or use the headless build |
| `tree ... does not match pins.json` | The download is not the audited source; delete `build/cache/` and retry |
| `no Windows CE ROM header found` | The dump is wrong, truncated or not a CE image; re-check with `tools/romdump620/verify_dump.py` |
| `no hpvga.dll marker` | Not a 620LX image (or truncated); `--allow-missing-marker` accepts it anyway |
| `chips: u3 differs` | Advisory. MAME maps only the first 8 MiB; the second bank layout is still unverified |
| The synthetic ROM prints a register dump | Expected: a fixture has no code to run, so the emulated CPU falls off the end |

## Limitations

- No real ROM, CE boot, NetBSD boot or hardware qualification is claimed. The
  synthetic fixtures only exercise validation, argument handling and input
  safety.
- The windowed build needs SDL3, which is not installed by default.
- Windows support follows upstream MSYS2 UCRT64 instructions and has not been
  exercised here.
- NetBSD/hpcsh boot and physical hardware remain separate milestones; see
  [the roadmap](../docs/ROADMAP.md).

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The suite needs no ROM, no network and no built emulator; it generates fixtures
and uses a fake emulator that records its arguments.

[sh3-emu]: https://github.com/Gadgetoid/sh3-emu
