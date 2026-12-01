"""Build-time provenance tool. Rebuild with glslangValidator -V --target-env
vulkan1.0 add.comp -o add.spv && spirv-val add.spv && python emit.py add.spv.
Only this fixed, reviewed module is submitted; the guest supplies no SPIR-V.
"""
import struct,sys
from pathlib import Path
b=Path(sys.argv[1]).read_bytes()
assert len(b)%4==0 and b[:4]==bytes.fromhex('03022307')
a=[f'0x{x:08x}u,' for (x,) in struct.iter_unpack('<I',b)]
Path(__file__).with_name('add.inc').write_text('\n'.join(' '.join(a[k:k+6]) for k in range(0,len(a),6))+'\n')
