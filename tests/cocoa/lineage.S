// Static Darwin ObjC class_t prefix, tagged Swift-stable (dataBits & 2).
// No Swift method bodies/value witnesses: this specifically tests relocation.
.section __TEXT,__cstring,cstring_literals
Lname: .asciz "YXStaticSwiftPrefix"
.section __DATA,__objc_const
.p2align 3
Lcro: .long 0x80,16,24,0
      .quad 0,Lname,0,0,0,0,0
Lmro: .long 0x81,40,40,0
      .quad 0,Lname,0,0,0,0,0
.section __DATA,__objc_data
.p2align 3
Lmeta: .quad _OBJC_METACLASS_$__TtCs12_SwiftObject,_OBJC_METACLASS_$__TtCs12_SwiftObject,__objc_empty_cache,0,Lmro+2
Lclass: .quad Lmeta,_OBJC_CLASS_$__TtCs12_SwiftObject,__objc_empty_cache,0,Lcro+2
.section __DATA,__objc_classlist,regular,no_dead_strip
.p2align 3
.quad Lclass
// A weak-linked superclass (not a newly invented root). The nullable list
// entries and optional category must not prevent other classes from loading.
.weak_reference _OBJC_CLASS_$_YXOptionalFrameworkBase
.weak_reference _OBJC_METACLASS_$_YXOptionalFrameworkBase
.section __TEXT,__cstring,cstring_literals
LoptionalName: .asciz "YXAbsentSubclass"
LcategoryName: .asciz "OptionalCategory"
.section __DATA,__objc_const
.p2align 3
Lor: .long 0,8,16,0
     .quad 0,LoptionalName,0,0,0,0,0
Lom: .long 1,40,40,0
     .quad 0,LoptionalName,0,0,0,0,0
Locat: .quad LcategoryName,_OBJC_CLASS_$_YXOptionalFrameworkBase,0,0,0,0
.section __DATA,__objc_data
.p2align 3
Lometa: .quad _OBJC_METACLASS_$_NSObject,_OBJC_METACLASS_$_YXOptionalFrameworkBase,__objc_empty_cache,0,Lom
Loclass: .quad Lometa,_OBJC_CLASS_$_YXOptionalFrameworkBase,__objc_empty_cache,0,Lor
.section __DATA,__objc_classlist,regular,no_dead_strip
.quad Loclass
.section __DATA,__objc_nlclslist,regular,no_dead_strip
.quad 0
.section __DATA,__objc_nlcatlist,regular,no_dead_strip
.quad Locat
.section __DATA,__data
Lweakref: .quad _OBJC_CLASS_$_YXOptionalFrameworkBase
.text
.globl _YXOptionalClass
_YXOptionalClass: movq Lweakref(%rip),%rax
retq
