// Classify only reachable near-indirect CALLs inside one loader-selected Intel
// function extent. Never search backwards from RSP or scan for FF bytes. Data,
// returns, computed jumps, far calls and unsupported addressing are not hooks.
#include <algorithm>
#include <capstone/capstone.h>
#include <cstddef>
#include <cstdint>
#include <set>
#include <vector>
namespace {
struct Decoder {
  csh h{};
  cs_insn *ins{};
  Decoder() {
    if (cs_open(CS_ARCH_X86, CS_MODE_64, &h) == CS_ERR_OK &&
        cs_option(h, CS_OPT_DETAIL, CS_OPT_ON) == CS_ERR_OK)
      ins = cs_malloc(h);
  }
  ~Decoder() {
    if (ins)
      cs_free(ins, 1);
    if (h)
      cs_close(&h);
  }
};
struct Site {
  uint32_t off;
  uint8_t size, base, index, scale;
  int64_t disp;
};
static_assert(sizeof(Site) == 16);
// Guest state register numbering, not Capstone or hardware numbering.
uint8_t reg(unsigned r) {
  static constexpr unsigned ids[] = {
      X86_REG_RAX, X86_REG_RBX, X86_REG_RCX, X86_REG_RDX, X86_REG_RSI,
      X86_REG_RDI, X86_REG_RBP, X86_REG_RSP, X86_REG_R8,  X86_REG_R9,
      X86_REG_R10, X86_REG_R11, X86_REG_R12, X86_REG_R13, X86_REG_R14,
      X86_REG_R15, X86_REG_RIP};
  for (unsigned j = 0; j < 17; j++)
    if (ids[j] == r)
      return j;
  return r == X86_REG_INVALID ? 254 : 255;
}
} // namespace
extern "C" int yx_hook_sites(const uint8_t *data, size_t n, uint64_t pc,
                             Site *out, unsigned cap) {
  try {
    if (!data || !out || !n || n > 32768 || cap > 1024 ||
        pc >= uint64_t(1) << 47)
      return -1;
    static thread_local Decoder dec;
    if (!dec.ins)
      return -1;
    auto *i = dec.ins;
    auto h = dec.h;
    std::vector<uint8_t> owner(n);
    std::vector<size_t> todo{0};
    std::set<uint64_t> edges;
    unsigned count = 0;
    while (!todo.empty()) {
      auto at = todo.back();
      todo.pop_back();
      while (at < n) {
        if (owner[at] == 1)
          break;
        if (owner[at])
          return -1; // overlapping instruction streams: don't patch either
        auto addr = pc + at;
        const auto *s = data + at;
        auto avail = n - at;
        if (!cs_disasm_iter(h, &s, &avail, &addr, i))
          break;
        if (!i->size || i->size > n - at)
          return -1;
        for (size_t j = at + 1; j < at + i->size; ++j) {
          if (owner[j])
            return -1;
          owner[j] = 2;
        }
        owner[at] = 1;
        const auto &x = i->detail->x86;
        const auto &o = x.operands[0];
        if (i->id == X86_INS_CALL && x.op_count == 1 && x.addr_size == 8 &&
            x.opcode[0] == 0xff && (x.modrm & 0x38) == 0x10 && o.size == 8 &&
            std::all_of(std::begin(x.prefix), std::end(x.prefix),
                        [](uint8_t b) { return !b; })) {
          Site v{uint32_t(at), uint8_t(i->size), 255, 254, 0, 0};
          if (o.type == X86_OP_REG)
            v.base = reg(o.reg);
          if (o.type == X86_OP_MEM && !o.mem.segment &&
              (o.mem.scale == 1 || o.mem.scale == 2 || o.mem.scale == 4 ||
               o.mem.scale == 8)) {
            v.base = reg(o.mem.base);
            v.index = reg(o.mem.index);
            v.disp = o.mem.disp;
            v.scale = o.mem.scale;
          }
          if (v.base != 255 && v.index != 255) {
            if (count == cap)
              return -1;
            out[count++] = v;
          }
        }
        bool jump = cs_insn_group(h, i, CS_GRP_JUMP);
        if ((jump || i->id == X86_INS_CALL) && x.op_count == 1 &&
            o.type == X86_OP_IMM) {
          if (uint64_t(o.imm) - pc < n)
            todo.push_back(uint64_t(o.imm) - pc);
          else if (edges.size() < 128)
            edges.insert(uint64_t(o.imm));
        }
        if (i->id == X86_INS_JMP || i->id == X86_INS_LJMP)
          break;
        if (cs_insn_group(h, i, CS_GRP_RET) ||
            cs_insn_group(h, i, CS_GRP_IRET) ||
            cs_insn_group(h, i, CS_GRP_INT) || i->id == X86_INS_UD2 ||
            i->id == X86_INS_HLT)
          break;
        at += i->size;
      }
    }
    for (auto edge : edges) {
      if (count == cap)
        break;
      out[count++] = {0, 0, 0, 0, 0, int64_t(edge)};
    }
    return int(count);
  } catch (...) {
    return -1;
  }
}
