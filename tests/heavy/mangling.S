.section __DATA,__data
.p2align 3
_storage_slot: .quad _$ss23_ContiguousArrayStorageCMn
.globl _storage_mangling
_storage_mangling:
.byte 2
.long _storage_slot - .
.ascii "ySo8NSObjectCG"

// Synthetic one-parameter root class, independent of any publisher's types.
.p2align 3
_slot: .quad _carrier
.globl _carrier_int, _carrier_set
_carrier_int:
.byte 2
.long _slot - .
.ascii "ys5Int16VG"
_carrier_set:
.byte 2
.long _slot - .
.ascii "yShySiGG"
.section __TEXT,__const
.p2align 2
_carrier:
.long 0x90,0,0,0
.long _fields - .
.long 0,3,14,4,2,11
.long 0,0
.short 1,0,1,0
.section __TEXT,__swift5_fieldmd
.p2align 2
_fields:
.long 0,0
.short 1,12
.long 2
.long 2
.long _element - .
.long 0
.long 2
.long _pointer - .
.long 0
.section __TEXT,__swift5_typeref
_element: .asciz "x"
_pointer:
.ascii "Spy"
.byte 1
.long _carrier - .
.asciz "G"

.section __DATA,__data
.p2align 3
_set_nominal: .quad _$ss11_SetStorageCMn
.globl _int_set, _unknown_set
_int_set:
.byte 2
.long _set_nominal - .
.ascii "ySiG"
_unknown_set:
.byte 2
.long _set_nominal - .
.ascii "ySSG"
.globl _uint_set
_uint_set:
.byte 2
.long _set_nominal - .
.ascii "ySuG"
// Bridge from the probe's C calls to Intel Swift's dedicated self register.
.text
.globl _resize_table
_resize_table:
 pushq %r13
 movq %rcx, %r13
 callq _$ss11_SetStorageC6resize8original8capacity4moveAByxGs05__RawaB0C_SiSbtFZ
 popq %r13
 retq
.globl _copy_table
_copy_table:
 pushq %r13
 movq %rsi, %r13
 callq _$ss11_SetStorageC4copy8originalAByxGs05__RawaB0C_tFZ
 popq %r13
 retq
.globl _alloc_table
_alloc_table:
 pushq %r13
 movq %rsi, %r13
 callq _$ss11_SetStorageC8allocate8capacityAByxGSi_tFZ
 popq %r13
 retq
