// Gate optional instructions on CPU and OS-enabled extended state.
// Return the tested byte width. K7 and the high ZMM bank must survive too.
.text
.globl _store_lanes
_store_lanes:
 pushq %rbx
 movl $1,%eax
 cpuid
 andl $0x18000000,%ecx
 cmpl $0x18000000,%ecx
 jne Lsse
 xorl %ecx,%ecx
 xgetbv
 movl %eax,%r8d
 andl $6,%eax
 cmpl $6,%eax
 jne Lsse
 andl $0xe6,%r8d
 cmpl $0xe6,%r8d
 jne Lavx
 xorl %ecx,%ecx
 movl $7,%eax
 cpuid
 testl $0x10000,%ebx
 jz Lavx
 movl $0xa5c3,%eax
 kmovw %eax,%k7
 vmovdqu64 (%rsi),%zmm0
 vmovdqu64 64(%rsi),%zmm31
 vmovdqu64 %zmm0,(%rdi)
 vmovdqu64 %zmm31,64(%rdi)
 kmovw %k7,%eax
 cmpl $0xa5c3,%eax
 jne Lbad
 movl $64,%eax
 jmp Ldone
Lavx:
 vmovups (%rsi),%ymm0
 vmovups 32(%rsi),%ymm15
 vmovups %ymm0,(%rdi)
 vmovups %ymm15,32(%rdi)
 movl $32,%eax
 jmp Ldone
Lbad:
 xorl %eax,%eax
Ldone:
 vzeroupper
 popq %rbx
 ret
Lsse:
 movups (%rsi),%xmm0
 movups 16(%rsi),%xmm15
 movups %xmm0,(%rdi)
 movups %xmm15,16(%rdi)
 movl $16,%eax
 popq %rbx
 ret
// A static object's isa comes from a class bind, not guessed bytes.
.data
.p2align 3
.globl _static_object
_static_object:
 .quad _OBJC_CLASS_$_NSObject
 .space 56
