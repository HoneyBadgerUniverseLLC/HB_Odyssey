# Third-party notices and provenance review

- SH3-Emu (Gadgetoid): MIT, `Copyright (c) 2026 Phil Howard`. Pinned here at commit
  `f9c35750d57b68c65bed8944481be23a9388eda3` and fetched by `emulator/setup.sh`,
  not vendored; its `LICENSE` and `licences/` (`MIT-CERF.txt`, `Zlib-nanosvg.txt`)
  stay in the fetched tree. Verify the pin in `emulator/pins.json` before use.
- NetBSD: HPCBoot is a technical reference; review any reused code and applicable file-specific licenses.
- MAME: public HP 620LX reference checksums (CRC32/SHA1 constants from the
  BSD-3-Clause `hp620lx.cpp` driver) used for advisory validation. No MAME ROM
  data is downloaded or stored; attribution wording needs a final check.
- GCC and GNU binutils: external build tools; no toolchain binaries bundled.
- Python, zlib, SDL3, libslirp and libcurl: external host dependencies, not bundled.
- HP and Microsoft: proprietary firmware is excluded.

Audit the copied extractor sources for ownership, third-party code and generated artifacts before selecting a final license or publishing. See [tree audit](docs/AUDIT.md).
