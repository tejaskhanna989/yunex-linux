# YunX 0.10.0 · Arch Linux x86-64 / X11 verification

**All four specific 0.9.0 stops cleared on the original publisher DMGs. Clipy now returns normally; none of the four showed a mapped application client.** The full X11 suite exits **1** at the unchanged Firefox browser gate. That is separate from the two successful 10/10 CTest runs.

## Original applications

A dash means the emulated program did not return or call exit normally. The old launcher code was **69 for all four**. Journal numbers are *new session-first-use pairs at this position in the launch order*, not the number of unresolved imports in the binary.

| Original input | 0.10 launcher / guest | Journal rows, 0.9 → 0.10 | Evidence at the old stop | New outcome |
|---|---:|---:|---|---|
| Clipy 1.4.2 | **0 / 0** | 15 → 25 **(+10)** | `_dispatch_queue_create` returned queue `0x400014b50` for the real concurrent attribute, label `io.realm.asyncOpenDispatchQueue`, to main `+0x79db82`. | **149** main initializers completed (was 24); main returned. No mapped client. SwiftUI's `App.main` was a deferred first use, not a verified working clipboard UI. |
| HandBrake 1.8.2 | **69 / —** | 10 → 12 **(+2)** | Ordinary `UTF8String` returned a valid read-only empty C string at `0x510002000` to HandBrakeKit `+0x2870`. The measured receiver at **this** site was a modeled NSString without a string payload, **not** the earlier global block sent `copy`. | Later `_objc_retain` rejected unregistered receiver `0x6000ffbf8`; return site HandBrakeKit `+0x71e2`. No mapped client; no dispatch-budget stop. |
| Drawpile 2.2.2, Qt 5 Intel | **69 / —** | 56 → 64 **(+8)** | `dlopen` with mode `0x85` returned handle `0x400035b80` to QtCore `+0x26370c`. `Contents/PlugIns/styles/libqmacstyle.dylib` was linked, its initializer returned, and the table then contained 18 images. | Reached **28** images. After a guest `libpng error: IHDR: CRC error`, execution stopped at the deferred libSystem `_longjmp`. No mapped client. |
| Firefox 161.0 | **69 / —** | 37 → 38 **(+1)** | The uninstrumented worker resumed the XUL vector store with YMM high state live. The paired measurement below proves correct compiler input and a non-NULL compile return instead of the old `MOZ_CRASH` write at XUL `+0x33a48f6`. | `_pthread_mutex_unlock` rejected an unowned mutex at libmozglue `+0x3cc2b`. Only `crashhelper` was seen; no browser client, renderer IPC, or local-page request. |

[Exact-site results, windows and next ABI frames](evidence/arch/progress-gate.json) · [Build and session receipt](evidence/receipt.json) · [Utility window observations](evidence/arch/utilities.json) · [Browser verdict](evidence/arch/tier2.json)

## Firefox: what actually returned NULL

The failed destination was **not** the return value of the last missing host query. In the [0.9.0 write frame](evidence/history/0.9.0/arch/write_faults.jsonl), the last hosted calls were diagnostic I/O (`_fputs`, `_fputc`, `_fflush`). XUL's own crash path at `+0x33a48ef` zeroes EAX and at `+0x33a48f6` stores `0x2c8` through RAX. The caller had received false from the self-hosted-code initialization path. The diagnostic just before the write was `self-hosted:158:9 illegal character U+0000`.

The first incorrect data was earlier. The 21,778 compressed bytes resident in the guest matched the embedded stream in the original Intel slice. Its correct decompressed size is 149,810 bytes. During a 32-byte guest store at XUL `+0x25e4fa2` (`vmovups %ymm0,(%r13)`), the output crossed offset `0x1000` and demand paging replaced the worker. The 0.9.0 transport restored XMM0 but **lost its upper 16 YMM bytes**. At output `0xff9`, the first two bytes that should have read `72 20` (`r ` in `var kValue`) instead read `00 00`. The inflate routine still returned success. The parser got bad source, returned NULL to `+0x21efd08`, and initialization returned false to `+0x631659`.

| Separate Arch diagnostic run, same DMG | Incorrect compiler-input bytes | Compile result | Old write |
|---|---:|---|---|
| 0.9.0 worker | 3,150 | NULL | XUL `+0x33a48f6` → `0x0` |
| 0.10.0 worker | **0** | non-NULL `0x8107bf660` | Absent |
| 0.10.0 with only extended vector handoff omitted **on worker replacement** | 3,150, identical error digest to 0.9.0 | NULL | Same instruction and destination |

