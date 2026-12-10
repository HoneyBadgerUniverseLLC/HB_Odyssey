#!/usr/bin/env python3
"""HB Odyssey emulator environment.

    setup   fetch the pinned sh3-emu tree, verify it, and build it
    check   validate a user-supplied ROM image without running anything
    run     validate a ROM image and start the emulator with it

sh3-emu is not vendored: the pinned tarball is downloaded on demand into
../upstream (git-ignored) and checked against the SHA-256 in pins.json before
anything is extracted or built.  No ROM is needed to set up, to check a
missing path, or to run the synthetic tests.

Pass a flag the launcher does not know to the emulator unchanged, e.g.
`hb620lx.py run ROM --tap=24:320:120:0.8`.
"""
import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path, PurePosixPath

EMULATOR_DIR = Path(__file__).resolve().parent
REPO = EMULATOR_DIR.parent
PINS_PATH = EMULATOR_DIR / 'pins.json'
DEFAULT_UPSTREAM = Path(os.environ.get('HB620LX_UPSTREAM') or REPO / 'upstream')
CACHE_DIR = REPO / 'build' / 'cache'
PIN_MARKER = '.hb620lx-pin.json'
VERIFY_DUMP_DIR = REPO / 'tools' / 'romdump620'

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_ROM_MISSING = 3
EXIT_ROM_INVALID = 4
EXIT_EMULATOR_MISSING = 5
EXIT_CARD = 6
EXIT_SETUP = 7


class LauncherError(Exception):
    def __init__(self, message, code=EXIT_USAGE):
        super().__init__(message)
        self.code = code


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def load_pins(path=PINS_PATH):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            pins = json.load(f)
    except OSError as error:
        raise LauncherError('cannot read %s: %s' % (path, error), EXIT_SETUP)
    for key in ('repository', 'commit', 'url', 'tarball_sha256'):
        if not pins.get(key):
            raise LauncherError('%s is missing %s' % (path, key), EXIT_SETUP)
    return pins


def load_verify_dump():
    """Import the project's ROM validator from tools/romdump620."""
    if str(VERIFY_DUMP_DIR) not in sys.path:
        sys.path.insert(0, str(VERIFY_DUMP_DIR))
    import verify_dump
    return verify_dump


# --- ROM checking ---------------------------------------------------------

def check_rom(path, require_marker=True):
    """Return verify_dump.check_bytes() output plus the resolved path.

    Raises LauncherError(EXIT_ROM_MISSING) when the file cannot be read.
    """
    path = Path(path).expanduser()
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError:
        raise LauncherError('ROM not found: %s' % path, EXIT_ROM_MISSING)
    except OSError as error:
        raise LauncherError('cannot resolve ROM %s: %s' % (path, error),
                            EXIT_ROM_MISSING)
    if not resolved.is_file():
        raise LauncherError('ROM is not a regular file: %s' % resolved,
                            EXIT_ROM_MISSING)
    verify_dump = load_verify_dump()
    try:
        result = verify_dump.check_file(resolved, require_marker,
                                        chips=True)
    except OSError as error:
        raise LauncherError('cannot read ROM %s: %s' % (resolved, error),
                            EXIT_ROM_MISSING)
    result['path'] = resolved
    return result


def describe_rom(result, stream=sys.stdout):
    """Print a check report.  Structural verdict, identity and advisory
    reference hashes are kept apart on purpose: only 'structure' decides
    whether the image can be used."""
    header = result['header']
    print('rom: %s' % result['path'], file=stream)
    print('size: %d (0x%08X)' % (result['size'], result['size']), file=stream)
    print('sha256: %s' % result['sha256'], file=stream)
    print('crc32: 0x%08X' % result['crc32'], file=stream)
    if header is not None:
        print('header: offset=0x%08X load_pa=0x%08X length=0x%08X modules=%d'
              % (header['offset'], header['load_pa'], header['length'],
                 header['modules']), file=stream)
    if result['marker'] is None:
        print('identity: unidentified (no hpvga.dll marker)', file=stream)
    else:
        print('identity: HP 620LX (hpvga.dll at 0x%08X)' % result['marker'],
              file=stream)
    for error in result['errors']:
        print('structure: FAILED: %s' % error, file=stream)
    if result['ok']:
        print('structure: OK', file=stream)
    chips = result.get('chips')
    if chips:
        for name in ('u1', 'u2', 'u3', 'u4'):
            if name not in chips:
                print('chips: %s missing (a full 16 MiB dump is needed)'
                      % name, file=stream)
                continue
            print('chips: %s %s (advisory reference hash, crc32=0x%08X)'
                  % (name, 'MATCH' if chips[name]['matches_reference']
                     else 'differs', chips[name]['crc32']), file=stream)
        print('note: a differing chip hash is advisory; it does not make a '
              'structurally valid image unusable', file=stream)
    print('note: ROM validation is not hardware qualification', file=stream)


