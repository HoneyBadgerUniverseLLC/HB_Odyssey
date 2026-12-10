# Progress

Work log for the public-edition kickoff (`.github/prompts/hb00-public-kickoff.prompt.md`).
Local development only: no pushes, releases, hardware access or ROM downloads.

## 2026-12-07 — environment, launcher, tests

Host: macOS 27.3 (Darwin arm64), Apple clang 21.0.0, Python 3.13.7, GNU make,
zlib and libslirp present, SDL3 absent.

### Commands and results

| Command | Result |
| --- | --- |
| `git ls-files` + read of every tracked file | 28 tracked files audited; see [docs/AUDIT.md](docs/AUDIT.md) |
| `cd tools/romdump620 && make host_test && ./host_test` | `PASS (0 failures, 256 map calls last run)` |
| `python3 tools/romdump620/verify_dump.py --selftest` | `selftest: PASS` |
| `python3 emulator/hb620lx.py setup --offline /tmp/sh3emu-pin.tar.gz` | tarball SHA-256 and 293-file tree digest match `pins.json`; `upstream/headless` built |
| `python3 emulator/hb620lx.py setup` (second run) | `upstream already at f9c35750d57b`; rebuild only |
| `python3 emulator/hb620lx.py check /tmp/nk-hp620lx-synthetic.bin` | `structure: OK`, `identity: HP 620LX`, exit 0 |
| `python3 emulator/hb620lx.py check /tmp/whole16.bin` | `structure: OK`; all four chip halves `differs` (advisory), exit 0 |
| `python3 emulator/hb620lx.py run /tmp/nk-hp620lx-synthetic.bin --headless --seconds=2 --card /tmp/card-synthetic.img --png=/tmp/shot.png` | emulator ran; screenshot written; input card SHA-256 unchanged and mode still `0444`; copy discarded |
| `python3 -m unittest discover -s tests -v` | `Ran 38 tests ... OK` |

### What changed

- `tools/romdump620/verify_dump.py`: added `check_bytes()`, `check_file()` and
  `chip_hashes()`; `verify_bytes()` now derives its report from them. Existing
  output and `--selftest` are unchanged. Structure, identity and advisory chip
  hashes are now separable.
- `emulator/pins.json`, `emulator/setup.sh`, `emulator/hb620lx.py`: pinned fetch
  with tarball and tree digests, safe extraction, headless/GUI build, ROM
  check/run launcher, disposable card copies.
- `tests/test_hb620lx.py`: 38 cases across ROM diagnostics, advisory chips,
  argument construction, card isolation, exit codes and pin integrity.
- `emulator/README.md`, `tests/README.md`, `docs/AUDIT.md`: installation, usage,
  limitations, troubleshooting, provenance and open licensing questions.
- `README.md`, `docs/ROADMAP.md`, `THIRD_PARTY_NOTICES.md`: status updated.

### Evidence notes

- The synthetic ROM (4 MiB, header at 0, `hpvga.dll` at `0x1000`) is accepted
  by the validator and by `upstream/headless`; the emulated CPU then runs off
  the end of the fixture and prints a register dump. That is expected and is
  not a boot.
- The read-only card test relies on sh3-emu opening card images `r+b`: the fake
  emulator writes into the copy it receives, and the launcher still reports the
  original unchanged and exits 0.

### Blockers

- No real 620LX ROM, so no CE boot, NetBSD boot or hardware claim is possible.
- SDL3 is not installed, so only the headless build was exercised; `--gui`
  setup is implemented but untested here.
- Windows (MSYS2) support is written from upstream's instructions and untested.
- Second 8 MiB flash bank layout and user-mode `VirtualCopy(PAGE_PHYSICAL)`
  remain unverified on hardware.

### Next steps

1. Owner review of [docs/AUDIT.md](docs/AUDIT.md), then decide the project
   licence (currently "MIT proposed, not approved").
2. Build and exercise the windowed emulator on a host with SDL3.
3. Run the extractor's `make test` (needs SH3 ELF GCC and PE binutils) to
   re-confirm the PE path on this tree.
4. With an owner-supplied authorised dump: run `hb620lx.py check` (chip halves
   are compared automatically on a full 16 MiB image), then cold boot in
   sh3-emu and record what actually happens.
5. Keep NetBSD/hpcsh boot and physical hardware as separate milestones.

## Project boundary

Physical Jornada qualification is tracked in [HB Wayfarer](https://github.com/HoneyBadgerUniverseLLC/HB_Wayfarer). Emulator guest boot and ROM extraction remain unverified.
