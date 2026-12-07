/*
 * Host test for the romdump620 core: a synthetic 16 MB flash, a fake
 * read-only mapper and an in-memory "card".  This does not test coredll;
 * it tests chunking, CRC, header detection, refusal to overwrite and
 * cleanup after failures.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "romdump.h"

#define TEST_SIZE	(16u << 20)
#define CHUNK		0x10000u

static rd_u8 *flash;
static rd_u32 flash_size;
static rd_u8 *bin_data;
static rd_u32 bin_len, bin_cap;
static rd_u8 txt_data[1024];
static rd_u32 txt_len;
static int bin_exists, txt_exists;
static int open_fail, close_fail;
static int map_fail_at, write_fail_at;
static int map_calls;

static const rd_u16 bin_path[] = L"\\Storage Card\\nk-hp620lx.bin";
static const rd_u16 txt_path[] = L"\\Storage Card\\nk-hp620lx.txt";

static void
put32(rd_u32 off, rd_u32 v)
{
	flash[off + 0] = (rd_u8)v;
	flash[off + 1] = (rd_u8)(v >> 8);
	flash[off + 2] = (rd_u8)(v >> 16);
	flash[off + 3] = (rd_u8)(v >> 24);
}

static int
fake_map(const void **p, rd_u32 pa, rd_u32 len)
{
	map_calls++;
	if (map_fail_at >= 0 && pa / CHUNK == (rd_u32)map_fail_at)
		return 0;
	if (pa > flash_size || len > flash_size - pa)
		return 0;
	*p = flash + pa;
	return 1;
}

static void
fake_unmap(const void *p, rd_u32 len)
{
	(void)p;
	(void)len;
}

static long
fake_open_new(const rd_u16 *path)
{
	if (path == bin_path) {
		if (open_fail || bin_exists)
			return -1;
		bin_exists = 1;
		bin_len = 0;
		return 1;
	}
	if (path == txt_path) {
		if (txt_exists)
			return -1;
		txt_exists = 1;
		txt_len = 0;
		return 2;
	}
	return -1;
}

static int
fake_write(long fd, const void *buf, rd_u32 len)
{
	const rd_u8 *p = buf;

	if (fd == 1) {
		if (write_fail_at >= 0 &&
		    bin_len / CHUNK == (rd_u32)write_fail_at)
			return 0;
		if (len > bin_cap - bin_len)
			return 0;
		memcpy(bin_data + bin_len, p, len);
		bin_len += len;
		return 1;
	}
	if (fd == 2) {
		if (len > sizeof txt_data - txt_len)
			return 0;
		memcpy(txt_data + txt_len, p, len);
		txt_len += len;
		return 1;
	}
	return 0;
}

static int
fake_flush(long fd)
{
	(void)fd;
	return 1;
}

static int
fake_close(long fd)
{
	(void)fd;
	return close_fail ? 0 : 1;
}

static void
fake_unlink(const rd_u16 *path)
{
	if (path == bin_path) {
		bin_exists = 0;
		bin_len = 0;
	} else if (path == txt_path) {
		txt_exists = 0;
		txt_len = 0;
	}
}

static const rd_ops ops = {
	fake_map, fake_unmap, fake_open_new, fake_write, fake_flush, fake_close,
	fake_unlink
};

static void
reset(void)
{
	rd_u32 i;

	bin_exists = txt_exists = 0;
	bin_len = txt_len = 0;
	open_fail = close_fail = 0;
	map_fail_at = write_fail_at = -1;
	map_calls = 0;
	for (i = 0; i < TEST_SIZE; i++)
		flash[i] = (rd_u8)(i * 31u + 7u);
	put32(0, 0x80000100u);	/* dll_first */
	put32(4, 0x80001000u);	/* dll_last */
	put32(8, 0x80000000u);	/* first: load at physical 0 */
	put32(12, 0x80400000u);	/* last: 4 MB span */
	put32(16, 42u);		/* modules */
	put32(20, 0x8C000000u);	/* ram_start */
	put32(24, 0x8C010000u);	/* ram_free */
	put32(28, 0x8C100000u);	/* ram_end */
	memcpy(flash + 0x1000, "hpvga.dll", 9);
}

static int
has_text(const char *needle)
{
	rd_u32 i, k, n = (rd_u32)strlen(needle);

	if (n == 0)
		return 1;
	for (i = 0; i + 2 * n <= txt_len; i += 2) {
		for (k = 0; k < n; k++)
			if (txt_data[i + 2 * k] != (rd_u8)needle[k] ||
			    txt_data[i + 2 * k + 1] != 0)
				break;
		if (k == n)
			return 1;
	}
	return 0;
}

static int
u16_has(const rd_u16 *s, const char *needle)
{
	rd_u32 i, k, n = (rd_u32)strlen(needle);

	for (i = 0; s[i]; i++) {
		for (k = 0; k < n && s[i + k] == (rd_u16)needle[k]; k++)
			;
		if (k == n)
			return 1;
	}
	return 0;
}

