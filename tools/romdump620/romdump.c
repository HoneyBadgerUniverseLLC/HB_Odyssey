#include "romdump.h"

#define RD_CHUNK	0x10000u
#define RD_AREA_MASK	0x1FFFFFFFu
#define RD_KSEG_MASK	0xE0000000u
#define RD_KSEG0	0x80000000u
#define RD_KSEG1	0xA0000000u
#define RD_MIN_SPAN	0x00100000u
#define RD_MAX_MODULES	1024u
#define RD_HEADER_SIZE	0x54u
#define RD_CRC_POLY	0xEDB88320u

static rd_u32
le32(const rd_u8 *p)
{
	return (rd_u32)p[0] | ((rd_u32)p[1] << 8) |
	    ((rd_u32)p[2] << 16) | ((rd_u32)p[3] << 24);
}

static int
kernel_address(rd_u32 address)
{
	rd_u32 segment = address & RD_KSEG_MASK;

	return segment == RD_KSEG0 || segment == RD_KSEG1;
}

/*
 * Match the header rule sh3emu uses, but only for a dump that starts at
 * physical 0: the header's load address must have a zero physical part.
 */
static int
scan_header(const rd_u8 *p, rd_u32 len, rd_u32 base, rd_u32 total,
    rd_result *out)
{
	rd_u32 o;

	for (o = 0; o + RD_HEADER_SIZE <= len; o += 4) {
		rd_u32 first = le32(p + o + 8);
		rd_u32 last = le32(p + o + 12);
		rd_u32 span, start, dll_first, dll_last, modules;
		rd_u32 ram_start, ram_free, ram_end;

		if (!kernel_address(first))
			continue;
		if (last <= first)
			continue;
		span = last - first;
		start = first & RD_AREA_MASK;
		if (span < RD_MIN_SPAN || start + span > total)
			continue;
		if (base + o < start)
			continue;
		if (base + o + RD_HEADER_SIZE > start + span)
			continue;

		dll_first = le32(p + o);
		dll_last = le32(p + o + 4);
		modules = le32(p + o + 16);
		ram_start = le32(p + o + 20);
		ram_free = le32(p + o + 24);
		ram_end = le32(p + o + 28);

		if (!(dll_first < dll_last))
			continue;
		if (modules == 0 || modules > RD_MAX_MODULES)
			continue;
		if (!kernel_address(ram_start))
			continue;
		if (!(ram_start <= ram_free && ram_free < ram_end))
			continue;

		out->header_offset = base + o;
		out->header_span = span;
		out->header_modules = modules;
		out->header_ok = 1;
		return 1;
	}
	return 0;
}

rd_u32
rd_crc32(const rd_u8 *p, rd_u32 len, rd_u32 crc)
{
	rd_u32 i;
	int k;

	for (i = 0; i < len; i++) {
		crc ^= p[i];
		for (k = 0; k < 8; k++)
			crc = (crc & 1) ? (crc >> 1) ^ RD_CRC_POLY : crc >> 1;
	}
	return crc;
}

static rd_u32
crc_table_step(const rd_u32 *table, rd_u32 crc, const rd_u8 *p, rd_u32 len)
{
	rd_u32 i;

	for (i = 0; i < len; i++)
		crc = table[(crc ^ p[i]) & 0xFFu] ^ (crc >> 8);
	return crc;
}

static rd_u32
div10(rd_u32 x)
{
	rd_u32 q = 0, r = 0;
	int i;

	for (i = 31; i >= 0; i--) {
		r = (r << 1) | ((x >> i) & 1u);
		if (r >= 10) {
			r -= 10;
			q |= 1u << i;
		}
	}
	return q;
}

static rd_u32
put_s(rd_u16 *b, rd_u32 n, rd_u32 cap, const rd_u16 *s)
{
	while (*s && n + 1 < cap)
		b[n++] = *s++;
	b[n] = 0;
	return n;
}

static rd_u32
put_c(rd_u16 *b, rd_u32 n, rd_u32 cap, rd_u16 c)
{
	if (n + 1 < cap)
		b[n++] = c;
	b[n] = 0;
	return n;
}

static rd_u32
put_hex(rd_u16 *b, rd_u32 n, rd_u32 cap, rd_u32 v, int digits)
{
	int shift;

	for (shift = (digits - 1) * 4; shift >= 0; shift -= 4) {
		rd_u32 d = (v >> shift) & 0xFu;
		rd_u16 c = (rd_u16)(d < 10 ? '0' + d : 'A' + d - 10);

		n = put_c(b, n, cap, c);
	}
	return n;
}

static rd_u32
put_dec(rd_u16 *b, rd_u32 n, rd_u32 cap, rd_u32 v)
{
	rd_u16 digits[10];
	int count = 0;

	if (v == 0)
		return put_c(b, n, cap, '0');
	while (v != 0) {
		digits[count++] = (rd_u16)('0' + (v - div10(v) * 10));
		v = div10(v);
	}
	while (count > 0)
		n = put_c(b, n, cap, digits[--count]);
	return n;
}

