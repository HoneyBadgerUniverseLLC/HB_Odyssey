/*
 * Windows CE 2.x / SH3 layer for romdump620.
 *
 * Only coredll is imported.  The ROM is mapped read-only; the only writes
 * are to a new file on the CompactFlash card.
 */
#include "romdump.h"

typedef void *HANDLE;
typedef unsigned long DWORD;
typedef int BOOL;

#define PAGE_NOACCESS		0x00000001u
#define PAGE_READONLY		0x00000002u
#define MEM_RESERVE		0x00002000u
#define MEM_RELEASE		0x00008000u
#define PAGE_NOCACHE		0x00000200u
#define PAGE_PHYSICAL		0x40000000u
#define GENERIC_WRITE		0x40000000u
#define CREATE_NEW		1u
#define FILE_ATTRIBUTE_NORMAL	0x00000080u
#define INVALID_HANDLE_VALUE	((HANDLE)(long)-1)
#define INVALID_FILE_ATTRIBUTES	0xFFFFFFFFu
#define MB_OK			0x00000000u
#define MB_ICONERROR		0x00000010u
#define MB_ICONINFORMATION	0x00000040u
#define MB_ICONWARNING		0x00000030u
#define MB_YESNO		0x00000004u
#define IDYES			6

extern HANDLE CreateFileW(const rd_u16 *, DWORD, DWORD, void *, DWORD, DWORD,
    HANDLE);
extern BOOL WriteFile(HANDLE, const void *, DWORD, DWORD *, void *);
extern BOOL FlushFileBuffers(HANDLE);
extern BOOL CloseHandle(HANDLE);
extern BOOL DeleteFileW(const rd_u16 *);
extern DWORD GetFileAttributesW(const rd_u16 *);
extern void *VirtualAlloc(void *, DWORD, DWORD, DWORD);
extern BOOL VirtualFree(void *, DWORD, DWORD);
extern BOOL VirtualCopy(void *, void *, DWORD, DWORD);
extern int SetKMode(int);
extern DWORD GetLastError(void);
extern int MessageBoxW(void *, const rd_u16 *, const rd_u16 *, unsigned);
extern void ExitThread(DWORD);

#define ROM_BASE	0x00000000u
#define ROM_SIZE	(16u << 20)

static DWORD g_last_error;

static int
ce_map(const void **p, rd_u32 pa, rd_u32 len)
{
	void *v;

	if (pa >= ROM_SIZE || len == 0 || len > ROM_SIZE - pa ||
	    (pa & 4095u) || (len & 4095u))
		return 0;

	v = VirtualAlloc(0, (DWORD)len, MEM_RESERVE, PAGE_NOACCESS);
	if (v == 0) {
		g_last_error = GetLastError();
		return 0;
	}
	{
		int old_mode = SetKMode(1);
		BOOL ok = VirtualCopy(v, (void *)(pa >> 8), (DWORD)len,
		    PAGE_READONLY | PAGE_NOCACHE | PAGE_PHYSICAL);
		DWORD err = ok ? 0 : GetLastError();

		if (old_mode >= 0)
			SetKMode(old_mode);
		if (!ok) {
			g_last_error = err;
			VirtualFree(v, 0, MEM_RELEASE);
			return 0;
		}
	}
	*p = v;
	return 1;
}

static void
ce_unmap(const void *p, rd_u32 len)
{
	(void)len;
	VirtualFree((void *)p, 0, MEM_RELEASE);
}

static long
ce_open_new(const rd_u16 *path)
{
	HANDLE h;

	h = CreateFileW(path, GENERIC_WRITE, 0, 0, CREATE_NEW,
	    FILE_ATTRIBUTE_NORMAL, 0);
	if (h == INVALID_HANDLE_VALUE) {
		g_last_error = GetLastError();
		return -1;
	}
	return (long)h;
}

static int
ce_write(long fd, const void *buf, rd_u32 len)
{
	DWORD done = 0;

	if (!WriteFile((HANDLE)fd, buf, (DWORD)len, &done, 0)) {
		g_last_error = GetLastError();
		return 0;
	}
	if (done != (DWORD)len) {
		g_last_error = 0;
		return 0;
	}
	return 1;
}

static int
ce_flush(long fd)
{
	if (!FlushFileBuffers((HANDLE)fd)) {
		g_last_error = GetLastError();
		return 0;
	}
	return 1;
}

static int
ce_close(long fd)
{
	if (!CloseHandle((HANDLE)fd)) {
		g_last_error = GetLastError();
		return 0;
	}
	return 1;
}

static void
ce_unlink(const rd_u16 *path)
{
	DeleteFileW(path);
}

/* A NetBSD boot card normally carries one of these on its FAT partition. */
static int
looks_like_netbsd_card(void)
{
	if (GetFileAttributesW((const rd_u16 *)L"\\Storage Card\\hpcboot.exe")
	    != INVALID_FILE_ATTRIBUTES)
		return 1;
	if (GetFileAttributesW((const rd_u16 *)L"\\Storage Card\\netbsd")
	    != INVALID_FILE_ATTRIBUTES)
		return 1;
	if (GetFileAttributesW((const rd_u16 *)L"\\Storage Card\\netbsd.gen")
	    != INVALID_FILE_ATTRIBUTES)
		return 1;
	return 0;
}

void
main(void)
{
	static const rd_u16 bin_path[] = L"\\Storage Card\\nk-hp620lx.bin";
	static const rd_u16 txt_path[] = L"\\Storage Card\\nk-hp620lx.txt";
	static const rd_ops ops = {
		ce_map, ce_unmap, ce_open_new, ce_write, ce_flush, ce_close,
		ce_unlink
	};
	rd_result r;
	rd_u16 msg[640];
	int rc;

	if (looks_like_netbsd_card()) {
		MessageBoxW(0, (const rd_u16 *)L"NetBSD boot files detected. "
		    L"Dump refused. Use a separate FAT CompactFlash.",
		    (const rd_u16 *)L"ROM dump", MB_OK | MB_ICONERROR);
		ExitThread(0);
		return;
	}

	if (MessageBoxW(0, (const rd_u16 *)L"Write a 16 MB read-only ROM dump to "
	    L"\\Storage Card?\n\nUse a disposable FAT CompactFlash, not the "
	    L"NetBSD card. Existing files are never overwritten.",
	    (const rd_u16 *)L"ROM dump",
	    MB_YESNO | MB_ICONWARNING) != IDYES) {
		ExitThread(0);
		return;
	}

	rc = rd_dump(&ops, ROM_BASE, ROM_SIZE, bin_path, txt_path, &r);
	if (rc == RD_OK)
		rd_report(&r, bin_path, msg, 640);
	else
		rd_error(rc, g_last_error, msg, 640);
	MessageBoxW(0, msg, (const rd_u16 *)L"ROM dump",
	    MB_OK | (rc == RD_OK ? MB_ICONINFORMATION : MB_ICONERROR));
	ExitThread(0);
}
