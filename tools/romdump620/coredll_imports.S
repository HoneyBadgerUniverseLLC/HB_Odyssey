/*
 * Hand-written coredll import table.  binutils' dlltool has no SH machine
 * support, but its PE linker assembles the import directory from these
 * .idata$* sections exactly as it does for a generated import library.
 */
	.macro IMPORT name
	.section .text
	.global \name
\name:
	mova	.Liat\@, r0
	mov.l	@r0, r0
	mov.l	@r0, r0
	jmp	@r0
	nop
	.align	2
.Liat\@:
	.long	_iat_\name

	.section .idata$6
	.global _hn_\name
_hn_\name:
	.short	0
	.asciz	"\name"
	.align	2

	.section .idata$4
	.global _ilt_\name
_ilt_\name:
	.long	_hn_\name

	.section .idata$5
	.global _iat_\name
_iat_\name:
	.long	_hn_\name
	.endm

	IMPORT VirtualAlloc
	IMPORT VirtualFree
	IMPORT VirtualCopy
	IMPORT SetKMode
	IMPORT CreateFileW
	IMPORT WriteFile
	IMPORT FlushFileBuffers
	IMPORT CloseHandle
	IMPORT DeleteFileW
	IMPORT GetFileAttributesW
	IMPORT GetLastError
	IMPORT MessageBoxW
	IMPORT ExitThread

	.section .idata$4
	.long	0
	.section .idata$5
	.long	0

	.section .idata$6
	.global _dllname_coredll
_dllname_coredll:
	.asciz	"COREDLL.dll"
	.align	2

	.section .idata$2
	.global _desc_coredll
_desc_coredll:
	.long	_ilt_VirtualAlloc
	.long	0
	.long	0
	.long	_dllname_coredll
	.long	_iat_VirtualAlloc
	.long	0
	.long	0
	.long	0
	.long	0
	.long	0