def cmd_check(args):
    result = check_rom(args.rom, not args.allow_missing_marker)
    describe_rom(result)
    return EXIT_OK if result['ok'] else EXIT_ROM_INVALID


# --- CompactFlash images --------------------------------------------------

class CardCopy:
    """A disposable copy of a user's card image.

    sh3-emu opens card images read-write, so the user's image is never passed
    to it.  The copy is discarded on exit and the original is hashed before
    and after to show it was not touched.
    """

    def __init__(self, image):
        self.source = Path(image).expanduser()
        try:
            self.source = self.source.resolve(strict=True)
        except FileNotFoundError:
            raise LauncherError('card image not found: %s' % image, EXIT_CARD)
        except OSError as error:
            raise LauncherError('cannot resolve card image %s: %s'
                                % (image, error), EXIT_CARD)
        if not self.source.is_file():
            raise LauncherError('card image is not a regular file: %s'
                                % self.source, EXIT_CARD)
        try:
            self.sha256 = sha256_file(self.source)
        except OSError as error:
            raise LauncherError('cannot read card image %s: %s'
                                % (self.source, error), EXIT_CARD)
        self._dir = Path(tempfile.mkdtemp(prefix='hb620lx-card-'))
        self.path = self._dir / ('card' + self.source.suffix)
        try:
            shutil.copyfile(self.source, self.path)
            os.chmod(self.path, 0o600)
        except OSError as error:
            self.cleanup()
            raise LauncherError('cannot copy card image %s: %s'
                                % (self.source, error), EXIT_CARD)

    def verify_source_unchanged(self):
        try:
            return sha256_file(self.source) == self.sha256
        except OSError:
            return False

    def cleanup(self):
        shutil.rmtree(self._dir, ignore_errors=True)


# --- Running --------------------------------------------------------------

def resolve_emulator(kind, explicit=None, upstream=DEFAULT_UPSTREAM):
    if explicit:
        binary = Path(explicit).expanduser()
        if binary.is_file():
            return binary.resolve()
        raise LauncherError('emulator not found: %s' % explicit,
                            EXIT_EMULATOR_MISSING)
    name = 'sh3emu' if kind == 'gui' else 'headless'
    for candidate in (upstream / name, upstream / (name + '.exe')):
        if candidate.is_file():
            return candidate.resolve()
    hint = 'emulator/setup.sh' + (' --gui' if kind == 'gui' else '')
    raise LauncherError('%s is not built in %s; run %s'
                        % (name, upstream, hint), EXIT_EMULATOR_MISSING)


def build_command(emulator, rom, kind, card_path=None, seconds=None,
                  png=None, state=None, save=None, fresh=True, extra=()):
    argv = [str(emulator), str(rom)]
    if kind == 'headless':
        if seconds is not None:
            argv.append('--seconds=%g' % seconds)
        if png:
            argv.append('--png=%s' % Path(png).expanduser().resolve())
        if save:
            argv.append('--save=%s' % Path(save).expanduser().resolve())
    else:
        if state:
            argv.append('--state=%s' % Path(state).expanduser().resolve())
        if fresh and not state:
            argv.append('--fresh')
    if card_path is not None:
        argv.append('--card=%s' % card_path)
    argv.extend(extra)
    return argv


