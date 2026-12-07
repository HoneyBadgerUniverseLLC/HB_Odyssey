# tests

Run from the repository root:

```sh
python3 -m unittest discover -s tests -v
```

| File | Covers |
| --- | --- |
| `test_hb620lx.py` | ROM diagnostics (missing, unreadable, empty, malformed, oversized, structurally valid), advisory chip hashes, launcher argument construction, read-only ROM/card input, card-copy discard, exit codes, pin/tree integrity and safe extraction |

Fixtures are generated at test time from `verify_dump.synthetic()`; no ROM,
network access or built emulator is needed. Emulator runs use a fake executable
that records its arguments.

The extractor's own tests live with it: `cd tools/romdump620 && make host_test`
and `python3 verify_dump.py --selftest`.

