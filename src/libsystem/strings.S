/* Position-independent SysV x86-64 leaf routines, compiled as read-only
 * data in the host shim. Copied to an RX guest mapping. Never called by the
 * supervisor. Guest code/data pointers have no meaning in the supervisor. */
.section .rodata.yunx_strings,"a",@progbits
.p2align 4
.hidden yx_leaf_text
.global yx_leaf_text
yx_leaf_text:
.macro ENTRY symbol
.p2align 4
.hidden yx_leaf_\symbol
.global yx_leaf_\symbol
yx_leaf_\symbol:
.endm
ENTRY memcpy
 mov %rdi,%rax
 mov %rdx,%rcx
 cld
 rep movsb
 ret
ENTRY memmove
 mov %rdi,%rax
 mov %rdx,%rcx
 cld
 cmp %rsi,%rdi
 jbe 1f
 mov %rdi,%r8
 sub %rsi,%r8
 cmp %rdx,%r8
 jae 1f
 leaq -1(%rdi,%rdx),%rdi
 leaq -1(%rsi,%rdx),%rsi
 std
1: rep movsb
 cld
 ret
ENTRY memset
 mov %rdi,%r8
 mov %esi,%eax
 mov %rdx,%rcx
 cld
 rep stosb
 mov %r8,%rax
 ret
ENTRY bzero
 xor %eax,%eax
 mov %rsi,%rcx
 cld
 rep stosb
 ret
ENTRY strlen
 mov %rdi,%rcx
1: cmpb $0,(%rcx)
 je 2f
 inc %rcx
 jmp 1b
2: mov %rcx,%rax
 sub %rdi,%rax
 ret
ENTRY memchr
 mov %rdi,%rax
1: test %rdx,%rdx
 jz 2f
 cmp %sil,(%rax)
 je 3f
 inc %rax
 dec %rdx
 jmp 1b
2: xor %eax,%eax
3: ret
ENTRY strcmp
1: movzbl (%rdi),%eax
 movzbl (%rsi),%ecx
 cmp %ecx,%eax
 jne 2f
 test %al,%al
 je 2f
 inc %rsi
 inc %rdi
 jmp 1b
2: sub %ecx,%eax
 ret
/* BASE+4096 is a second, supervisor-updated read-only guest page.
 * word 0: current thread's TSD vector; bytes 32..1055: live keys. */
ENTRY getkey
 xor %eax,%eax
 cmp $1024,%rdi
 jae 1f
 leaq yx_leaf_text+4096(%rip),%rdx
 cmpb $0,32(%rdx,%rdi)
 je 1f
 mov (%rdx),%rdx
 mov (%rdx,%rdi,8),%rax
1: ret
ENTRY setkey
 mov $22,%eax
 cmp $1024,%rdi
 jae 1f
 leaq yx_leaf_text+4096(%rip),%rdx
 cmpb $0,32(%rdx,%rdi)
 je 1f
 mov (%rdx),%rdx
 mov %rsi,(%rdx,%rdi,8)
 xor %eax,%eax
1: ret
ENTRY memcmp
 xor %eax,%eax
 xor %ecx,%ecx
1: test %rdx,%rdx
 jz 2f
 movzbl (%rdi),%eax
 movzbl (%rsi),%ecx
 cmp %ecx,%eax
 jne 2f
 inc %rdi
 inc %rsi
 dec %rdx
 jmp 1b
2: sub %ecx,%eax
 ret
ENTRY unfair
 xor %esi,%esi
 jmp 3f
ENTRY unfair_opts
3: test $3,%dil
 jnz 4f
 test $0xfff8ffff,%esi
 jnz 4f
 mov yx_leaf_text+4104(%rip),%ecx
 xor %eax,%eax
 lock cmpxchg %ecx,(%rdi)
 jnz 4f
 ret
4: jmp *yx_leaf_text+4112(%rip)
ENTRY unfair_unlock
 test $3,%dil
 jnz 6f
 cmpb $0,yx_leaf_text+5156(%rip)
 jne 6f
 mov yx_leaf_text+4104(%rip),%eax
 xor %ecx,%ecx
 lock cmpxchg %ecx,(%rdi)
 jne 6f
 ret
6: jmp *yx_leaf_text+4120(%rip)
ENTRY end
.section .note.GNU-stack,"",@progbits