def cmd_run(args):
    result = check_rom(args.rom, not args.allow_missing_marker)
    describe_rom(result, sys.stderr)
    if not result['ok'] and not args.allow_invalid_rom:
        print('hb620lx: refusing to run a ROM that fails structural checks; '
              'pass --allow-invalid-rom to override', file=sys.stderr)
        return EXIT_ROM_INVALID

    upstream = Path(args.upstream).expanduser()
    headless_only = (args.seconds is not None or args.png is not None or
                     args.save is not None)
    if args.gui and headless_only:
        raise LauncherError('--seconds, --png and --save are headless options',
                            EXIT_USAGE)
    if args.gui:
        kind = 'gui'
    elif args.headless or headless_only:
        kind = 'headless'
    else:
        kind = 'gui' if (upstream / 'sh3emu').is_file() else 'headless'
    if args.no_fresh and kind == 'headless':
        print('hb620lx: --no-fresh applies to the windowed emulator; '
              'headless always cold boots', file=sys.stderr)

    emulator = resolve_emulator(kind, args.emulator, upstream)
    card = None
    if args.card:
        card = CardCopy(args.card)
    try:
        argv = build_command(
            emulator, result['path'], kind,
            card_path=card.path if card else None,
            seconds=args.seconds, png=args.png, state=args.state,
            save=args.save, fresh=not args.no_fresh, extra=args.extra)
        if args.dry_run:
            print(shlex.join(argv))
            return EXIT_OK
        print('hb620lx: %s' % shlex.join(argv), file=sys.stderr)
        completed = subprocess.run(argv)
        if completed.returncode < 0:
            return 128 - completed.returncode
        return completed.returncode
    finally:
        if card is not None:
            if not card.verify_source_unchanged():
                print('hb620lx: card image %s changed during the run; that '
                      'must not happen, check the filesystem' % card.source,
                      file=sys.stderr)
                card.cleanup()
                raise LauncherError('input card image was modified',
                                    EXIT_CARD)
            card.cleanup()
            print('hb620lx: discarded the disposable card copy; %s unchanged'
                  % card.source, file=sys.stderr)


# --- Setup ----------------------------------------------------------------

def pin_matches(upstream, pins):
    try:
        with open(upstream / PIN_MARKER, 'r', encoding='utf-8') as f:
            marker = json.load(f)
    except (OSError, ValueError):
        return False
    return (marker.get('commit') == pins['commit'] and
            marker.get('tarball_sha256') == pins['tarball_sha256'])


def download(url, dest_dir, name):
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / name
    print('downloading %s' % url)
    try:
        with urllib.request.urlopen(url) as response, open(target, 'wb') as f:
            shutil.copyfileobj(response, f)
    except OSError as error:
        raise LauncherError('download failed: %s' % error, EXIT_SETUP)
    return target


def verify_tarball(tarball, expected_sha256):
    actual = sha256_file(tarball)
    if actual == expected_sha256:
        print('sha256: %s (matches pins.json)' % actual)
        return True
    print('sha256: %s does NOT match pins.json (%s)' % (actual,
                                                        expected_sha256))
    return False


def tree_digest(root):
    """SHA-256 over sorted 'relative path\\0 file sha256\\0' of every file.

    This pins file contents rather than archive packaging, so it survives a
    GitHub re-archive of the same commit.
    """
    root = Path(root)
    digest = hashlib.sha256()
    files = sorted(path for path in root.rglob('*') if path.is_file())
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode('utf-8'))
        digest.update(b'\0')
        digest.update(sha256_file(path).encode('ascii'))
        digest.update(b'\0')
    return digest.hexdigest(), len(files)


def verify_tree(root, pins):
    actual, count = tree_digest(root)
    if actual != pins['tree_sha256']:
        raise LauncherError(
            'extracted tree does not match pins.json\n  expected tree sha256 '
            '%s\n  got      %s (%d files)\nThe pin is authoritative; do not '
            'build this copy.' % (pins['tree_sha256'], actual, count),
            EXIT_SETUP)
    print('tree: %s (%d files, matches pins.json)' % (actual, count))



