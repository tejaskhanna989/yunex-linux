.text
.globl _check_registers
_check_registers:
    subq $8,%rsp
    movq $99,%rdi
    movq $98,%rsi
    movq $97,%rcx
    movq $96,%rdx
    movq $95,%r8
    movq $94,%r9
    movq $93,%r10
    movq $92,%r11
    movq %r11,%xmm0
    stc
    callq _yunx_unprovided_integer
    jnc Lbad
    testq %rax,%rax
    jne Lbad
    cmpq $99,%rdi
    jne Lbad
    cmpq $98,%rsi
    jne Lbad
    cmpq $97,%rcx
    jne Lbad
    cmpq $96,%rdx
    jne Lbad
    cmpq $95,%r8
    jne Lbad
    cmpq $94,%r9
    jne Lbad
    cmpq $93,%r10
    jne Lbad
    cmpq $92,%r11
    jne Lbad
    movq %xmm0,%rax
    cmpq $92,%rax
    jne Lbad
    movl $0,%eax
    jmp Lend
Lbad:
    movl $1,%eax
Lend:
    addq $8,%rsp
    retq
