# Cross-build with binutils configured for --target=sh-unknown-pe
# (pei-shl).  The SH3 C compiler comes from the NetBSD toolchain; its ELF
# assembly is rewritten by elf2peasm.py before the PE assembler sees it.
#
# Examples:
#   make SHCC=~/netbsd-dev/tools/bin/shle--netbsdelf-gcc \
#        AS=/path/to/sh-unknown-pe-as LD=/path/to/sh-unknown-pe-ld
#   make host_test && ./host_test
#   python3 verify_dump.py --selftest

PYTHON		?= python3
HOSTCC		?= cc
SHCC		?= shle--netbsdelf-gcc
AS		?= sh-unknown-pe-as
LD		?= sh-unknown-pe-ld

CFLAGS		= -m3 -O2 -std=c11 -ffreestanding -fno-builtin \
		  -fno-stack-protector -fno-asynchronous-unwind-tables \
		  -fno-dwarf2-cfi-asm -fno-common -fno-pic -fshort-wchar \
		  -fno-reorder-functions -Wall -Wextra
LDFLAGS		= -e _start --subsystem windows \
		  --major-subsystem-version 2 --minor-subsystem-version 0 \
		  --image-base 0x10000 --stack 0x10000 --heap 0x100000 \
		  --disable-auto-import --disable-runtime-pseudo-reloc

OBJS		= crt0.o romdump.o ce_main.o coredll_imports.o
SH3SRC		= ../../upstream/src/core/sh3.c \
		  ../../upstream/src/core/sh3_dsp.c

all: romdump620.exe

romdump620.exe: $(OBJS) fix_imports.py
	$(LD) $(LDFLAGS) -o $@ $(OBJS)
	$(PYTHON) fix_imports.py $@

romdump.s: romdump.c romdump.h
	$(SHCC) $(CFLAGS) -S -o $@ $<

romdump_pe.s: romdump.s elf2peasm.py
	$(PYTHON) elf2peasm.py $< $@

romdump.o: romdump_pe.s
	$(AS) -o $@ $<

ce_main.s: ce_main.c romdump.h
	$(SHCC) $(CFLAGS) -S -o $@ $<

ce_main_pe.s: ce_main.s elf2peasm.py
	$(PYTHON) elf2peasm.py $< $@

ce_main.o: ce_main_pe.s
	$(AS) -o $@ $<

crt0.o: crt0.S
	$(AS) -o $@ $<

coredll_imports.o: coredll_imports.S
	$(AS) -o $@ $<

host_test: host_test.c romdump.c romdump.h
	$(HOSTCC) -std=c11 -O2 -fshort-wchar -Wall -Wextra -o $@ \
	    host_test.c romdump.c

pe_run: pe_run.c romdump620.exe $(SH3SRC)
	$(HOSTCC) -std=c11 -O2 -I../../upstream/src -o $@ pe_run.c $(SH3SRC)

emu-test: pe_run
	./pe_run romdump620.exe

test: host_test emu-test
	./host_test
	$(PYTHON) verify_dump.py --selftest

clean:
	rm -f romdump620.exe host_test pe_run $(OBJS) romdump.s \
	    romdump_pe.s ce_main.s ce_main_pe.s

.PHONY: all test clean