def extract_tarball(tarball, dest):
    """Extract to dest, refusing absolute paths, links and traversal."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(tarball, 'r:gz') as archive:
            members = []
            for member in archive.getmembers():
                name = PurePosixPath(member.name)
                if name.is_absolute() or '..' in name.parts:
                    raise LauncherError('unsafe path in tarball: %s'
                                        % member.name, EXIT_SETUP)
                if member.issym() or member.islnk():
                    raise LauncherError('unexpected link in tarball: %s'
                                        % member.name, EXIT_SETUP)
                if not (member.isfile() or member.isdir()):
                    raise LauncherError('unexpected member in tarball: %s'
                                        % member.name, EXIT_SETUP)
                members.append(member)
            try:
                archive.extractall(dest, members=members, filter='data')
            except TypeError:
                archive.extractall(dest, members=members)
    except tarfile.TarError as error:
        raise LauncherError('cannot read %s: %s' % (tarball, error),
                            EXIT_SETUP)
    entries = [entry for entry in dest.iterdir()]
    if len(entries) != 1 or not entries[0].is_dir():
        raise LauncherError('tarball does not have a single top-level '
                            'directory', EXIT_SETUP)
    return entries[0]


def install_tree(source, upstream, force):
    if upstream.exists() or upstream.is_symlink():
        if not force and not pin_matches(upstream, load_pins()):
            raise LauncherError(
                '%s already exists and was not created by this setup; move it '
                'aside or pass --force' % upstream, EXIT_SETUP)
        if upstream.is_symlink() or upstream.is_file():
            upstream.unlink()
        else:
            shutil.rmtree(upstream)
    shutil.move(str(source), str(upstream))


def have_pkg_config(name):
    pkg_config = shutil.which('pkg-config')
    if not pkg_config:
        return False
    return subprocess.run([pkg_config, '--exists', name],
                          stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def find_make():
    for name in ('make', 'gmake', 'mingw32-make'):
        found = shutil.which(name)
        if found:
            return found
    raise LauncherError('make was not found; install build tools for your '
                        'platform (see emulator/README.md)', EXIT_SETUP)


def gui_hint():
    if sys.platform == 'darwin':
        return 'brew install sdl3 libslirp'
    if os.name == 'nt':
        return ('in an MSYS2 UCRT64 shell: pacman -S make '
                'mingw-w64-ucrt-x86_64-{gcc,pkgconf,sdl3,zlib}')
    return 'sudo apt install build-essential pkg-config libsdl3-dev'


def build_upstream(upstream, want_gui, jobs):
    make = find_make()
    targets = ['headless']
    if want_gui:
        if not have_pkg_config('sdl3'):
            raise LauncherError('the windowed emulator needs SDL3 (%s), and '
                                'pkg-config cannot see sdl3; build headless '
                                'only, or install it and retry'
                                % gui_hint(), EXIT_SETUP)
        targets.append('sh3emu')
    argv = [make, '-j%d' % jobs] + targets
    print('building: %s (in %s)' % (' '.join(targets), upstream))
    completed = subprocess.run(argv, cwd=upstream)
    if completed.returncode != 0:
        raise LauncherError('%s failed with exit code %d'
                            % (' '.join(targets), completed.returncode),
                            EXIT_SETUP)


def fetch_and_install(pins, tarball, upstream, force, offline):
    if not offline:
        cached_ok = tarball.is_file() and \
            sha256_file(tarball) == pins['tarball_sha256']
        if not cached_ok:
            tarball = download(pins['url'], tarball.parent, tarball.name)
    verify_tarball(tarball, pins['tarball_sha256'])
    staging = Path(tempfile.mkdtemp(prefix='hb620lx-extract-'))
    try:
        top = extract_tarball(tarball, staging)
        verify_tree(top, pins)
        install_tree(top, upstream, force=force)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def cmd_setup(args):
    pins = load_pins()
    upstream = Path(args.upstream).expanduser().resolve()
    jobs = args.jobs or os.cpu_count() or 1

    if args.force or not pin_matches(upstream, pins):
        if args.offline:
            tarball = Path(args.offline).expanduser().resolve()
            print('using local tarball %s' % tarball)
            fetch_and_install(pins, tarball, upstream, args.force, True)
        else:
            tarball = CACHE_DIR / ('sh3-emu-%s.tar.gz' % pins['commit'])
            try:
                fetch_and_install(pins, tarball, upstream, args.force, False)
            except LauncherError:
                if not tarball.is_file():
                    raise
                print('retrying once with a fresh download')
                tarball.unlink()
                fetch_and_install(pins, tarball, upstream, args.force, False)
        marker = {
            'repository': pins['repository'],
            'commit': pins['commit'],
            'tarball_sha256': pins['tarball_sha256'],
            'tree_sha256': pins['tree_sha256'],
            'license': pins.get('license', 'unknown'),
            'installed_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        }
        with open(upstream / PIN_MARKER, 'w', encoding='utf-8') as f:
            json.dump(marker, f, indent=2, sort_keys=True)
            f.write('\n')
        print('installed %s at %s' % (pins['commit'][:12], upstream))
    else:
        print('upstream already at %s' % pins['commit'][:12])

    if not args.no_build:
        build_upstream(upstream, args.gui, jobs)

    print()
    print('repository: %s' % pins['repository'])
    print('commit:     %s' % pins['commit'])
    print('licence:    %s (%s)' % (pins.get('license', 'unknown'),
                                   upstream / 'LICENSE'))
    for name in ('headless', 'sh3emu'):
        binary = upstream / name
        if binary.is_file():
            print('built:      %s' % binary)
    print('next:       python3 emulator/hb620lx.py run /path/to/nk-hp620lx.bin')
    print('            (bring your own lawfully obtained ROM; none ships '
          'with this project)')
    return EXIT_OK


# --- CLI ------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog='hb620lx.py', description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest='command', required=True)

    setup = subparsers.add_parser('setup', help='fetch and build pinned sh3-emu')
    setup.add_argument('--gui', action='store_true',
                       help='also build the windowed emulator (needs SDL3)')
    setup.add_argument('--no-build', action='store_true',
                       help='fetch and verify only')
    setup.add_argument('--force', action='store_true',
                       help='replace an existing upstream tree')
    setup.add_argument('--offline', metavar='TARBALL',
                       help='use a local tarball instead of downloading')
    setup.add_argument('--upstream', metavar='DIR', default=str(DEFAULT_UPSTREAM),
                       help='where to install the upstream tree')
    setup.add_argument('--jobs', type=int, default=0,
                       help='parallel make jobs (default: CPU count)')
    setup.set_defaults(func=cmd_setup)

    check = subparsers.add_parser(
        'check', help='validate a ROM image and exit')
    check.add_argument('rom', help='raw 620LX flash dump')
    check.add_argument('--allow-missing-marker', action='store_true',
                       help='do not require the hpvga.dll marker')
    check.set_defaults(func=cmd_check)

    run = subparsers.add_parser(
        'run', help='validate a ROM image and start the emulator')
    run.add_argument('rom', help='raw 620LX flash dump')
    mode = run.add_mutually_exclusive_group()
    mode.add_argument('--gui', action='store_true',
                      help='run the windowed emulator (sh3emu)')
    mode.add_argument('--headless', action='store_true',
                      help='run the headless build (the default unless '
                           'sh3emu is built)')
    run.add_argument('--emulator', metavar='PATH',
                     help='emulator binary to run instead of the built one')
    run.add_argument('--upstream', metavar='DIR', default=str(DEFAULT_UPSTREAM),
                     help='where the built emulator lives')
    run.add_argument('--card', metavar='IMAGE',
                     help='insert a disposable copy of this CF image')
    run.add_argument('--seconds', type=float, metavar='N',
                     help='headless: emulated seconds to run')
    run.add_argument('--png', metavar='FILE', help='headless: screenshot')
    run.add_argument('--save', metavar='FILE', help='headless: save state')
    run.add_argument('--state', metavar='FILE', help='gui: state file')
    run.add_argument('--no-fresh', action='store_true',
                     help='gui: reuse the saved state instead of cold booting')
    run.add_argument('--allow-missing-marker', action='store_true',
                     help='accept an image without the hpvga.dll marker')
    run.add_argument('--allow-invalid-rom', action='store_true',
                     help='run even if structural checks fail')
    run.add_argument('--dry-run', action='store_true',
                     help='print the emulator command and exit')
    run.set_defaults(func=cmd_run)
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args, extra = parser.parse_known_args(argv)
    args.extra = extra
    try:
        return args.func(args)
    except LauncherError as error:
        print('hb620lx: %s' % error, file=sys.stderr)
        return error.code
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
