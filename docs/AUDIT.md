# Tree audit, provenance and open licensing questions

Work package 1 of the public kickoff. Scope: the tracked tree at
`4644c7f` plus the emulator environment added on top of it. Nothing here is
based on physical hardware, a real ROM or a guest boot.

## Method

- Every tracked file was listed with `git ls-files` and read or skimmed.
- Build and test inputs were inspected; nothing was executed against hardware.
- Upstream sources were fetched into the git-ignored `upstream/` directory and
  pinned by commit and content digest (see [emulator/pins.json](../emulator/pins.json)).
- Commands and results are recorded in [PROGRESS.md](../PROGRESS.md).

## Tracked inventory

| Area | Files | Origin |
| --- | --- | --- |
| Project policy and docs | `README.md`, `AGENTS.md`, `ROM_POLICY.md`, `THIRD_PARTY_NOTICES.md`, `docs/ROADMAP.md`, `PROGRESS.md`, `.github/prompts/*` | Independently authored |
| Extractor | `tools/romdump620/*` | Independently authored clean-room code; see below |
| Emulator environment | `emulator/pins.json`, `emulator/setup.sh`, `emulator/hb620lx.py`, `emulator/README.md` | Independently authored |
| Tests | `tests/test_hb620lx.py` | Independently authored |
| Placeholders | `examples/`, `netbsd/`, `roms/`, `toolchain/` READMEs | Independently authored |

No binaries, ROMs, disk images, logs or generated objects are tracked. The
root `.gitignore` also excludes `/upstream/`, `/build/`, `/roms/*`, `/images/`,
`/logs/`, `/app/`, plus `*.bin`, `*.img`, `*.rom`, `*.exe`, `*.o`, `*.state`.

## `tools/romdump620` provenance

- The extractor is a clean-room implementation of read-only flash acquisition.
  Its mechanism (map physical memory with `VirtualAlloc` + `VirtualCopy`,
  `SetKMode` for privileged access) follows the *documented behaviour* of
  NetBSD's `hpcboot`; no `hpcboot` code was copied.
- `verify_dump.py` mirrors the ROM-header rules in sh3-emu's
  `src/core/machine.c` (`find_rom_header` / `rom_header_at`). The rules were
  re-implemented in Python from the MIT-licensed upstream source; the mirror is
  stated in the module docstring and should be re-checked whenever the pin
  changes.
- The MAME reference values in `verify_dump.py` are CRC32/SHA1 constants from
  MAME's BSD-3-Clause `hp620lx.cpp`. They are factual checksums, not ROM data,
  and no MAME ROM is downloaded or stored.
- `elf2peasm.py`, `fix_imports.py`, `coredll_imports.S` and `crt0.S` are
  independently written. `pe_run.c` links the pinned upstream SH-3 core for a
  development-time test; that core is fetched, never vendored.

## Pinned upstream

| Field | Value |
| --- | --- |
| Repository | `Gadgetoid/sh3-emu` |
| Commit | `f9c35750d57b68c65bed8944481be23a9388eda3` (main, retrieved 2026-12-07) |
| Licence | MIT, `Copyright (c) 2026 Phil Howard` |
| Vendored third-party notices in upstream | `licences/MIT-CERF.txt` (MIT), `licences/Zlib-nanosvg.txt` (zlib), `src/vendor/stb_*`, `src/vendor/minimp3.h` |

The upstream tree is **not** redistributed by this repository. `setup.sh`
fetches it, verifies the tree digest, and leaves its `LICENSE` and `licences/`
in place under `upstream/`.

## External dependencies

| Dependency | Version used here | Licence | Bundled? |
| --- | --- | --- | --- |
| Python | 3.13.7 | PSF | No |
| Apple clang / host C compiler | 21.0.0 | Apache-2.0 with LLVM exceptions | No |
| GNU make | host | GPLv3 | No |
| zlib | host (`-lz`) | zlib | No |
| SDL3 | not installed | zlib | No |
| libslirp / glib | 4.9.1 / host | BSD-3-Clause / LGPL-2.1+ | No |
| libcurl | host | curl | No |
| NetBSD cross toolchain (`shle--netbsdelf-gcc` 10.5) | local `~/netbsd-dev` | GPL/binutils terms | No |
| binutils `--target=sh-unknown-pe` | not built here | GPLv3 | No |

The extractor's cross-build needs an SH3 ELF compiler and PE binutils. Both are
external tools; no toolchain binary is tracked.

## Validation versus qualification

The launcher reports three separate things (see
[emulator/README.md](../emulator/README.md)):

1. **Structure** — the image satisfies the emulator's ROM-header rules. This is
   the only pass/fail verdict.
2. **Identity** — `hpvga.dll` is present, which is how sh3-emu selects the
   620LX board.
3. **Advisory chip hashes** — CRC32/SHA1 of the four 4 MiB MAME chip halves.
   Mismatches are reported and never reject a structurally valid image.

Even a full match on all four chips is not hardware qualification: it shows the
bytes agree with a known dump, not that a physical 620LX boots or that the
CompactFlash path works.

## Unresolved licensing and ownership questions

These are recorded, not resolved. They block publication, not local work.

1. **Project licence.** MIT is proposed for independently authored code. The
   owner has not approved it, and the extractor's ownership/assignment history
   has not been audited. Do not add a `LICENSE` file or claim MIT until that
   review is complete.
2. **sh3-emu attribution.** If any upstream file is ever copied instead of
   fetched, its MIT notice and the bundled `licences/` must travel with it.
   The current design avoids the question by fetching at a pinned commit.
3. **NetBSD `hpcboot`.** The extractor cites it as a behavioural reference. No
   code was copied, but a reviewer should confirm no derived constants or
   structure layouts crossed over, and check file-specific NetBSD licences.
4. **MAME hashes.** The constants come from a BSD-3-Clause driver. Attribution
   wording in `THIRD_PARTY_NOTICES.md` may need to mention MAME explicitly if
   the hashes stay in a distributed file.
5. **GCC/binutils.** External GPL tools, not bundled. If the environment ever
   ships a prebuilt toolchain, GPL source-offer obligations apply.
6. **Firmware.** No HP or Microsoft firmware, ROM or proprietary application is
   tracked or fetched. Users supply their own under [ROM_POLICY.md](../ROM_POLICY.md).

## Remaining blockers

- No real 620LX, ROM or CE runtime is available here, so no boot, NetBSD or
  hardware claim can be made.
- The second 8 MiB flash bank layout is still unverified (MAME maps only the
  first bank); chip-half mismatches are the visible symptom.
- User-mode `VirtualCopy(PAGE_PHYSICAL)` support on the 620LX's CE build is
  unverified.
- The windowed build needs SDL3, which is not installed on this host.
