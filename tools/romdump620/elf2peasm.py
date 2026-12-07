#!/usr/bin/env python3
"""Rewrite GCC SH3 ELF assembly so binutils' pei-shl assembler accepts it.

The SH3 compiler in the NetBSD tree emits ELF directives (.cfi_*, .type,
.size, .local, .eh_frame, ...).  The PE assembler has a COFF syntax and no
CFI support, so drop those and fold GCC's section suffixes onto the PE
sections.
"""
import re
import sys

SECTION = re.compile(r'^\s*\.section\s+([^,\s]+)')
PLAIN = re.compile(r'^\s*\.(text|data|bss)\s*$')
DROP = re.compile(r'^\.(eh_frame|note|comment|debug|gnu|stab|gcc_except_table'
                  r'|init_array|fini_array|ctors|dtors)')
MAP = (
    (re.compile(r'^\.text(\..*)?$'), '.text'),
    (re.compile(r'^\.rodata(\..*)?$'), '.rdata'),
    (re.compile(r'^\.data(\..*)?$'), '.data'),
    (re.compile(r'^\.bss(\..*)?$'), '.bss'),
)
DROP_LINE = re.compile(r'^\s*\.(cfi_|type\s|size\s|local\s|ident\s|loc\s'
                       r'|file\s|addrsig)')
COMM = re.compile(r'^(\s*\.comm\s+[^,]+,\s*[^,]+)\s*,\s*\d+\s*$')


def convert(src, dst):
    out = []
    dropping = False
    with open(src, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = SECTION.match(line)
            if m:
                name = m.group(1)
                dropping = bool(DROP.match(name))
                if dropping:
                    continue
                for pat, repl in MAP:
                    if pat.match(name):
                        out.append('\t.section\t%s\n' % repl)
                        break
                else:
                    out.append(line)
                continue
            if PLAIN.match(line):
                dropping = False
                out.append(line)
                continue
            if dropping:
                continue
            if DROP_LINE.match(line):
                continue
            c = COMM.match(line)
            if c:
                out.append(c.group(1) + '\n')
                continue
            out.append(line)
    with open(dst, 'w', encoding='utf-8') as f:
        f.write(''.join(out))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('usage: elf2peasm.py IN.s OUT.s')
    convert(sys.argv[1], sys.argv[2])
