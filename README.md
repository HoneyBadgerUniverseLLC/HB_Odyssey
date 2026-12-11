# HB Odyssey

*The journey continues.*

HP Jornada 620LX emulator project, based on pinned SH3-Emu sources. Experimental; supply your own lawfully obtained ROM.

## First Windows CE boot

December 11, 2026: a ROM extracted from my physical HP 620LX booted through the Windows CE setup wizard to the desktop on an Apple silicon Mac, using SH3-Emu.

![Windows CE desktop running in SH3-Emu](docs/images/first-windows-ce-desktop.png)

The ROM is not included. Application and peripheral testing are still in progress.

### Internet access

On the same day, attaching the emulator's virtual Ethernet card allowed Pocket Internet Explorer to load Google and FrogFind's news page, displaying recent headlines.

![Pocket Internet Explorer displaying FrogNews on December 11, 2026](docs/images/first-internet-news.png)

[Emulator setup](emulator/README.md) | [ROM extractor](tools/romdump620/README.md) | [ROM policy](ROM_POLICY.md) | [Roadmap](docs/ROADMAP.md) | [Progress](PROGRESS.md)

Physical Jornada development, Windows CE and NetBSD applications, hardware qualification and native toolchains belong to [HB Wayfarer](https://github.com/HoneyBadgerUniverseLLC/HB_Wayfarer). Odyssey owns emulator compatibility, host packaging and ROM tooling needed for emulation. Physical ROM acquisition requires separate owner approval.

MIT is proposed for original code, pending provenance review. Upstream licenses apply; no proprietary ROMs or disk images are distributed.
