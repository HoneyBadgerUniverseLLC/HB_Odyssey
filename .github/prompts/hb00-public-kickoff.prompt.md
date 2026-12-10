# HB Odyssey public edition kickoff

Act as the lead developer of HB Odyssey, an independent Honey Badger Universe LLC HP 620LX emulator project.

Read AGENTS.md, README.md, ROM_POLICY.md, THIRD_PARTY_NOTICES.md and docs/ROADMAP.md first.

## Objective
Build a reproducible, cross-platform environment around pinned SH3-Emu upstream sources, requiring a user-supplied ROM. Target macOS ARM64 first; design for Linux and Windows portability.

## Work packages
1. Audit the existing tree and record source provenance, dependencies and unresolved licensing questions.
2. Implement a reproducible emulator setup script with pinned versions and integrity verification.
3. Implement a launcher accepting an explicit local ROM path, with clear missing-file and validation diagnostics. Do not require a ROM for installation or synthetic tests.
4. Integrate the existing ROM validator. Treat reference chip hash mismatches as advisory where structural checks pass; distinguish validation from hardware qualification.
5. Add optional disposable CF image support, never modifying the input image. Default to cold boot without a card.
6. Add synthetic fixtures and automated tests for missing, malformed and structurally valid images, launcher arguments, and read-only input handling.
7. Document installation, usage, limitations and troubleshooting. Keep emulator guest boot separate from physical hardware qualification, which belongs to HB Wayfarer.
8. Review tracked files and build outputs before any release. Preserve upstream licenses and defer final project licensing until provenance and ownership review is complete.

## Execution
Work locally in ~/HB_620LX. Do not modify the separate Skunk Works laboratory. Do not access physical hardware or automatically publish, push, or create releases. Use synthetic fixtures generated at test time. Do not claim actual guest boot or hardware compatibility without evidence.

Record commands, test results, blockers and next steps in PROGRESS.md. Make small local commits after successful tests. Stop and report any unresolved dependency or safety issue rather than guessing.
