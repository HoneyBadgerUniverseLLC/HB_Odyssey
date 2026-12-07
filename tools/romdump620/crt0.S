	.text
	.global	_start
_start:
	mova	.Lmain, r0
	mov.l	@r0, r0
	jsr	@r0
	nop
	mov	#0, r4
	mova	.Lexit, r0
	mov.l	@r0, r0
	jsr	@r0
	nop
.Lhang:
	bra	.Lhang
	nop
	.align	2
.Lmain:
	.long	main
.Lexit:
	.long	ExitThread
