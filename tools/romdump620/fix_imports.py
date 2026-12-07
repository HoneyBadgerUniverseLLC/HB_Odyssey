#!/usr/bin/env python3
"""Convert hand-written PE import fields from VAs to RVAs.

binutils' pei-shl assembler cannot emit the RVA relocation for SH (it hits an
internal error), and a plain `.long symbol` resolves to the symbol's VA.  The
PE import directory, the lookup table and the initial address-table entries
must be RVAs, as dlltool-generated import libraries are.  This step rewrites
them after linking and refuses to touch a file that does not look right.
"""
import struct
import sys

IMAGE_BASE_OFF = 28
DATA_DIR_OFF = 96      # PE32
IMPORT_DIR = 1
SECTION_SIZE = 40


def le32(data, off):
    return struct.unpack_from('<I', data, off)[0]


def put32(data, off, value):
    struct.pack_into('<I', data, off, value & 0xFFFFFFFF)


def fix(path):
    data = bytearray(open(path, 'rb').read())
    e = le32(data, 0x3C)
    if data[e:e + 4] != b'PE\0\0':
        raise SystemExit('%s: not a PE file' % path)
    opt = e + 24
    image_base = le32(data, opt + IMAGE_BASE_OFF)
    if struct.unpack_from('<H', data, opt)[0] != 0x10B:
        raise SystemExit('%s: not PE32' % path)
    nsec = struct.unpack_from('<H', data, e + 6)[0]
    optsz = struct.unpack_from('<H', data, e + 20)[0]
    sections = []
    for i in range(nsec):
        off = opt + optsz + i * SECTION_SIZE
        vs, va, rs, ro = struct.unpack_from('<IIII', data, off + 8)
        sections.append((va, max(vs, rs), ro))

    def file_offset(rva):
        for va, size, ro in sections:
            if va <= rva < va + size:
                return ro + (rva - va)
        raise SystemExit('%s: RVA %#x is outside the sections' % (path, rva))

    def as_rva(value):
        return value - image_base if value >= image_base else value

    import_rva = le32(data, opt + DATA_DIR_OFF + IMPORT_DIR * 8)
    if import_rva == 0:
        raise SystemExit('%s: no import directory' % path)
    desc = file_offset(import_rva)
    count = 0
    while True:
        ilt, stamp, chain, name, iat = struct.unpack_from('<IIIII', data,
            desc)
        if name == 0:
            break
        ilt_rva, name_rva, iat_rva = as_rva(ilt), as_rva(name), as_rva(iat)
        if not (0 < ilt_rva < image_base and 0 < name_rva < image_base and
                0 < iat_rva < image_base):
            raise SystemExit('%s: bad import descriptor at %#x' % (path, desc))
        put32(data, desc, ilt_rva)
        put32(data, desc + 12, name_rva)
        put32(data, desc + 16, iat_rva)
        for table in (ilt_rva, iat_rva):
            p = file_offset(table)
            while True:
                value = le32(data, p)
                if value == 0:
                    break
                value = as_rva(value)
                if not (0 < value < image_base):
                    raise SystemExit('%s: bad import entry at %#x' %
                                     (path, p))
                put32(data, p, value)
                p += 4
        count += 1
        desc += 20
    if count == 0:
        raise SystemExit('%s: empty import directory' % path)

    # Drop relocations on the import fields we just made RVAs.  Left in,
    # a relocated image would add the load delta to those RVAs.  Other
    # relocations stay, so code and data pointers still relocate.
    idata_va, idata_size = 0, 0
    for va, size, ro in sections:
        if va <= import_rva < va + size:
            idata_va, idata_size = va, size
            break
    reloc_rva = le32(data, opt + DATA_DIR_OFF + 5 * 8)
    reloc_size = le32(data, opt + DATA_DIR_OFF + 5 * 8 + 4)
    if reloc_rva and reloc_size:
        p, end = file_offset(reloc_rva), file_offset(reloc_rva) + reloc_size
        pages, index = [], {}
        while p + 8 <= end:
            page, block = le32(data, p), le32(data, p + 4)
            if block < 8 or p + block > end:
                break
            for i in range((block - 8) // 2):
                word = struct.unpack_from('<H', data, p + 8 + i * 2)[0]
                fixup = page + (word & 0xFFF)
                if idata_va <= fixup < idata_va + idata_size:
                    continue
                if page not in index:
                    index[page] = len(pages)
                    pages.append([page, []])
                pages[index[page]][1].append(word)
            p += block
        rebuilt = bytearray()
        for page, words in pages:
            rebuilt += struct.pack('<II', page, 8 + len(words) * 2)
            for word in words:
                rebuilt += struct.pack('<H', word)
        if len(rebuilt) > reloc_size:
            raise SystemExit('%s: rebuilt .reloc is too large' % path)
        data[file_offset(reloc_rva):file_offset(reloc_rva) + reloc_size] = (
            bytes(rebuilt) + b'\0' * (reloc_size - len(rebuilt)))
        if rebuilt:
            put32(data, opt + DATA_DIR_OFF + 5 * 8 + 4, len(rebuilt))
        else:
            put32(data, opt + DATA_DIR_OFF + 5 * 8, 0)
            put32(data, opt + DATA_DIR_OFF + 5 * 8 + 4, 0)

    put32(data, opt + 64, 0)  # PE checksum: not used, and now stale
    with open(path, 'wb') as f:
        f.write(data)
    print('%s: %d import descriptor(s) converted to RVAs' % (path, count))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: fix_imports.py EXE')
    fix(sys.argv[1])
