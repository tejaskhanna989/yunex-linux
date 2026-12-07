// Native Intel instruction runner for a single YunX guest. No attach-to-PID
// interface. Only the runner maps executable guest memory. Its supervisor owns
// the memory file, handles GUI/IO and never executes application instructions.
#include "vector_frame.hpp"
#include <algorithm>
#include <array>
#include <cerrno>
#include <charconv>
#include <csignal>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <fcntl.h>
#include <cstring>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/ucontext.h>
#include <unistd.h>
#include <vector>
namespace {
using U = uint64_t;
struct Region {
  U address, bytes, offset, prot, backing;
};
// 16 GPRs, RIP, RFLAGS. Preserve the legacy FP and all 16 XMM registers.
struct State {
  U regs[18];
  unsigned char fx[416];
  vec::Extra vectors;
};
struct Reply {
  U signal, address, detail;
  State state;
};
static_assert(sizeof(Region) == 40 && sizeof(State) == 2424 &&
              sizeof(Reply) == 2448);
constexpr int ids[] = {REG_RAX, REG_RBX, REG_RCX, REG_RDX, REG_RSI, REG_RDI,
                       REG_RBP, REG_RSP, REG_R8,  REG_R9,  REG_R10, REG_R11,
                       REG_R12, REG_R13, REG_R14, REG_R15, REG_RIP, REG_EFL};
static unsigned char alt[65536];
static volatile sig_atomic_t first = 1;
static vec::Layout layout;
static uint32_t mxmask = 0xffbf;
void trap(int sig, siginfo_t *info, void *frame) {
  auto *uc = static_cast<ucontext_t *>(frame);
  auto &m = uc->uc_mcontext;
  Reply rep{};
  rep.signal = first ? 0 : sig;
  first = 0;
  rep.address = reinterpret_cast<U>(info->si_addr);
  rep.detail = sig == SIGSYS ? U(info->si_syscall) : U(m.gregs[REG_ERR]);
  for (unsigned i = 0; i < 18; i++)
    rep.state.regs[i] = U(m.gregs[ids[i]]);
  if (!m.fpregs)
    _exit(71);
  auto *fp = reinterpret_cast<unsigned char *>(m.fpregs);
  auto addr = reinterpret_cast<uintptr_t>(fp),
       lo = reinterpret_cast<uintptr_t>(alt);
  vec::View v;
  if (addr < lo || addr >= lo + sizeof(alt) ||
      !v.open(fp, lo + sizeof(alt) - addr, layout))
    _exit(71);
  memcpy(rep.state.fx, fp, sizeof(rep.state.fx));
  v.save(layout, rep.state.vectors);
  if (write(3, &rep, sizeof(rep)) != sizeof(rep))
    _exit(72);
  State in{};
  auto got = read(3, &in, sizeof(in));
  if (got == 0)
    _exit(0);
  if (got != sizeof(in))
    _exit(73);
  for (unsigned i = 0; i < 17; i++)
    m.gregs[ids[i]] = greg_t(in.regs[i]);
  m.gregs[REG_EFL] = greg_t(0x202 | (in.regs[17] & 0xcd5));
  uint32_t mx;
  memcpy(&mx, in.fx + 24, 4);
  mx &= mxmask;
  memcpy(in.fx + 24, &mx, 4);
  memcpy(fp, in.fx, sizeof(in.fx));
  if (!v.restore(layout, in.vectors))
    _exit(73);
}
bool filter() {
#define LOAD(x) BPF_STMT(BPF_LD | BPF_W | BPF_ABS, offsetof(seccomp_data, x))
#define EQ(x, t, f) BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, uint32_t(x), t, f)
#define RET(x) BPF_STMT(BPF_RET | BPF_K, x)
  sock_filter ins[] = {LOAD(arch),
                       EQ(AUDIT_ARCH_X86_64, 1, 0),
                       RET(SECCOMP_RET_KILL_PROCESS),
                       LOAD(nr),
                       EQ(SYS_rt_sigreturn, 6, 0),
                       EQ(SYS_exit_group, 5, 0),
                       EQ(SYS_exit, 4, 0),
                       EQ(SYS_read, 1, 0),
                       EQ(SYS_write, 0, 3),
                       LOAD(args[0]),
                       EQ(3, 0, 1),
                       RET(SECCOMP_RET_ALLOW),
                       RET(SECCOMP_RET_TRAP)};
  sock_fprog p{static_cast<unsigned short>(std::size(ins)), ins};
  return prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) == 0 &&
         prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &p) == 0;
}
int fdarg(const char *s) {
  int n = -1;
  auto [p, ec] = std::from_chars(s, s + strlen(s), n);
  return ec == std::errc{} && !*p && n >= 3 ? n : -1;
}
} // namespace
int worker(int argc, char **argv) {
  if (argc < 5 || argc > 69 || getuid() == 0)
    return 64;
  int control = fdarg(argv[2]), mem = fdarg(argv[3]), desc = fdarg(argv[4]);
  struct stat st{}, data{};
  if (control < 0 || mem < 0 || desc < 0 || fstat(desc, &st) ||
      fstat(mem, &data) || !S_ISREG(data.st_mode) || st.st_size <= 0 ||
      static_cast<size_t>(st.st_size) > 32768 * sizeof(Region) || static_cast<size_t>(st.st_size) % sizeof(Region) ||
      data.st_size > (768LL << 20))
    return 65;
  std::vector<int> backings{mem};
  std::vector<U> sizes{U(data.st_size)};
  for (int i = 5; i < argc; ++i) {
    int f = fdarg(argv[i]);
    struct stat shared{};
    int seals = f < 0 ? -1 : fcntl(f, F_GET_SEALS);
    if (f < 0 || fstat(f, &shared) || !S_ISREG(shared.st_mode) ||
        shared.st_size < 0 || shared.st_size > (64LL << 20) || seals < 0 ||
        (seals & (F_SEAL_GROW | F_SEAL_SHRINK)) != (F_SEAL_GROW | F_SEAL_SHRINK))
      return 65;
    backings.push_back(f);
    sizes.push_back(U(shared.st_size));
  }
  std::vector<Region> regs(static_cast<size_t>(st.st_size) / sizeof(Region));
  if (pread(desc, regs.data(), st.st_size, 0) != st.st_size)
    return 65;
  U prev = 0, total = 0;
  for (auto r : regs) {
    if (!r.bytes || (r.address | r.bytes | r.offset) % 4096 ||
        r.address < 0x10000 || r.address >= 0x800000000000ULL ||
        r.bytes > 0x800000000000ULL - r.address || r.address < prev ||
        r.backing >= sizes.size() ||
        (r.backing < sizes.size() && (r.offset > sizes[r.backing] || r.bytes > sizes[r.backing] - r.offset)) ||
        r.prot > 5 || r.prot == 2 || (r.prot & 6) == 6 || (r.backing && (r.prot & 4))) {
      fprintf(stderr, "invalid guest region address=%#llx size=%#llx offset=%#llx prot=%llu previous_end=%#llx data_size=%#llx\n",
              (unsigned long long)r.address, (unsigned long long)r.bytes,
              (unsigned long long)r.offset, (unsigned long long)r.prot,
              (unsigned long long)prev, (unsigned long long)data.st_size);
      return 66;
    }
    prev = r.address + r.bytes;
    total += r.bytes;
    if (total > (768U << 20)) {
      fprintf(stderr, "guest map exceeds worker limit: %#llx bytes\n", (unsigned long long)total);
      return 66;
    }
    auto *a = reinterpret_cast<void *>(r.address);
    if (mmap(a, r.bytes, int(r.prot), MAP_SHARED | MAP_FIXED_NOREPLACE, backings[r.backing],
             off_t(r.offset)) != a) {
      int error = errno;
      fprintf(stderr, "guest mmap address=%#llx size=%#llx prot=%llu errno=%d (%s)\n",
              (unsigned long long)r.address, (unsigned long long)r.bytes,
              (unsigned long long)r.prot, error, strerror(error));
      return 66;
    }
  }
  if (control != 3 && dup2(control, 3) < 0)
    return 67;
  if (syscall(SYS_close_range, 4U, ~0U, 0U) < 0)
    return 67;
  rlimit core{0, 0}, cpu{};
  if (getrlimit(RLIMIT_CPU, &cpu))
    return 67;
  cpu.rlim_cur = cpu.rlim_max =
      std::min<rlim_t>(90, std::min(cpu.rlim_cur, cpu.rlim_max));
  if (setrlimit(RLIMIT_CORE, &core) || setrlimit(RLIMIT_CPU, &cpu) ||
      prctl(PR_SET_DUMPABLE, 0) < 0)
    return 67;
  stack_t ss{};
  ss.ss_sp = alt;
  ss.ss_size = sizeof(alt);
  if (sigaltstack(&ss, nullptr))
    return 67;
  struct sigaction sa{};
  sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
  sa.sa_sigaction = trap;
  sigemptyset(&sa.sa_mask);
  for (int i : {SIGTRAP, SIGSEGV, SIGBUS, SIGFPE, SIGILL, SIGSYS})
    if (sigaction(i, &sa, nullptr))
      return 67;
  if (!layout.init())
    return 67;
  alignas(16) unsigned char fx[512];
  asm volatile("fxsave64 %0" : "=m"(fx));
  memcpy(&mxmask, fx + 28, 4);
  if (!mxmask)
    mxmask = 0xffbf;
  close(0);
  close(1);
  close(2);
  if (!filter())
    return 68;
  asm volatile("int3" ::: "memory");
  _exit(70);
}
