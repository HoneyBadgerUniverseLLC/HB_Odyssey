# HB_620LX

An independent HP 620LX preservation, emulation and development project of Honey Badger Universe LLC.

**Experimental — not hardware-qualified. Bring your own lawfully obtained ROM.**

The project aims to reproduce the stock 16 MiB HP 620LX environment using SH3-Emu, investigate NetBSD/hpcsh compatibility, and enable modern SH-3 development.

## Current status

The native ROM extractor has been built and tested against synthetic memory and simulated Windows CE API calls in the private research laboratory. Real Windows CE loading, physical ROM extraction, guest boot and NetBSD execution remain unverified.

A reproducible emulator environment now exists around a pinned SH3-Emu commit: it fetches and verifies the upstream tree, builds the headless emulator, validates a user-supplied ROM, and inserts CompactFlash images only as disposable copies. See [emulator/README.md](emulator/README.md).

See [roadmap](docs/ROADMAP.md), [ROM policy](ROM_POLICY.md), [tree audit](docs/AUDIT.md), [progress log](PROGRESS.md) and [extractor documentation](tools/romdump620/README.md).

## Upstream

SH3-Emu: https://github.com/Gadgetoid/sh3-emu
NetBSD: https://www.netbsd.org/

No affiliation with HP or Microsoft is implied. No proprietary ROM or disk image is distributed.

## License status

MIT is proposed for independently authored project code, pending ownership and provenance review. Third-party material retains its original terms. Do not publish until the release checklist is satisfied.
