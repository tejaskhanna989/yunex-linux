// The same optional cell is first empty, then populated. The data pointer
// must stay NULL when tested. These are ordinary Intel ABI instructions.
.section __DATA,__mod_init_func,mod_init_funcs
.p2align 3
.quad 0
.quad _seed_init
.data
.p2align 3
_cell: .quad 0
.globl _marker
_marker: .long 0
.text
.p2align 4
.globl _seed_init
_seed_init:
 pushq %rbp
 movq %rsp,%rbp
 cmp $2,%edi
 jne Ldone
 mov 8(%rsi),%rcx
 movzbl (%rcx),%ecx
 cmp $'r',%ecx
 je Lbadret
 cmp $'j',%ecx
 je Lbadjmp
 cmp $'i',%ecx
 je Lbadnonzero
 cmp $'p',%ecx
 je Lbadoperand
 cmpq $0,_cell(%rip)
 jne Ldone
 mov $37,%eax
 xor %r11d,%r11d
 callq *%r11
Lafter:
 test %rax,%rax
 jne Ldone
 mov $77,%eax
 callq *_cell(%rip)
 test %rax,%rax
 jne Ldone
 mov _yx_optional_hook@GOTPCREL(%rip),%rax
 test %rax,%rax
 jne Ldone
 callq _yx_optional_hook
 test %rax,%rax
 jne Ldone
 lea _live(%rip),%rax
 mov %rax,_cell(%rip)
 mov $11,%edi
 callq *_cell(%rip)
 cmp $53,%rax
 jne Ldone
 movl $53,_marker(%rip)
Ldone:
 popq %rbp
 ret
// Give the two negative controls the SAME plausible post-call stack word.
Lbadret:
 lea Lafter(%rip),%rax
 push %rax
 pushq $0
 ret
Lbadjmp:
 lea Lafter(%rip),%rax
 push %rax
 xor %eax,%eax
 jmpq *%rax
Lbadnonzero:
 mov $0x1234,%eax
 callq *%rax
 jmp Ldone
Lbadoperand:
 xor %eax,%eax
 callq *(%rax)
 jmp Ldone
.globl _live
_live:
 lea 42(%rdi),%rax
 ret
.weak_reference _yx_optional_hook
