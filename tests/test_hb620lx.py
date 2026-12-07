"""Tests for the emulator environment and launcher: ROM diagnostics, command
construction, and disposable card handling.

Run from the repository root:

    python3 -m unittest discover -s tests -v

No ROM, network access or built emulator is needed: fixtures are generated at
test time and the launcher is pointed at a fake emulator that records its
arguments.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'emulator'))
sys.path.insert(0, str(REPO / 'tools' / 'romdump620'))

import hb620lx  # noqa: E402
import verify_dump  # noqa: E402

LAUNCHER = REPO / 'emulator' / 'hb620lx.py'

FAKE_EMULATOR = '''#!{python}
import json, os, sys
argv = sys.argv[1:]
if os.environ.get('FAKE_LOG'):
    with open(os.environ['FAKE_LOG'], 'w') as f:
        json.dump(argv, f)
card = next((a.split('=', 1)[1] for a in argv if a.startswith('--card=')), None)
if card and os.environ.get('FAKE_WRITE_CARD'):
    with open(card, 'r+b') as f:
        f.seek(0)
        f.write(b'FAKE-WROTE-HERE')
sys.exit(int(os.environ.get('FAKE_EXIT', '0')))
'''


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def rom_without_marker():
    data = bytearray(verify_dump.synthetic())
    data[0x1000:0x1009] = b'\xff' * 9
    return bytes(data)


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.mkdtemp(prefix='hb620lx-test-')
        self.dir = Path(self._dir)
        self.addCleanup(shutil.rmtree, self._dir, True)

    def write(self, name, data, mode=None):
        path = self.dir / name
        path.write_bytes(data)
        if mode is not None:
            os.chmod(path, mode)
        return path

    def write_fake_emulator(self):
        if os.name != 'nt':
            path = self.dir / 'fake-emulator'
            path.write_text(FAKE_EMULATOR.format(python=sys.executable),
                            encoding='utf-8')
            os.chmod(path, 0o755)
            return path
        script = self.dir / 'fake-emulator.py'
        script.write_text(FAKE_EMULATOR.format(python=sys.executable),
                          encoding='utf-8')
        wrapper = self.dir / 'fake-emulator.cmd'
        wrapper.write_text('@echo off\r\n"%s" "%s" %%*\r\n'
                           % (sys.executable, script), encoding='utf-8')
        return wrapper


class RomCheckTests(TempDirTest):
    def test_missing_rom(self):
        with self.assertRaises(hb620lx.LauncherError) as caught:
            hb620lx.check_rom(self.dir / 'absent.bin')
        self.assertEqual(caught.exception.code, hb620lx.EXIT_ROM_MISSING)
        self.assertIn('ROM not found', str(caught.exception))

    def test_directory_is_not_a_rom(self):
        with self.assertRaises(hb620lx.LauncherError) as caught:
            hb620lx.check_rom(self.dir)
        self.assertEqual(caught.exception.code, hb620lx.EXIT_ROM_MISSING)

    def test_empty_file(self):
        path = self.write('empty.bin', b'')
        result = hb620lx.check_rom(path)
        self.assertFalse(result['ok'])
        self.assertIn('empty file', result['errors'])

    def test_malformed_image(self):
        path = self.write('junk.bin', b'this is not a flash dump' * 512)
        result = hb620lx.check_rom(path)
        self.assertFalse(result['ok'])
        self.assertIn('no Windows CE ROM header found', result['errors'])

    def test_oversized_image(self):
        path = self.write('big.bin', b'\xff' * (verify_dump.FLASH_SIZE + 4))
        result = hb620lx.check_rom(path)
        self.assertFalse(result['ok'])
        self.assertIn('larger than the 16 MB flash window', result['errors'])

    def test_structurally_valid_synthetic_rom(self):
        path = self.write('nk.bin', verify_dump.synthetic())
        result = hb620lx.check_rom(path)
        self.assertTrue(result['ok'], result['errors'])
        self.assertEqual(result['header']['offset'], 0)
        self.assertEqual(result['header']['length'], 4 << 20)
        self.assertEqual(result['header']['modules'], 42)
        self.assertEqual(result['marker'], 0x1000)

    def test_missing_marker_is_error_by_default(self):
        path = self.write('nokmarker.bin', rom_without_marker())
        self.assertFalse(hb620lx.check_rom(path)['ok'])

    def test_missing_marker_can_be_allowed(self):
        path = self.write('nokmarker.bin', rom_without_marker())
        result = hb620lx.check_rom(path, require_marker=False)
        self.assertTrue(result['ok'], result['errors'])
        self.assertIsNone(result['marker'])

    def test_check_report_names_structure_and_identity(self):
        path = self.write('nk.bin', verify_dump.synthetic())
        stream = io.StringIO()
        hb620lx.describe_rom(hb620lx.check_rom(path), stream)
        text = stream.getvalue()
        self.assertIn('structure: OK', text)
        self.assertIn('identity: HP 620LX', text)
        self.assertIn('not hardware qualification', text)


class ChipAdvisoryTests(TempDirTest):
    def test_whole_window_with_unknown_chips_stays_valid(self):
        data = verify_dump.synthetic() + b'\xff' * ((16 << 20) - (4 << 20))
        path = self.write('whole.bin', data)
        result = hb620lx.check_rom(path)
        self.assertTrue(result['ok'], result['errors'])
        self.assertIsNotNone(result['chips'])
        self.assertFalse(all(chip['matches_reference']
                             for chip in result['chips'].values()))
        stream = io.StringIO()
        hb620lx.describe_rom(result, stream)
        self.assertIn('advisory', stream.getvalue())

    def test_structured_and_text_apis_agree(self):
        cases = [verify_dump.synthetic(), rom_without_marker(), b'',
                 b'\xff' * (verify_dump.FLASH_SIZE + 4), b'junk' * 2048]
        for data in cases:
            for require_marker in (True, False):
                ok, lines, errors = verify_dump.verify_bytes(data, require_marker)
                result = verify_dump.check_bytes(data, require_marker)
                self.assertEqual(ok, result['ok'])
                self.assertEqual(errors, result['errors'])
                if data:
                    self.assertIn('sha256: %s' % result['sha256'], lines)

    def test_verifier_selftest_still_passes(self):
        verify_dump.selftest()


class CommandTests(unittest.TestCase):
    def test_headless_defaults_to_a_cold_boot_with_no_card(self):
        argv = hb620lx.build_command('headless', '/rom.bin', 'headless')
        self.assertEqual(argv, ['headless', '/rom.bin'])

    def test_headless_options(self):
        argv = hb620lx.build_command(
            'headless', '/rom.bin', 'headless', card_path='/tmp/card.img',
            seconds=36, png='shot.png', save='state.bin')
        self.assertEqual(argv[0], 'headless')
        self.assertEqual(argv[1], '/rom.bin')
        self.assertIn('--seconds=36', argv)
        self.assertIn('--png=%s' % Path('shot.png').resolve(), argv)
        self.assertIn('--save=%s' % Path('state.bin').resolve(), argv)
        self.assertIn('--card=/tmp/card.img', argv)

    def test_gui_cold_boots_by_default(self):
        argv = hb620lx.build_command('sh3emu', '/rom.bin', 'gui')
        self.assertEqual(argv, ['sh3emu', '/rom.bin', '--fresh'])

    def test_gui_saved_state_is_kept_without_fresh(self):
        self.assertNotIn('--fresh', hb620lx.build_command(
            'sh3emu', '/rom.bin', 'gui', fresh=False))
        self.assertNotIn('--fresh', hb620lx.build_command(
            'sh3emu', '/rom.bin', 'gui', state='mine.bin'))

    def test_unknown_arguments_are_passed_through_last(self):
        argv = hb620lx.build_command(
            'headless', '/rom.bin', 'headless', extra=['--tap=24:320:120:0.8'])
        self.assertEqual(argv[-1], '--tap=24:320:120:0.8')


class LauncherCliTests(TempDirTest):
    def run_launcher(self, *args, env=None):
        full_env = dict(os.environ)
        if env:
            full_env.update(env)
        return subprocess.run(
            [sys.executable, str(LAUNCHER)] + [str(a) for a in args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, env=full_env)

    def test_check_valid_rom(self):
        path = self.write('nk.bin', verify_dump.synthetic())
        completed = self.run_launcher('check', path)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('structure: OK', completed.stdout)

    def test_check_malformed_rom(self):
        path = self.write('junk.bin', b'junk' * 4096)
        completed = self.run_launcher('check', path)
        self.assertEqual(completed.returncode, hb620lx.EXIT_ROM_INVALID)
        self.assertIn('no Windows CE ROM header found', completed.stdout)

    def test_check_missing_rom(self):
        completed = self.run_launcher('check', self.dir / 'absent.bin')
        self.assertEqual(completed.returncode, hb620lx.EXIT_ROM_MISSING)
        self.assertIn('ROM not found', completed.stderr)

    def test_missing_emulator_is_reported(self):
        path = self.write('nk.bin', verify_dump.synthetic())
        completed = self.run_launcher(
            'run', path, '--headless', '--upstream', self.dir / 'nothing')
        self.assertEqual(completed.returncode, hb620lx.EXIT_EMULATOR_MISSING)
        self.assertIn('emulator/setup.sh', completed.stderr)

    def test_headless_only_options_are_rejected_for_the_gui(self):
        path = self.write('nk.bin', verify_dump.synthetic())
        fake = self.write_fake_emulator()
        completed = self.run_launcher(
            'run', path, '--gui', '--emulator', fake, '--seconds=2')
        self.assertEqual(completed.returncode, hb620lx.EXIT_USAGE)

    def test_dry_run_builds_the_command_without_running_it(self):
        path = self.write('nk.bin', verify_dump.synthetic())
        fake = self.write_fake_emulator()
        log = self.dir / 'argv.json'
        completed = self.run_launcher(
            'run', path, '--headless', '--emulator', fake, '--seconds=2',
            '--dry-run', '--tap=24:320:120:0.8',
            env={'FAKE_LOG': str(log)})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertFalse(log.exists())
        printed = completed.stdout.strip()
        self.assertIn('--seconds=2', printed)
        self.assertIn('--tap=24:320:120:0.8', printed)

    def test_run_uses_the_disposable_card_copy_and_propagates_status(self):
        rom = self.write('nk.bin', verify_dump.synthetic())
        card_bytes = bytes(range(256)) * 2048
        card = self.write('card.img', card_bytes, mode=0o444)
        before = sha256(card)
        fake = self.write_fake_emulator()
        log = self.dir / 'argv.json'
        completed = self.run_launcher(
            'run', rom, '--headless', '--emulator', fake, '--card', card,
            '--seconds=1',
            env={'FAKE_LOG': str(log), 'FAKE_WRITE_CARD': '1'})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        argv = json.loads(log.read_text())
        card_args = [a for a in argv if a.startswith('--card=')]
        self.assertEqual(len(card_args), 1)
        copied = Path(card_args[0].split('=', 1)[1])
        self.assertNotEqual(copied, card)
        self.assertFalse(copied.exists(), 'the copy is discarded after the run')
        self.assertEqual(sha256(card), before, 'input image must not change')
        self.assertEqual(stat.S_IMODE(card.stat().st_mode), 0o444)
        self.assertIn('unchanged', completed.stderr)

    def test_exit_status_is_propagated(self):
        rom = self.write('nk.bin', verify_dump.synthetic())
        fake = self.write_fake_emulator()
        completed = self.run_launcher(
            'run', rom, '--headless', '--emulator', fake,
            env={'FAKE_EXIT': '7'})
        self.assertEqual(completed.returncode, 7)

    def test_missing_card_is_reported(self):
        rom = self.write('nk.bin', verify_dump.synthetic())
        fake = self.write_fake_emulator()
        completed = self.run_launcher(
            'run', rom, '--headless', '--emulator', fake,
            '--card', self.dir / 'absent.img')
        self.assertEqual(completed.returncode, hb620lx.EXIT_CARD)
        self.assertIn('card image not found', completed.stderr)

    def test_read_only_rom_is_accepted(self):
        path = self.write('nk.bin', verify_dump.synthetic(), mode=0o444)
        before = sha256(path)
        completed = self.run_launcher('check', path)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(sha256(path), before)

    def test_invalid_rom_needs_an_explicit_override(self):
        rom = self.write('junk.bin', b'junk' * 4096)
        fake = self.write_fake_emulator()
        blocked = self.run_launcher('run', rom, '--headless', '--emulator', fake)
        self.assertEqual(blocked.returncode, hb620lx.EXIT_ROM_INVALID)
        forced = self.run_launcher('run', rom, '--headless', '--emulator', fake,
                                   '--allow-invalid-rom')
        self.assertEqual(forced.returncode, 0, forced.stderr)


class SetupIntegrityTests(TempDirTest):
    def make_tarball(self, name, entries):
        path = self.dir / name
        with tarfile.open(path, 'w:gz') as archive:
            for member_name, is_dir, payload in entries:
                info = tarfile.TarInfo(member_name)
                if is_dir:
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    archive.addfile(info)
                else:
                    data = payload.encode('utf-8')
                    info.size = len(data)
                    info.mode = 0o644
                    archive.addfile(info, io.BytesIO(data))
        return path

    def test_pins_file_is_well_formed(self):
        pins = hb620lx.load_pins()
        self.assertRegex(pins['commit'], r'^[0-9a-f]{40}$')
        self.assertIn(pins['commit'], pins['url'])
        self.assertRegex(pins['tarball_sha256'], r'^[0-9a-f]{64}$')
        self.assertRegex(pins['tree_sha256'], r'^[0-9a-f]{64}$')
        self.assertEqual(pins['license'], 'MIT')

    def test_tree_digest_detects_changed_content(self):
        root = self.dir / 'tree'
        (root / 'sub').mkdir(parents=True)
        (root / 'sub' / 'a.txt').write_text('one', encoding='utf-8')
        digest, count = hb620lx.tree_digest(root)
        self.assertEqual(count, 1)
        (root / 'sub' / 'a.txt').write_text('two', encoding='utf-8')
        self.assertNotEqual(hb620lx.tree_digest(root)[0], digest)

    def test_tree_digest_ignores_archive_packaging(self):
        first = self.dir / 'first'
        second = self.dir / 'second'
        for root in (first, second):
            root.mkdir()
            (root / 'a.txt').write_text('one', encoding='utf-8')
            (root / 'b').mkdir()
            (root / 'b' / 'c.txt').write_text('two', encoding='utf-8')
        self.assertEqual(hb620lx.tree_digest(first),
                         hb620lx.tree_digest(second))

    def test_extract_rejects_traversal(self):
        tarball = self.make_tarball(
            'evil.tar.gz', [('../escape.txt', False, 'x')])
        with self.assertRaises(hb620lx.LauncherError):
            hb620lx.extract_tarball(tarball, self.dir / 'out')
        self.assertFalse((self.dir / 'escape.txt').exists())

    def test_extract_rejects_links(self):
        tarball = self.dir / 'link.tar.gz'
        with tarfile.open(tarball, 'w:gz') as archive:
            info = tarfile.TarInfo('top/link')
            info.type = tarfile.SYMTYPE
            info.linkname = '../../etc/passwd'
            archive.addfile(info)
        with self.assertRaises(hb620lx.LauncherError):
            hb620lx.extract_tarball(tarball, self.dir / 'out2')

    def test_extract_requires_one_top_level_directory(self):
        tarball = self.make_tarball(
            'flat.tar.gz',
            [('a.txt', False, 'one'), ('b.txt', False, 'two')])
        with self.assertRaises(hb620lx.LauncherError):
            hb620lx.extract_tarball(tarball, self.dir / 'out3')

    def test_extract_returns_the_top_level_directory(self):
        tarball = self.make_tarball(
            'good.tar.gz',
            [('top', True, ''), ('top/a.txt', False, 'one')])
        top = hb620lx.extract_tarball(tarball, self.dir / 'out4')
        self.assertEqual(top.name, 'top')
        self.assertEqual((top / 'a.txt').read_text(encoding='utf-8'), 'one')

    def test_install_refuses_a_foreign_tree(self):
        upstream = self.dir / 'upstream'
        upstream.mkdir()
        (upstream / 'someone-elses.txt').write_text('x', encoding='utf-8')
        source = self.dir / 'source'
        source.mkdir()
        (source / 'a.txt').write_text('one', encoding='utf-8')
        with self.assertRaises(hb620lx.LauncherError):
            hb620lx.install_tree(source, upstream, force=False)
        self.assertTrue((upstream / 'someone-elses.txt').exists())

    def test_verify_tree_rejects_a_wrong_pin(self):
        root = self.dir / 'tree'
        root.mkdir()
        (root / 'a.txt').write_text('one', encoding='utf-8')
        pins = {'tree_sha256': '0' * 64}
        with self.assertRaises(hb620lx.LauncherError):
            hb620lx.verify_tree(root, pins)

    def test_verify_tarball_reports_a_mismatch(self):
        path = self.dir / 'blob.bin'
        path.write_bytes(b'payload')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(hb620lx.verify_tarball(path, '0' * 64))
            self.assertTrue(hb620lx.verify_tarball(path, sha256(path)))


if __name__ == '__main__':
    unittest.main()
