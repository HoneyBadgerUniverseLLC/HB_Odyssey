/*
 * Offline end-to-end test for romdump620.exe.
 *
 * Loads the PE at its image base, patches the coredll IAT to SH3 stubs that
 * trap into this host program, then runs the real SH3 code on sh3-emu's CPU
 * core against a synthetic 16 MB flash and an in-memory card.  No CE needed.
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "core/sh3.h"

#define RAM_SIZE	(64u << 20)
#define STACK_TOP	0x03F00000u
#define MAP_BASE	0x03000000u
#define STUB_BASE	0x00020000u
#define TRAPA_API	0x21
#define TEST_SIZE	(16u << 20)
#define CHUNK		0x10000u

enum {
	API_SetKMode = 0,
	API_VirtualAlloc,
	API_VirtualFree,
	API_VirtualCopy,
	API_CreateFileW,
	API_WriteFile,
	API_FlushFileBuffers,
	API_CloseHandle,
	API_DeleteFileW,
	API_GetFileAttributesW,
	API_GetLastError,
	API_MessageBoxW,
	API_ExitThread,
	API_COUNT
};

static const char *const api_names[API_COUNT] = {
	"SetKMode", "VirtualAlloc", "VirtualFree", "VirtualCopy",
	"CreateFileW", "WriteFile", "FlushFileBuffers", "CloseHandle",
	"DeleteFileW", "GetFileAttributesW", "GetLastError", "MessageBoxW",
	"ExitThread"
};

typedef struct {
	sh3_cpu_t cpu;
	uint8_t *ram;
	uint8_t *flash;
	uint8_t *bin;
	uint32_t bin_len, bin_cap;
	uint8_t *txt;
	uint32_t txt_len, txt_cap;
	char message[1024];
	char text[1024];
	bool exited, faulted;
	uint32_t fault_code, fault_pc;
} runner_t;

static runner_t runner;

static uint32_t
rd32(const uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8 |
	    (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

static uint16_t
rd16(const uint8_t *p)
{
	return (uint16_t)(p[0] | p[1] << 8);
}

static void
say16(char *out, size_t cap, const uint16_t *p)
{
	size_t i;

	for (i = 0; i + 1 < cap && p[i]; i++)
		out[i] = (char)(p[i] & 0x7F);
	out[i] = 0;
}

static int
api_id(const char *name)
{
	int i;

	for (i = 0; i < API_COUNT; i++)
		if (strcmp(name, api_names[i]) == 0)
			return i;
	return -1;
}

static bool
load_pe(const char *path)
{
	FILE *f = fopen(path, "rb");
	uint8_t *file;
	long size;
	uint32_t e, opt, image_base, entry, import_rva, desc;
	uint16_t nsec, optsz;
	int i;

	if (f == NULL)
		return false;
	fseek(f, 0, SEEK_END);
	size = ftell(f);
	fseek(f, 0, SEEK_SET);
	file = malloc((size_t)size);
	if (file == NULL || fread(file, 1, (size_t)size, f) != (size_t)size) {
		fclose(f);
		free(file);
		return false;
	}
	fclose(f);
	if (size < 0x100 || memcmp(file, "MZ", 2) != 0) {
		free(file);
		return false;
	}
	e = rd32(file + 0x3C);
	if (e + 24 > (uint32_t)size || memcmp(file + e, "PE\0\0", 4) != 0) {
		free(file);
		return false;
	}
	opt = e + 24;
	image_base = rd32(file + opt + 28);
	entry = image_base + rd32(file + opt + 16);
	nsec = rd16(file + e + 6);
	optsz = rd16(file + e + 20);
	for (i = 0; i < nsec; i++) {
		uint32_t s = opt + optsz + (uint32_t)i * 40;
		uint32_t vs = rd32(file + s + 8);
		uint32_t va = image_base + rd32(file + s + 12);
		uint32_t rs = rd32(file + s + 16);
		uint32_t ro = rd32(file + s + 20);

		if (va >= RAM_SIZE || vs > RAM_SIZE - va) {
			free(file);
			return false;
		}
		memset(runner.ram + va, 0, vs);
		if (rs > vs)
			rs = vs;
		if (ro + rs > (uint32_t)size) {
			free(file);
			return false;
		}
		memcpy(runner.ram + va, file + ro, rs);
	}
	import_rva = rd32(file + opt + 96 + 8);
	desc = image_base + import_rva;
	while (desc + 20 <= RAM_SIZE) {
		uint32_t ilt_rva = rd32(runner.ram + desc);
		uint32_t name_rva = rd32(runner.ram + desc + 12);
		uint32_t iat_rva = rd32(runner.ram + desc + 16);
		uint32_t ilt, iat, *lookup, *address, k;

		if (name_rva == 0)
			break;
		if (ilt_rva == 0 || iat_rva == 0 || name_rva >= image_base ||
		    ilt_rva >= image_base || iat_rva >= image_base) {
			fprintf(stderr, "import descriptor is not RVA-based\n");
			free(file);
			return false;
		}
		ilt = image_base + ilt_rva;
		iat = image_base + iat_rva;
		lookup = (uint32_t *)(runner.ram + ilt);
		address = (uint32_t *)(runner.ram + iat);
		for (k = 0; lookup[k] != 0 && ilt + (k + 1) * 4 < RAM_SIZE; k++) {
			uint32_t va;
			int id;

			if (lookup[k] >= image_base) {
				fprintf(stderr, "import entry is not RVA-based\n");
				free(file);
				return false;
			}
			va = image_base + lookup[k];
			if (va + 2 >= RAM_SIZE)
				break;
			id = api_id((const char *)(runner.ram + va + 2));
			if (id < 0) {
				fprintf(stderr, "unknown import at %08x\n", va);
				free(file);
				return false;
			}
			address[k] = STUB_BASE + (uint32_t)id * 8;
		}
		desc += 20;
	}
	free(file);
	runner.cpu.pc = entry;
	runner.cpu.r[15] = STACK_TOP;
	return true;
}

static void
install_stubs(void)
{
	int id;

	for (id = 0; id < API_COUNT; id++) {
		uint16_t *s = (uint16_t *)(runner.ram + STUB_BASE +
		    (uint32_t)id * 8);
		s[0] = (uint16_t)(0xE300 | id);	/* mov #id, r3 */
		s[1] = 0xC321;			/* trapa #0x21 */
		s[2] = 0x000B;			/* rts */
		s[3] = 0x0009;			/* nop */
	}
}

