# romdump620

Read-only HP 620LX flash extractor for Windows CE 2.x on SH3.

It runs on the 620LX, maps the 16 MB flash window at physical 0 read-only, and
writes:

- `\Storage Card\nk-hp620lx.bin` — the raw dump
- `\Storage Card\nk-hp620lx.txt` — size, CRC32, and the ROM-header result
  (UTF-16LE; CE Notepad displays it)

It never writes to flash, never opens the case, never overwrites an existing
file, and asks for confirmation before creating the dump.  Use a disposable
FAT-formatted CompactFlash card, not the NetBSD card.

## Why this works

NetBSD's `hpcboot` for SH3 is a CE 2.0 application that maps physical memory
with `VirtualAlloc` + `VirtualCopy(..., PAGE_PHYSICAL)` and uses `SetKMode`
for privileged accesses.  It is the reference for this utility:

- `usr/src/sys/arch/hpc/stand/hpcboot/memory.cpp`, `mapPhysicalPage()`
- `usr/src/sys/arch/hpc/stand/hpcboot/sh3/sh_mmu.cpp`
- bundled SH3 CE binary: `sys/arch/hpc/stand/binary/SH3/hpcboot200.exe.uue`

On the 620LX the flash is at physical 0 in a 16 MB window.  The CE ROM is about
10 MB; the rest of the window reads as `0xFF`.  The ROM header at physical 0
has its load address in KSEG0 (`0x80000000`) and its `physlast` covers the ROM.

Windows CE 6 and later reject user-mode `VirtualCopy(PAGE_PHYSICAL)`.  CE 2.x is
the target here.

## Safety

- `romdump.c` only calls the mapper with read-only requests; the platform layer
  maps with `PAGE_READONLY | PAGE_NOCACHE | PAGE_PHYSICAL`.
- There is no flash-write or erase path in the utility.
- Output is opened with `CREATE_NEW`; an existing dump is never replaced.
- If the card contains `hpcboot.exe`, `netbsd` or `netbsd.gen`, it warns that this looks like the
  NetBSD boot card and asks again before writing.
- On any map/write/close failure the partial dump is deleted.
- The NetBSD partition is not visible through CE's file API, but adding a 16 MB
  file to the FAT partition still changes that card.  Use a separate, disposable
  FAT card with room for the EXE, the report and 16 MB, and run on AC power.

## Build

Requirements:

- Python 3
- SH3 little-endian GCC (the NetBSD tree provides
  `tools/bin/shle--netbsdelf-gcc`, version 10.5 here)
- binutils configured for `--target=sh-unknown-pe` (the `pei-shl` BFD target)

binutils 2.34 from the NetBSD `gnusrc.tgz` has `bfd/pei-sh.c` and
`ld/emulparams/shpe.sh`.  Configure a host build:

```sh
sh ../configure --target=sh-unknown-pe --disable-nls --disable-werror \
    --disable-gdb --disable-gdbserver --disable-sim --disable-readline \
    --disable-libdecnumber --disable-gprof
make -j8 all-binutils all-gas all-ld
```

On macOS with current SDK headers, older zlib in the binutils tree needs its
`fdopen` macro disabled in `zlib/zutil.h`; otherwise `zutil.c` fails to compile.

Then:

```sh
make SHCC=$HOME/netbsd-dev/tools/bin/shle--netbsdelf-gcc \
     AS=/path/to/sh-unknown-pe-as LD=/path/to/sh-unknown-pe-ld
```

This produces `romdump620.exe`: PE32 GUI, machine `0x1a2` (SH3), image base
`0x10000`, subsystem version 2.0, importing only `COREDLL.dll`.

`elf2peasm.py` rewrites the ELF-only directives that GCC emits (`.cfi_*`,
`.type`, `.size`, `.eh_frame`, section flags) into COFF/PE assembly.
`coredll_imports.S` is the import table; GNU `dlltool` has no SH machine support,
so it is written by hand.  `fix_imports.py` runs after the link: it turns the descriptor, lookup
table and initial address table into RVAs and drops the relocations on those fields.  (gas' SH
`.rva` relocation hits an internal error, so this is done on the linked PE.)  The emulator test
rejects a table that is still VA-based.