rd_u32
rd_report(const rd_result *r, const rd_u16 *bin_path, rd_u16 *buf, rd_u32 cap)
{
	rd_u32 n = 0;

	if (cap == 0)
		return 0;
	buf[0] = 0;
	n = put_s(buf, n, cap, (const rd_u16 *)L"sh3-romdump620: OK\n");
	n = put_s(buf, n, cap, (const rd_u16 *)L"bin=");
	n = put_s(buf, n, cap, bin_path);
	n = put_c(buf, n, cap, '\n');
	n = put_s(buf, n, cap, (const rd_u16 *)L"size=0x");
	n = put_hex(buf, n, cap, r->size, 8);
	n = put_s(buf, n, cap, (const rd_u16 *)L" (");
	n = put_dec(buf, n, cap, r->size);
	n = put_s(buf, n, cap, (const rd_u16 *)L" bytes)\n");
	n = put_s(buf, n, cap, (const rd_u16 *)L"crc32=0x");
	n = put_hex(buf, n, cap, r->crc, 8);
	n = put_c(buf, n, cap, '\n');
	if (r->header_ok) {
		n = put_s(buf, n, cap, (const rd_u16 *)L"header=OK offset=0x");
		n = put_hex(buf, n, cap, r->header_offset, 8);
		n = put_s(buf, n, cap, (const rd_u16 *)L" span=0x");
		n = put_hex(buf, n, cap, r->header_span, 8);
		n = put_s(buf, n, cap, (const rd_u16 *)L" modules=");
		n = put_dec(buf, n, cap, r->header_modules);
		n = put_c(buf, n, cap, '\n');
	} else {
		n = put_s(buf, n, cap, (const rd_u16 *)L"header=NONE\n");
	}
	return n;
}

rd_u32
rd_error(int code, rd_u32 last_error, rd_u16 *buf, rd_u32 cap)
{
	rd_u32 n = 0;
	int shown = code;

	if (cap == 0)
		return 0;
	buf[0] = 0;
	n = put_s(buf, n, cap, (const rd_u16 *)L"sh3-romdump620: FAILED\n");
	n = put_s(buf, n, cap, (const rd_u16 *)L"code=");
	if (shown < 0) {
		n = put_c(buf, n, cap, '-');
		shown = -shown;
	}
	n = put_dec(buf, n, cap, (rd_u32)shown);
	n = put_c(buf, n, cap, '\n');
	n = put_s(buf, n, cap, (const rd_u16 *)L"last_error=0x");
	n = put_hex(buf, n, cap, last_error, 8);
	n = put_c(buf, n, cap, '\n');
	switch (code) {
	case RD_ERR_MAP:
		n = put_s(buf, n, cap,
		    (const rd_u16 *)L"cannot map physical flash read-only\n");
		break;
	case RD_ERR_OPEN:
		n = put_s(buf, n, cap,
		    (const rd_u16 *)L"cannot create the output file "
		    L"(does it already exist?)\n");
		break;
	case RD_ERR_WRITE:
		n = put_s(buf, n, cap,
		    (const rd_u16 *)L"write failed (is the card full or "
		    L"write-protected?)\n");
		break;
	case RD_ERR_CLOSE:
		n = put_s(buf, n, cap, (const rd_u16 *)L"close failed\n");
		break;
	default:
		break;
	}
	n = put_s(buf, n, cap,
	    (const rd_u16 *)L"No ROM was written.\n"
	    L"Use a FAT CompactFlash in \\Storage Card with room for 16 MB.\n");
	return n;
}

int
rd_dump(const rd_ops *ops, rd_u32 rom_base, rd_u32 rom_size,
    const rd_u16 *bin_path, const rd_u16 *txt_path, rd_result *out)
{
	rd_u32 table[256], crc = 0xFFFFFFFFu, pa;
	rd_u16 text[512];
	rd_u32 i, n;
	int k, rc = RD_OK;
	long fd;

	out->size = 0;
	out->crc = 0;
	out->header_offset = 0;
	out->header_span = 0;
	out->header_modules = 0;
	out->header_ok = 0;
	out->txt_written = 0;

	for (i = 0; i < 256; i++) {
		rd_u32 c = i;

		for (k = 0; k < 8; k++)
			c = (c & 1) ? (c >> 1) ^ RD_CRC_POLY : c >> 1;
		table[i] = c;
	}

	fd = ops->open_new(bin_path);
	if (fd < 0)
		return RD_ERR_OPEN;

	for (pa = 0; pa < rom_size; pa += RD_CHUNK) {
		rd_u32 len = rom_size - pa;
		const void *m = 0;

		if (len > RD_CHUNK)
			len = RD_CHUNK;
		if (!ops->map(&m, rom_base + pa, len)) {
			rc = RD_ERR_MAP;
			break;
		}
		crc = crc_table_step(table, crc, (const rd_u8 *)m, len);
		if (!ops->write(fd, m, len)) {
			ops->unmap(m, len);
			rc = RD_ERR_WRITE;
			break;
		}
		if (!out->header_ok)
			scan_header((const rd_u8 *)m, len, pa, rom_size, out);
		ops->unmap(m, len);
	}

	if (rc == RD_OK && !ops->flush(fd))
		rc = RD_ERR_WRITE;
	if (!ops->close(fd) && rc == RD_OK)
		rc = RD_ERR_CLOSE;
	if (rc != RD_OK) {
		if (ops->unlink)
			ops->unlink(bin_path);
		return rc;
	}

	out->size = rom_size;
	out->crc = ~crc;

	n = rd_report(out, bin_path, text, sizeof text / sizeof text[0]);
	fd = ops->open_new(txt_path);
	if (fd >= 0) {
		if (ops->write(fd, text, n * (rd_u32)sizeof(text[0])))
			out->txt_written = 1;
		ops->flush(fd);
		ops->close(fd);
		if (!out->txt_written && ops->unlink)
			ops->unlink(txt_path);
	}
	return RD_OK;
}
