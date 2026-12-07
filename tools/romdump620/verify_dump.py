#!/usr/bin/env python3
"""Check a raw dump against sh3-emu's HP 620LX ROM rules, without running it.

Mirrors find_rom_header()/rom_header_at() in sh3-emu's src/core/machine.c,
including the exact, normal and from-zero passes, and the 16 MB flash window.
"""
import argparse
import hashlib
import struct
import sys
import zlib

FLASH_SIZE = 16 << 20
AREA_MASK = 0x1FFFFFFF
KSEG0 = 0x80000000
KSEG1 = 0xA0000000
KSEG_MASK = 0xE0000000
HEADER_SIZE = 0x54
MIN_SPAN = 0x100000
MAX_MODULES = 1024

# Reference hashes from MAME's BSD-3-Clause hp620lx.cpp, not ROM data.  They
# identify the four 4 MB chip halves; see
# https://github.com/mamedev/mame/blob/master/src/mame/hp/hp620lx.cpp
MAME620 = {
    'u1': (0x304857E8, '907edcf71df4a8629d77b6a0df3e49cc3c581d66'),
    'u2': (0x8A871962, 'bee0d75a388a17f5fad615c69314766c7cebc791'),
    'u3': (0xE4E7484E, '352bd4077ef60d64dfd62f4c4ecb6f77f2fbe983'),
    'u4': (0xDA2D3323, 'a59e1188d1ddcb7758ed06ed9fad3fd077aa89c5'),
}


def le32(data, off):
    return struct.unpack_from('<I', data, off)[0]


def kernel_address(address):
    return (address & KSEG_MASK) in (KSEG0, KSEG1)


def header_at(data, offset, exact, from_zero):
    if offset + HEADER_SIZE > len(data):
        return None
    first = le32(data, offset + 8)
    last = le32(data, offset + 12)
    if last < first:
        return None
    if exact and last - first != len(data):
        return None
    dll_first = le32(data, offset)
    dll_last = le32(data, offset + 4)
    modules = le32(data, offset + 16)
    ram_start = le32(data, offset + 20)
    ram_free = le32(data, offset + 24)
    ram_end = le32(data, offset + 28)
    span = last - first
    start = (first & AREA_MASK) if from_zero else 0
    if not kernel_address(first):
        return None
    if not from_zero and (first & AREA_MASK):
        return None
    if span < MIN_SPAN or start + span > len(data):
        return None
    if offset < start or offset + HEADER_SIZE > start + span:
        return None
    if not (dll_first < dll_last):
        return None
    if modules == 0 or modules > MAX_MODULES:
        return None
    if not kernel_address(ram_start):
        return None
    if not (ram_start <= ram_free < ram_end):
        return None
    return first, span, modules


def find_rom_header(data):
    limit = len(data) - HEADER_SIZE + 1
    for exact, from_zero in ((True, False), (False, False), (False, True)):
        # A valid dump almost always has the header at physical 0; try it
        # first, then keep sh3emu's full-image scan.
        for offset in [0] + list(range(4, max(limit, 4), 4)):
            if offset >= limit:
                break
            hit = header_at(data, offset, exact, from_zero)
            if hit is None:
                continue
            first, span, modules = hit
            load_pa = 0 if from_zero else first & AREA_MASK
            length = len(data) if from_zero else span
            return offset, load_pa, length, modules
    return None