### Tests

Run it with the same cross-toolchain values as the build:

```sh
make test SHCC=$HOME/netbsd-dev/tools/bin/shle--netbsdelf-gcc \
     AS=/path/to/sh-unknown-pe-as LD=/path/to/sh-unknown-pe-ld
```

`make test` builds and runs:

- `host_test` — the core against a synthetic 16 MB flash, a fake mapper and an in-memory card.
- `pe_run` — the real `romdump620.exe` loaded at its image base on sh3-emu's SH3 CPU core, with
  the coredll IAT patched to SH3 TRAPA stubs. It dumps the synthetic flash, checks the bytes, CRC
  and header, and reads the final message.
- `verify_dump.py --selftest` — exact, padded, headerless and oversized images.

`pe_run` uses the pristine `../../upstream` sh3-emu checkout. That tree is
created by `./emulator/setup.sh` at the commit pinned in `emulator/pins.json`;
`make test` needs it first. The emulator test caught a real
import-thunk bug during development (it jumped to the IAT slot rather than the pointer stored
there); the thunk now dereferences twice before `jmp @r0`.

### Microsoft toolchain alternative

`romdump.c` is plain C with no libc.  The CE layer in `ce_main.c` declares only
coredll functions, so a Windows CE 2.0 SH3 C compiler with `coredll.lib` can
build the same sources without `crt0.S` or `coredll_imports.S`.

## Run

1. Format a separate CompactFlash card as FAT and copy `romdump620.exe` to it.
2. Insert it in the 620LX and run the EXE from Explorer.
3. Confirm the prompt.  It takes a few seconds to read and write 16 MB.
4. Copy `nk-hp620lx.bin` and `nk-hp620lx.txt` to the host.

If the card mounts as `Storage Card2`, rename the paths in `ce_main.c` or move
the dump afterwards.

## Validate on the host

`verify_dump.py` mirrors sh3-emu's `find_rom_header()` / `rom_header_at()`,
including the exact, normal and from-zero passes, and checks the 16 MB window
and the `hpvga.dll` marker:

```sh
python3 verify_dump.py nk-hp620lx.bin
```

It prints size, SHA256, CRC32, header offset, `load_pa`, `length`, modules and
whether sh3-emu will accept it.  `--selftest` checks the verifier against
synthetic exact/padded/junk images.

For a full 16 MiB dump, add `--mame620`:

```sh
python3 verify_dump.py nk-hp620lx.bin --mame620
```

This splits the linear image into MAME's four 4 MB chip halves (`u1`/`u2` for
the first 8 MB, `u3`/`u4` for the second) and compares CRC32/SHA1 with the
reference hashes in MAME's BSD-3-Clause `hp620lx.cpp`.  It uses hashes only and
does not fetch ROM files.  MAME's driver is a skeleton that maps only the first
8 MB, so if `u1`/`u2` match but `u3`/`u4` do not, the second bank layout (or a
bank-select step) needs investigation.

## HP 360LX dumper

sh3-emu's notes mention a 360LX dump made by `romdump`, but neither the
sh3-emu repository nor the NetBSD archives contain that tool.  The 360LX and
620LX are both SH3 / CE 2.0 with flash at physical 0; the 620LX has a 16 MB
window instead of 32 MB and an HD64461 companion chip that is irrelevant to a
flash read.  A 360LX dumper would need only a size/output change if its source
is available.  This utility is a clean-room implementation of the same
mechanism, so it does not depend on that tool.

## Limitations

- Not yet run on a physical 620LX; no CE runtime or ROM is available in this
  workspace.
- If the 620LX's CE build rejects user-mode `VirtualCopy(PAGE_PHYSICAL)`, the
  utility reports a map failure and deletes the partial file.  A kernel-mode
  driver built with Platform Builder would be the next step; that is not
  implemented.
- CE 2.11 is expected to behave like 2.0 for this API but is unverified.
- The output path is fixed to `\Storage Card`; adjust `ce_main.c` if needed.
