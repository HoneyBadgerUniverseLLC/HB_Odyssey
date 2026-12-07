/*
 * romdump620 - read-only HP 620LX flash dumper for Windows CE 2.x / SH3.
 *
 * The dump core is platform independent so it can be exercised on the host.
 * The CE layer supplies read-only physical mappings and file writes only.
 */
#ifndef ROMDUMP620_H
#define ROMDUMP620_H

typedef unsigned char rd_u8;
typedef unsigned short rd_u16;
typedef unsigned int rd_u32;

typedef struct {
	/* Map [pa, pa+len) read-only.  len is a multiple of 4096. */
	int (*map)(const void **p, rd_u32 pa, rd_u32 len);
	void (*unmap)(const void *p, rd_u32 len);

	/* Create a new file; fail if it already exists. */
	long (*open_new)(const rd_u16 *path);
	int (*write)(long fd, const void *buf, rd_u32 len);
	int (*flush)(long fd);
	int (*close)(long fd);
	void (*unlink)(const rd_u16 *path);
} rd_ops;

typedef struct {
	rd_u32 size;
	rd_u32 crc;
	rd_u32 header_offset;
	rd_u32 header_span;
	rd_u32 header_modules;
	int header_ok;
	int txt_written;
} rd_result;

enum {
	RD_OK = 0,
	RD_ERR_MAP = -1,
	RD_ERR_OPEN = -2,
	RD_ERR_WRITE = -3,
	RD_ERR_CLOSE = -4
};

/* Bitwise CRC-32 (IEEE), for tests and independent checks. */
rd_u32 rd_crc32(const rd_u8 *p, rd_u32 len, rd_u32 crc);

int rd_dump(const rd_ops *ops, rd_u32 rom_base, rd_u32 rom_size,
    const rd_u16 *bin_path, const rd_u16 *txt_path, rd_result *out);

/* Fill buf with a NUL-terminated report and return its length in units. */
rd_u32 rd_report(const rd_result *r, const rd_u16 *bin_path, rd_u16 *buf,
    rd_u32 cap);
rd_u32 rd_error(int code, rd_u32 last_error, rd_u16 *buf, rd_u32 cap);

#endif