static bool
on_trapa(void *context, uint32_t number)
{
	runner_t *r = context;
	sh3_cpu_t *cpu = &r->cpu;
	uint32_t id = cpu->r[3];

	if (number != TRAPA_API)
		return false;
	switch (id) {
	case API_SetKMode:
		cpu->r[0] = 0;
		break;
	case API_VirtualAlloc:
		cpu->r[0] = MAP_BASE;
		break;
	case API_VirtualFree:
		cpu->r[0] = 1;
		break;
	case API_VirtualCopy: {
		uint32_t dest = cpu->r[4], pa = cpu->r[5] << 8;
		uint32_t len = cpu->r[6];

		if (pa >= TEST_SIZE || len > TEST_SIZE - pa ||
		    dest >= RAM_SIZE || len > RAM_SIZE - dest) {
			cpu->r[0] = 0;
			break;
		}
		memcpy(r->ram + dest, r->flash + pa, len);
		cpu->r[0] = 1;
		break;
	}
	case API_CreateFileW: {
		const uint16_t *p = (const uint16_t *)(r->ram + cpu->r[4]);
		char path[128];

		say16(path, sizeof path, p);
		if (strstr(path, "nk-hp620lx.bin") != NULL)
			cpu->r[0] = 1;
		else if (strstr(path, "nk-hp620lx.txt") != NULL)
			cpu->r[0] = 2;
		else
			cpu->r[0] = (uint32_t)-1;
		break;
	}
	case API_WriteFile: {
		uint32_t fd = cpu->r[4], buf = cpu->r[5], len = cpu->r[6];
		uint32_t written = cpu->r[7];

		if (buf >= RAM_SIZE || len > RAM_SIZE - buf) {
			cpu->r[0] = 0;
			break;
		}
		if (fd == 1 && len <= r->bin_cap - r->bin_len) {
			memcpy(r->bin + r->bin_len, r->ram + buf, len);
			r->bin_len += len;
		} else if (fd == 2 && len <= r->txt_cap - r->txt_len) {
			memcpy(r->txt + r->txt_len, r->ram + buf, len);
			r->txt_len += len;
		} else {
			cpu->r[0] = 0;
			break;
		}
		if (written < RAM_SIZE)
			*(uint32_t *)(r->ram + written) = len;
		cpu->r[0] = 1;
		break;
	}
	case API_FlushFileBuffers:
	case API_CloseHandle:
	case API_DeleteFileW:
		cpu->r[0] = 1;
		break;
	case API_GetFileAttributesW:
		cpu->r[0] = 0xFFFFFFFFu;
		break;
	case API_GetLastError:
		cpu->r[0] = 0;
		break;
	case API_MessageBoxW: {
		const uint16_t *p = (const uint16_t *)(r->ram + cpu->r[5]);
		uint32_t type = cpu->r[7];

		say16(r->message, sizeof r->message, p);
		cpu->r[0] = (type & 4) ? 6 : 1;
		break;
	}
	case API_ExitThread:
		r->exited = true;
		cpu->yield = true;
		cpu->r[0] = 0;
		break;
	default:
		cpu->r[0] = 0;
		break;
	}
	return true;
}