static int failures;

static void
check(int cond, const char *what)
{
	if (!cond) {
		printf("FAIL: %s\n", what);
		failures++;
	}
}

int
main(void)
{
	rd_result r;
	rd_u32 ref;
	int rc;

	flash = malloc(TEST_SIZE);
	flash_size = TEST_SIZE;
	bin_cap = TEST_SIZE + CHUNK;
	bin_data = malloc(bin_cap);
	if (flash == NULL || bin_data == NULL) {
		printf("FAIL: out of memory\n");
		return 1;
	}

	reset();
	rc = rd_dump(&ops, 0, TEST_SIZE, bin_path, txt_path, &r);
	ref = rd_crc32(flash, TEST_SIZE, 0xFFFFFFFFu) ^ 0xFFFFFFFFu;
	check(rc == RD_OK, "normal dump succeeds");
	check(r.size == TEST_SIZE, "reported size");
	check(r.crc == ref, "CRC matches bitwise reference");
	check(bin_len == TEST_SIZE, "file length");
	check(memcmp(bin_data, flash, TEST_SIZE) == 0, "file contents");
	check(r.header_ok == 1, "header found");
	check(r.header_offset == 0, "header offset");
	check(r.header_span == 0x00400000u, "header span");
	check(r.header_modules == 42u, "header modules");
	check(r.txt_written == 1, "report written");
	check(has_text("crc32=0x"), "report has CRC");
	check(has_text("header=OK"), "report has header");
	check(txt_len >= 2 && txt_len % 2 == 0 &&
	    txt_data[txt_len - 2] == '\n' && txt_data[txt_len - 1] == 0,
	    "report ends with a newline unit");

	reset();
	memset(flash, 0xFF, 0x200000);
	put32(0x200000, 0x80200100u);
	put32(0x200004, 0x80201000u);
	put32(0x200008, 0x80200000u);
	put32(0x20000c, 0x80600000u);
	put32(0x200010, 7u);
	put32(0x200014, 0x8C000000u);
	put32(0x200018, 0x8C010000u);
	put32(0x20001c, 0x8C100000u);
	memcpy(flash + 0x201000, "hpvga.dll", 9);
	rc = rd_dump(&ops, 0, TEST_SIZE, bin_path, txt_path, &r);
	check(rc == RD_OK, "non-zero header start dumps");
	check(r.header_ok == 1, "non-zero header found");
	check(r.header_offset == 0x200000u, "non-zero header offset");
	check(r.header_span == 0x00400000u, "non-zero header span");

	reset();
	open_fail = 1;
	rc = rd_dump(&ops, 0, TEST_SIZE, bin_path, txt_path, &r);
	check(rc == RD_ERR_OPEN, "open failure reported");
	check(bin_len == 0, "no bytes written on open failure");

	reset();
	map_fail_at = 3;
	rc = rd_dump(&ops, 0, TEST_SIZE, bin_path, txt_path, &r);
	check(rc == RD_ERR_MAP, "map failure reported");
	check(!bin_exists, "partial file removed after map failure");

	reset();
	write_fail_at = 3;
	rc = rd_dump(&ops, 0, TEST_SIZE, bin_path, txt_path, &r);
	check(rc == RD_ERR_WRITE, "write failure reported");
	check(!bin_exists, "partial file removed after write failure");

	reset();
	close_fail = 1;
	rc = rd_dump(&ops, 0, TEST_SIZE, bin_path, txt_path, &r);
	check(rc == RD_ERR_CLOSE, "close failure reported");
	check(!bin_exists, "partial file removed after close failure");

	reset();
	memset(flash, 0, 0x100);
	rc = rd_dump(&ops, 0, TEST_SIZE, bin_path, txt_path, &r);
	check(rc == RD_OK, "headerless dump still succeeds");
	check(r.header_ok == 0, "missing header reported");
	check(has_text("header=NONE"), "report says header missing");

	{
		rd_u16 msg[256];
		rd_u32 n = rd_error(RD_ERR_WRITE, 0x1234u, msg, 256);
		check(n > 0, "error message length");
		check(n < 256 && msg[n] == 0, "error message terminated");
		check(u16_has(msg, "No ROM was written."), "error text");
	}

	{
		rd_result rr;
		rd_u16 msg[256];
		memset(&rr, 0, sizeof rr);
		rr.size = 0xFFFFFFFFu;
		rr.crc = 0x89ABCDEFu;
		rd_report(&rr, bin_path, msg, 256);
		check(u16_has(msg, "4294967295"), "decimal u32 max");
		check(u16_has(msg, "0x89ABCDEF"), "hex CRC");
		check(u16_has(msg, "header=NONE"), "report header NONE");
	}

	printf("%s (%d failures, %d map calls last run)\n",
	    failures ? "FAIL" : "PASS", failures, map_calls);
	free(flash);
	free(bin_data);
	return failures ? 1 : 0;
}