All three used one-shot observers in temporary install copies; each observer restored the original instruction before retrying it. They did not alter the DMG, inject source text, supply a successful compiler result, map page zero or skip the crash. The uninstrumented suites and their journals are separate. The corrected compiler-input SHA-256 was `ae4fe97ebde53e80ff7ffcaf178b239eb1619de5a44c4a95c12c678195b05106`. **Successful compilation here does not establish a completed browser initialization.** The newly reached `_pthread_mutex_trylock` first use (deferred, RAX=0) is a lead for the later ownership stop, not the cause of 0.9.0's NULL write.

[Three-way comparison](evidence/arch/vector-control/comparison.json) · [Baseline trace](evidence/arch/vector-control/baseline/trace.jsonl) · [Corrected trace](evidence/arch/vector-control/current/trace.jsonl) · [Single-change comparison](evidence/arch/vector-control/legacy-handoff/handoff.diff) · [Final guest stop](evidence/arch/firefox.json)

## Journal accounting

The fresh ordered session was **Bean 22, Hex Fiend 39, Sloth 38, Clipy 25, HandBrake 12, Drawpile 64, Firefox 38**. The seven partitions concatenate byte-for-byte to `missing_symbols.log`. Total **217 → 238 unique pairs**: 21 additions, no removals. Current journal: 17,773 bytes; SHA-256 `a76e5e6a8fccdabff6a42e0b3e37379d5422cc93c106f868104f17087048b397`. More first uses here reflect newly reached code; they are not claims of 21 new implementations. The CTest fixtures and the causal runs have independent journals.

[Each added/removed pair by application](evidence/arch/journal-diff.json) · [Full ordered journal](evidence/arch/missing_symbols.log) · [Old/new exits, sites, windows and slice hashes](evidence/arch/090-comparison.json)

## Build, behavior and frame regressions

| Check | Result |
|---|---|
| Arch [GCC 16.2.1](evidence/arch/gcc/build-and-ctest.log) / [Clang 23.1.5](evidence/arch/clang/build-and-ctest.log) | Two clean Release builds, Vulkan enabled. **10/10 in 23.48 s** / **10/10 in 22.90 s**. Each built `yunx`, `yunxd`, `yunx-mount`, `yunx-loader` and the system, GUI and Vulkan shared shims. GCC installation shipped. |
| New guest contracts, both compilers | Real concurrent/derived/serial queue identities, lifetime and callback order; UTF-8 content, nil, guest overrides, static, block and opaque cases; bad attribute, invalid/freed receiver and read-only-write negatives. ZMM0/ZMM31 and K7 survive a real cross-page store; on this CPU the restart live mask was `0xe4`. |
| Larger graphs | 33-plugin dependency closure at startup **and** through `dlopen`, then 48 images including the main executable. An oversized dependency group returned NULL/`dlerror`, left both failed images absent, and permitted another image to use the last slot. Prior NODELETE, scope, path, VM, ownership, optional-call and write-fault controls still pass. |
| [EdenMath / Puzzles](evidence/arch/session.json) | EdenMath displayed **56**. Puzzles Flip moved, undid, saved **364 bytes**, reloaded in a fresh process and undid again; Fifteen restored tile interiors, gap and counter. Normal exits. |
| Bean / Hex Fiend / Sloth | All launcher/guest **0/0**. Bean retained its projected menu and recovery window, Hex Fiend its menu only, Sloth its main window and guest missing-`lsof` alert. No editor or inspection capability was inferred from those windows. |
| [Vulkan](evidence/arch/surface-pipeline.json) / [EGL](evidence/arch/no-icd/surface-pipeline.json) / [raster](evidence/arch/cpu/surface-pipeline.json) | Both captured frames matched **15,360/15,360** pixels on each backend. All 15,360 changed between frames. The two reference hashes matched 0.9.0 on every route; two Vulkan presents / two EGL draws / two raster draws, respectively. No Vulkan validation or sync finding. Mesa llvmpipe, not a physical GPU claim. |

The earlier three blocker checks, four 0.7.0 sites and four 0.8.0 sites also passed in the same run. Sources, inputs and both installed-file manifests were checked after the suite. [Full transcript](evidence/arch/verification.log) · [Build receipt](evidence/receipt.json) · [Source manifest](evidence/arch/source.sha256) · [0.9.0 measurements](evidence/history/0.9.0/VERIFICATION.md)