static bool
bus_read(void *context, uint32_t pa, int size, uint32_t *value)
{
	(void)context;
	(void)pa;
	(void)size;
	*value = 0;
	return false;
}

static bool
bus_write(void *context, uint32_t pa, int size, uint32_t value)
{
	(void)context;
	(void)pa;
	(void)size;
	(void)value;
	return false;
}

static uint8_t *
bus_fetch_page(void *context, uint32_t pa)
{
	(void)context;
	(void)pa;
	return NULL;
}

static void
on_exception(void *context, uint32_t code, uint32_t pc, bool user)
{
	runner_t *r = context;

	(void)user;
	if (r->faulted)
		return;
	r->faulted = true;
	r->fault_code = code;
	r->fault_pc = pc;
	r->cpu.yield = true;
}

static void
build_flash(void)
{
	uint32_t i;

	runner.flash = malloc(TEST_SIZE);
	runner.bin_cap = TEST_SIZE + CHUNK;
	runner.bin = malloc(runner.bin_cap);
	runner.txt_cap = 4096;
	runner.txt = malloc(runner.txt_cap);
	if (runner.flash == NULL || runner.bin == NULL ||
	    runner.txt == NULL) {
		fprintf(stderr, "out of memory\n");
		exit(2);
	}
	for (i = 0; i < TEST_SIZE; i++)
		runner.flash[i] = (uint8_t)(i * 31u + 7u);
#define PUT32(off, v) do { \
	runner.flash[(off)] = (uint8_t)(v); \
	runner.flash[(off) + 1] = (uint8_t)((v) >> 8); \
	runner.flash[(off) + 2] = (uint8_t)((v) >> 16); \
	runner.flash[(off) + 3] = (uint8_t)((v) >> 24); \
} while (0)
	PUT32(0, 0x80000100u);
	PUT32(4, 0x80001000u);
	PUT32(8, 0x80000000u);
	PUT32(12, 0x80400000u);
	PUT32(16, 42u);
	PUT32(20, 0x8C000000u);
	PUT32(24, 0x8C010000u);
	PUT32(28, 0x8C100000u);
#undef PUT32
	memcpy(runner.flash + 0x1000, "hpvga.dll", 9);
}

int
main(int argc, char **argv)
{
	const char *path = argc > 1 ? argv[1] : "romdump620.exe";
	static sh3_debug_t debug;
	int failures = 0;

	memset(&runner, 0, sizeof runner);
	runner.ram = calloc(1, RAM_SIZE);
	if (runner.ram == NULL) {
		fprintf(stderr, "out of memory\n");
		return 2;
	}
	build_flash();
	runner.cpu.bus = (sh3_bus_t){
		&runner, bus_read, bus_write, bus_fetch_page, runner.ram, 0,
		RAM_SIZE
	};
	runner.cpu.on_trapa = on_trapa;
	debug = (sh3_debug_t){ .context = &runner,
	    .exception = on_exception, .every = false };
	runner.cpu.debug = &debug;
	sh3_reset(&runner.cpu);
	if (!load_pe(path)) {
		fprintf(stderr, "%s: cannot load PE\n", path);
		return 2;
	}
	install_stubs();
	sh3_set_sr(&runner.cpu, 0);
	sh3_run(&runner.cpu, 4000000000ull);

	if (runner.faulted) {
		fprintf(stderr, "FAIL: exception %03x at %08x\n",
		    runner.fault_code, runner.fault_pc);
		failures++;
	}
	if (!runner.exited)
		failures++;
	if (runner.bin_len != TEST_SIZE) {
		fprintf(stderr, "FAIL: bin length %u\n", runner.bin_len);
		failures++;
	}
	if (runner.bin_len == TEST_SIZE &&
	    memcmp(runner.bin, runner.flash, TEST_SIZE) != 0) {
		fprintf(stderr, "FAIL: dump contents differ\n");
		failures++;
	}
	if (strstr(runner.message, "sh3-romdump620: OK") == NULL) {
		fprintf(stderr, "FAIL: final message: %s\n", runner.message);
		failures++;
	}
	if (runner.txt_len > 0) {
		say16(runner.text, sizeof runner.text,
		    (const uint16_t *)runner.txt);
		if (strstr(runner.text, "header=OK") == NULL ||
		    strstr(runner.text, "crc32=0x") == NULL) {
			fprintf(stderr, "FAIL: sidecar: %s\n", runner.text);
			failures++;
		}
	} else {
		fprintf(stderr, "FAIL: no sidecar\n");
		failures++;
	}
	if (failures == 0)
		printf("PASS: PE ran %u bytes, message: %s\n", runner.bin_len,
		    runner.message);
	else
		printf("FAIL: %d\n", failures);
	return failures ? 1 : 0;
}