def split_mame620(data):
    """Split a 16 MB linear image into MAME's four 4 MB chip halves."""
    chips = {}
    for bank in range(2):
        start = bank * 0x800000
        chunk = data[start:start + 0x800000]
        if len(chunk) < 0x800000:
            break
        low = bytearray(len(chunk) // 2)
        high = bytearray(len(chunk) // 2)
        low[0::2] = chunk[0::4]
        low[1::2] = chunk[1::4]
        high[0::2] = chunk[2::4]
        high[1::2] = chunk[3::4]
        chips['u%d' % (2 * bank + 1)] = bytes(low)
        chips['u%d' % (2 * bank + 2)] = bytes(high)
    return chips


def chip_hashes(data):
    """CRC32 and SHA1 of each MAME chip half, with reference comparison.

    The reference hashes identify known 620LX chips; a mismatch is advisory and
    never makes a structurally valid image invalid.
    """
    chips = {}
    for name, chip in split_mame620(data).items():
        crc = zlib.crc32(chip) & 0xFFFFFFFF
        sha = hashlib.sha1(chip).hexdigest()
        ref_crc, ref_sha = MAME620[name]
        chips[name] = {
            'crc32': crc,
            'sha1': sha,
            'matches_reference': crc == ref_crc and sha == ref_sha,
        }
    return chips


def mame620_report(data):
    print('MAME hp620lx chip check (reference hashes only; do not download ROMs):')
    chips = chip_hashes(data)
    matched = 0
    for name in ('u1', 'u2', 'u3', 'u4'):
        if name not in chips:
            print('  %s: missing (a full 16 MiB dump is needed)' % name)
            continue
        chip = chips[name]
        matched += chip['matches_reference']
        print('  %s: crc32=0x%08X sha1=%s %s' %
              (name, chip['crc32'], chip['sha1'],
               'MATCH' if chip['matches_reference'] else 'differs'))
    if matched == 4:
        print('  all four chip halves match MAME hp620lx')
    elif matched:
        print('  %d of 4 chip halves match' % matched)


def check_bytes(data, require_marker=True, chips=False):
    """Structured form of verify_bytes(), for callers that consume results.

    'errors' are structural failures that make the image unusable.  The
    hpvga.dll marker is machine identity, not structure: it is an error only
    when require_marker is set.  Reference chip hashes are advisory and are
    returned separately in 'chips' when chips is true.
    """
    result = {
        'size': len(data),
        'ok': False,
        'errors': [],
        'header': None,
        'marker': None,
        'crc32': zlib.crc32(data) & 0xFFFFFFFF,
        'sha256': hashlib.sha256(data).hexdigest(),
        'chips': None,
    }
    if not data:
        result['errors'].append('empty file')
        return result
    if len(data) > FLASH_SIZE:
        result['errors'].append('larger than the 16 MB flash window')
    hit = find_rom_header(data)
    if hit is None:
        result['errors'].append('no Windows CE ROM header found')
    else:
        offset, load_pa, length, modules = hit
        result['header'] = {'offset': offset, 'load_pa': load_pa,
                            'length': length, 'modules': modules}
        if load_pa + length > FLASH_SIZE:
            result['errors'].append(
                'load_pa + length exceeds the 16 MB flash window')
    marker = data.find(b'hpvga.dll')
    if marker >= 0:
        result['marker'] = marker
    elif require_marker:
        result['errors'].append('no hpvga.dll marker (not a 620LX ROM?)')
    if chips:
        result['chips'] = chip_hashes(data)
    result['ok'] = not result['errors']
    return result


def verify_bytes(data, require_marker=True):
    result = check_bytes(data, require_marker)
    lines = ['size: %d (0x%08X)' % (result['size'], result['size'])]
    if not data:
        return False, lines + ['error: empty file'], result['errors']
    header = result['header']
    if header is not None:
        lines.append('header: offset=0x%08X load_pa=0x%08X length=0x%08X '
                     'modules=%d' % (header['offset'], header['load_pa'],
                                     header['length'], header['modules']))
    if result['marker'] is None:
        lines.append('hpvga.dll: not found')
    else:
        lines.append('hpvga.dll: found at 0x%08X' % result['marker'])
    lines.append('crc32: 0x%08X' % result['crc32'])
    lines.append('sha256: %s' % result['sha256'])
    return result['ok'], lines, result['errors']


def check_file(path, require_marker=True, chips=False):
    """Read path and return the structured check_bytes() result."""
    with open(path, 'rb') as f:
        data = f.read()
    return check_bytes(data, require_marker, chips)


def verify_file(path, require_marker=True, mame620=False):
    with open(path, 'rb') as f:
        data = f.read()
    ok, lines, errors = verify_bytes(data, require_marker)
    print('file: %s' % path)
    for line in lines:
        print(line)
    for error in errors:
        print('error: %s' % error)
    print('sh3emu: %s' % ('OK' if ok else 'REJECTED'))
    if mame620:
        mame620_report(data)
    return ok


def synthetic(size=4 << 20):
    data = bytearray(b'\xFF' * size)
    struct.pack_into('<IIIIIIII', data, 0,
                     0x80000100, 0x80001000, 0x80000000, 0x80000000 + size,
                     42, 0x8C000000, 0x8C010000, 0x8C100000)
    data[0x1000:0x1009] = b'hpvga.dll'
    return bytes(data)


def selftest():
    ok, lines, errors = verify_bytes(synthetic())
    assert ok, (lines, errors)
    assert any('header:' in line for line in lines)
    # Exact pass: the image ends at physlast.
    exact, _, ex = verify_bytes(synthetic(4 << 20))
    assert exact, ex
    # A 16 MB whole-window dump with 0xFF padding also passes.
    whole = synthetic() + b'\xFF' * ((16 << 20) - (4 << 20))
    ok, lines, errors = verify_bytes(whole)
    assert ok, (lines, errors)
    assert any('length=0x00400000' in line for line in lines), lines
    # No header.
    bad = bytearray(synthetic())
    struct.pack_into('<IIIIIIII', bad, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    ok, _, _ = verify_bytes(bytes(bad))
    assert not ok
    # Too big.
    ok, _, _ = verify_bytes(b'\xFF' * (FLASH_SIZE + 4))
    assert not ok
    # MAME chip split: build one 8 MB bank from two synthetic 4 MB chips.
    u1 = bytes((i * 7 + 1) & 0xFF for i in range(0x400000))
    u2 = bytes((i * 13 + 3) & 0xFF for i in range(0x400000))
    bank = bytearray(0x800000)
    bank[0::4] = u1[0::2]
    bank[1::4] = u1[1::2]
    bank[2::4] = u2[0::2]
    bank[3::4] = u2[1::2]
    chips = split_mame620(bytes(bank) + b'\xFF' * 0x800000)
    assert chips['u1'] == u1 and chips['u2'] == u2, 'MAME splitter'
    assert 'u3' in chips and 'u4' in chips
    print('selftest: PASS')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('dump', nargs='?', help='raw dump to check')
    ap.add_argument('--allow-missing-marker', action='store_true',
                    help='do not require hpvga.dll (for other machines)')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--mame620', action='store_true',
                    help='also compare the four chip halves with MAME reference '
                         'hashes (hashes only; do not download ROMs)')
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return 0
    if not args.dump:
        ap.error('give a dump or --selftest')
    return 0 if verify_file(args.dump, not args.allow_missing_marker,
                            args.mame620) else 1


if __name__ == '__main__':
    sys.exit(main())
