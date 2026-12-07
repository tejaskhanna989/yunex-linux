# YunX 0.1.1 BETA — partial engineering results

This is **not a release candidate**. Results below concern commit [0f35cb1](https://github.com/tejaskhanna989/yunex-linux/commit/0f35cb13016cccd9508fba58cd586151d8b3ed90) and [GitHub Actions run 46732221939](https://github.com/tejaskhanna989/yunex-linux/actions/runs/46732221939). Full transcripts, fixture and publisher screenshots, input hashes, reports and journal partitions are run artifacts. The complete workflow failed because the unchanged Firefox browser gate and independent baseline Firefox control failed; this is separate from CTest.

## Build and controls

Clean Release builds in x86-64 Arch containers, Vulkan enabled, UID 1000, GitHub Ubuntu host kernel: **GCC and Clang each 10/10 CTests**. Original EdenMath 1.2.2 and regenerated LZFSE media matched their historical SHA-256 values before tests. The publisher's server supplied an incomplete TLS chain, so this public input was fetched without TLS certificate validation and authenticated by its independently specified SHA-256; no unverified bytes are accepted by the test.

The project’s Intel X11 fixtures, not publisher applications, demonstrated: Paper scroll-driven red-to-green repaint, two-way gesture-gated clipboard and clean close; a separately rebuilt resizable Surface fixture demonstrated PID-owned window mapping, guest mouse/key and helper reply, resize 352×174 to 420×240, backing resize and clean exit. Full nested text editing and document lifecycle remain unproved.

Two 160×96 graphics frames each matched **15,360/15,360** pixels on Vulkan, EGL fallback, and CPU raster; all 15,360 pixels changed between frames. Vulkan had 2 presents, EGL 2 draws, raster 2 draws, and the validation log contained no matched validation findings. Frame RGB hashes on all paths: `b9c66343d38b7cf3ecf6e149e2323643a01b030ee2ba3f496957600c113b6fc7`, `48632708ea93574e4b581665a0b26483bde6fbdcf266b74c227324a0368a1a4a`.

## Original publisher diagnostic run

Original publisher containers were downloaded and checked against the historical hashes, executed using a clean installed GCC build, on a private Xvfb/Openbox display. Journal partitions are in order. The observer checks viewability and process ownership but does **not** establish document editing, scrolling or clipboard interactions on these apps. Counts are session-unique first-use rows, not call counts.

| App/version | Launcher / guest | 0.10.0 → candidate rows | Observed window / next stop |
|---|---:|---:|---|
| Bean 3.1.1 | 0 / 0 | 22 → 22 | Projected menu and compatibility recovery window, **not an editor** |
| Hex Fiend 2.17.1 | 0 / 0 | 39 → 39 | Projected menu only |
| Sloth 3.6 | 0 / 0 | 38 → 38 | Main window and guest alert |
| Clipy 1.4.2 | 0 / 0 | 25 → 25 | No mapped client |
| HandBrake 1.8.2 | 69 / no normal return | 12 → 14 | No window; cumulative dispatch budget stop |
| Drawpile 2.2.2 Qt5 Intel | 69 / no normal return | 64 → 64 | No window; guest execute fault at `0x38001040000` |
| Firefox 161.0 | 69 / no normal return | 38 → 39 | No browser; guest NULL write at XUL `+0x33a48f6`. Browser gate exit 1; no renderer IPC or page navigation verified |

HandBrake’s recorded retain at HandBrakeKit `+0x71e2` returned the same readable mapped address `0x6000ffbf8`; this alone does not establish its class or full progress. No opaque release was observed in that run. The independent 0.10.0 **source-rebuild** Firefox control on a separate runner stopped at the original unowned mutex; it is not exact-archive replay. The candidate’s later XUL write needs diagnosis, not a claim that vector transport regressed: a separate instrumented candidate rerun observed 0 incorrect bytes in 149,810 bytes of the self-hosted compiler input and a non-NULL compile result, but later initialization returned NULL and reached the crash path. No XUL patch, page-zero mapping or assertion suppression was used.

The shared journal contained 238 historical versus 241 candidate pairs. Added, in candidate order:

- `libobjc.A.dylib`, `-[NSMutableArray removeLastObject]`
- `libobjc.A.dylib`, `-[NSMutableArray reverseObjectEnumerator]`
- `libSystem.B.dylib`, `_vm_page_size`
- `libSystem.B.dylib`, `_mach_make_memory_entry_64`

Removed: `libSystem.B.dylib`, `_pthread_mutex_trylock` (now implemented rather than deferred). Full paths and partitions are in `journal-diff.json` and the artifacts. These differences describe this run only.

## Remaining release blockers

Implement and prove real nonlocal jump/signal-mask/vector restoration; diagnose Firefox’s later self-hosted initialization failure and Drawpile’s execute fault; establish real mutex owner/error evidence and Intel guest negative/positive tests; implement untitled document creation, nested editing and interaction; repeat EdenMath/Puzzles and full publisher interactions and graphics from the packaged installation; update old site gates with direct evidence; freeze and independently replay the exact packaged candidate; separate publishing permissions and produce the required report. The original release archive and publisher media have not been staged as a replayable release asset. No 0.1.1 prerelease has been published.

## Subsequent control run

[Run 46833292263](https://github.com/tejaskhanna989/yunex-linux/actions/runs/46833292263) tested commit [ca767fe](https://github.com/tejaskhanna989/yunex-linux/commit/ca767fe43d91c82897074bb693ecf73c8817b9c0). GCC and Clang each passed 10/10 CTests, now including an SDK-free Intel guest exercising readable mapped ARC retain/release and unmapped negatives, actual mutex trylock, contention and foreign/double-unlock rejection. The test fixture is generated in runner scratch; `clang` and `ld64.lld` are required for CTest.

The original EdenMath and Puzzles media were downloaded and hash-verified in scratch before the ordered publishers. EdenMath displayed 56; Puzzles Flip moved, undid, saved 364 bytes, reloaded in a fresh process and undid again. Fifteen restored tile interiors, gap and counter. Screenshots and reports are in the Actions artifacts.

At Firefox's historical `libmozglue +0x3cc2b` unlock site, the newly recorded successful trylock of `0x8082adc60` by thread `0x400000490` was followed by an unlock of that same mutex by its tracked owner, result 0. This is direct evidence for that occurrence, not evidence of a working browser. Publisher results otherwise match the earlier partial run. The workflow remains **failed** because the positive Firefox browser gate and independent baseline control fail, not because of CTest.

### Further Crashpad investigation (not a release pass)

Heavy run [46946246948](https://github.com/tejaskhanna989/yunex-linux/actions/runs/46946246948) reached the unsupported Mach port notification and faulted when its error string was null. A bounded Mach error string implementation moved execution onward. Run [46947823154](https://github.com/tejaskhanna989/yunex-linux/actions/runs/46947823154) still ended at an unsupported C++ throw; the newly implemented ephemeral xattr calls showed error 22 for Crashpad attributes. Run [46948726569](https://github.com/tejaskhanna989/yunex-linux/actions/runs/46948726569), after quota-aware ftruncate and random UUID support, still ended at the same unsupported throw. [46949545998](https://github.com/tejaskhanna989/yunex-linux/actions/runs/46949545998) captured no guest helper processes and showed xattr error 22; the empty attribute name remains under investigation. OBS still rejects the reported macOS 10.15.7. These are not functional application passes.

Arch validation [46949554140](https://github.com/tejaskhanna989/yunex-linux/actions/runs/46949554140) passed GCC, Clang and X11 fixtures but failed Firefox; publisher was still running when inspected. Mandatory publisher interaction, Firefox, exact-package replay and independent Release Vulkan qualifications remain open. No release is published.

### Guest formatting and Crashpad database progress

[47052623242](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47052623242) confirmed that implementing bounded `vsnprintf` fixed Crashpad's empty attribute names; it successfully wrote its initialized marker. Audacity then forked a helper but its handler handshake read zero bytes and it stopped at unsupported C++ exception handling. This is progress, not an application pass. [47052624349](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47052624349) passed GCC/Clang and X11, while Firefox failed; publisher remained running at inspection. OBS still refuses the reported OS version.

[47053042611](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47053042611) traced the failed handler handshake: Crashpad double-forks, and its grandchild stops at unresolved `_execvp`. Supporting a safe bundle-scoped replacement for a forked process with inherited IPC, while preserving supervision and lifetime rules, remains necessary; returning fake success would not make this a functional pass. The exact-package replay, Firefox, publisher and Vulkan release gates remain unmet.

[47064646688](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47064646688) tested restricted `execvp`: absolute guest bundle paths follow the existing replacement policy; host PATH searches are never performed. The Crashpad forked grandchild remains outside that policy and fails explicitly, so the handler handshake still fails and Audacity is not functional. [47064648003](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47064648003) passed GCC, Clang and X11 fixtures and failed Firefox; publisher remained running at inspection.

### Drawpile CoreText investigation

[47068658151](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47068658151) identified a missing `kCTFontStyleNameAttribute` global. After adding the style and language attribute keys, [47069610905](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47069610905) progressed to unsupported menu-item font role 12. A bounded Pango Sans fallback for that unlocalized normal role moved [47070626367](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47070626367) to unsupported emphasized-system role 3. Emphasis and font weight must be represented rather than silently flattened. Drawpile still did not reach an interactive pass; GCC/Clang and X11 passed, Firefox and publisher failed.

[47077071032](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47077071032) passed GCC, Clang and X11 fixtures after adding actual Pango bold weight, bounded descriptor recreation and Qt UI role fallbacks, plus BGRX bitmap conversion. Drawpile again mapped a guest-owned Untitled window but stopped on a native write fault at 0xc; this is not interactive or functional qualification. Firefox and publisher jobs failed. The beta gates and release remain open.

### Cooperative thread scheduling experiment

[47500193619](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47500193619) changed guest pthread creation to defer initial execution until a cooperative scheduling point. Its GCC/Clang kernel test failed because it ran the checked-in historical probe, which assumes eager execution. [47500692807](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47500692807) rebuilt the revised probe and passed GCC/Clang and X11. Drawpile got past its previous `QBasicMutex` write fault and mapped an Untitled window but then stopped on native signal 4 at 0x100901422; publisher and Firefox failed. This is not an interactive pass, and no release gate has been waived.

[47501753416](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47501753416) captured Drawpile's signal 4 at `_DP_malloc_simd.cold.1`; its 32 MiB-plus aligned image pool exceeded the old 16 MiB per-object cap. [47502348336](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47502348336) exposed the independent CPU arena limit; after correcting it, [47503043002](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47503043002) passed GCC, Clang and X11 and advanced Drawpile to the nested scheduler limit. Firefox and publisher still failed. The larger aligned allocation is capped at 64 MiB within the existing 96 MiB total arena.

[47503748947](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47503748947) passed GCC, Clang and X11, but Firefox and publisher failed. Deferring work at the nested scheduler bound advanced Drawpile to a one-million-dispatch invocation limit with a guest-owned window; repeated unresolved `CTFontGetGlyphsForCharacters` calls were observed. No rendered interaction, browser, exact-package replay or independent Release Vulkan pass is established.

### CoreText nominal glyph mapping

[47504559518](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47504559518) passed GCC/Clang and X11 with the new bounded Pango/FreeType nominal UTF-16 cmap mapping; it does not perform shaping or promise macOS font parity. Drawpile still hit the invocation budget with a window visible; the diagnostic now shows unresolved CoreText glyph bounding rectangles and advances. Firefox and publisher failed. No universal macOS application compatibility or release readiness is established.

### CoreText horizontal glyph metrics

[47505279469](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47505279469) and [47507001616](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47507001616) passed GCC, Clang and X11 while Firefox and publisher gates still failed. Bounded horizontal advances and ink bounding rectangles now use Pango metrics, including the x86-64 structure-return ABI. These are Linux substitute font metrics, not verified macOS typography; vertical orientations are rejected. In the latter run Drawpile mapped its guest-owned Untitled window but exhausted its invocation budget, with Qt event/TLS activity sampled; this is not an interaction pass. HandBrake still exhausted its startup budget. Exact-package replay and independent Release Vulkan qualification remain open.

### C locale object construction

[47517676490](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47517676490) passed GCC, Clang and X11 with bounded C-locale default/copy constructors and assignment. Clipy now stops with invalid guest memory access instead of unsupported locale destruction; the cause remains unproven. Firefox and publisher still fail; Drawpile maps a window then hits its invocation budget. The C-locale implementation does not claim support for named or dynamically installed facets.

[47518121511](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47518121511) identified Clipy's invalid access as a copy constructor receiving a null locale reference. Implementing `locale::classic()` as a stable reference to the supported immutable C locale yielded [47518858476](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47518858476): GCC/Clang and X11 passed; Clipy exited 0 with no observed window, not an interactive or functional pass. Publisher and Firefox gates still failed. The original null's provenance was not independently established.

### CFArray range append

[47521332123](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47521332123) passed GCC/Clang and X11 with a bounded CFArrayAppendArray implementation and ABI checks for subranges and self-append. Drawpile still reached a mapped window then hit the invocation budget; Clipy exited 0 without an observed window; Firefox still failed at a null write. Publisher and Firefox gates failed. The new array API does not itself demonstrate an application interaction.

### Font metrics, CFNumber and floating classification

[47523532434](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47523532434), [47524257316](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47524257316), and [47525011758](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47525011758) passed GCC, Clang and X11, but Firefox baseline and publisher gates failed. CoreText ascent/descent/leading/underline now use substitute Pango font metrics (not native macOS metrics); CFNumber construction supports the documented scalar encodings; Darwin float classification handles zero, subnormal, normal, infinity and NaN. New ABI probes cover each. In the final run Drawpile mapped Untitled but hit its startup wall deadline, HandBrake hit its deadline without a window, and Firefox hit a null write before a browser window. No interaction pass or release readiness is established.

### libc++ signed integer sort

[47542430403](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47542430403) passed GCC, Clang and X11 with the bounded stateless signed-int libc++ sort specialization, including negative values, extrema, duplicates and empty range tests. Publisher and Firefox still failed: Drawpile mapped Untitled but hit the startup wall deadline; HandBrake reached its deadline without a window; Firefox hit the same null write before a browser window. This specialization does not cover guest comparators or establish an application pass.

### Firefox crash diagnostic

[47545157459](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47545157459) and [47545987196](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47545987196) passed GCC/Clang and X11 but failed publisher/Firefox. Bounded resident function bytes identify the Firefox XUL null write as deliberate crash code referencing `MOZ_CRASH(OOM)`, rather than evidence by itself of an accidental null pointer. The unverified current-frame return candidate lies in XUL at offset `0x6317df`; the call path and underlying failure remain to be proven. Prior diagnostics observed a refused RX `mprotect` shortly beforehand, but no causal inference is established. Executable anonymous VM remains deliberately denied; no sandbox policy was weakened. Exact package replay and independent Release Vulkan gates remain open.

[47546546167](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47546546167) captured candidate call-target bytes near that Firefox crash frame. The apparent predecessor at XUL `0x62746e0` compares a 32-bit field at object offset `0x8e4` to 3; the nearby code conditionally enters the OOM crash path. These are bounded byte-pattern observations, not a validated full unwind or identification of the object's state. GCC/Clang and X11 passed; Firefox and publisher still failed.

### Scoped CFPreferences

[47622883997](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47622883997) failed the compiler gates because a new probe variable collided with an existing declaration; corrected in `fd22853`. Subsequent probes passed but exposed Drawpile requests for current-host, named-suite, any-application and any-user scopes. The broker now stores these as distinct, app-private virtual namespaces; they do not access or share real host preferences, and cross-app global/suite sharing is not implemented. [47626320241](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47626320241) passed GCC, Clang and X11 including scoped write/read/delete/isolation tests. Drawpile again mapped Untitled but hit the startup wall deadline; HandBrake hit the wall deadline and Firefox still hit MOZ_CRASH(OOM). Publisher and Firefox gates failed; no interactive application pass follows from these results.

### Crashpad argument investigation (2026-12-01)

The redacted argument-shape diagnostics in [heavy run 47629459606](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47629459606) show argv consists of the executable, **three empty strings**, and the three `--database=`, `--metrics-dir=`, and `--handshake-fd=` options. `getopt_long` permutes the options before the empty operands, then Crashpad rejects the remaining operands; dropping them in exec or getopt would change legitimate process semantics and is not a fix. Historical Crashpad `CommonStart` appends the caller-supplied argument vector before those generated options, so investigate the provenance of Audacity's `CrashpadConfigurer::mArguments` and missing C++ operations rather than assuming malformed argv in the loader. The exact Audacity/Crashpad source version and origin of these empty values remain to be confirmed. The handler still exits 1; no handshake or functional Audacity pass is established.

[Arch run 47629162044](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47629162044) passed GCC, Clang, and X11 jobs but failed both publisher and Firefox jobs. Mandatory beta gates remain open.

### Crashpad advancement (2026-12-01)

Audacity 3.7.7's [AudacityApp.cpp](https://github.com/audacity/audacity/blob/Audacity-3.7.7/src/AudacityApp.cpp) constructs three crash reporter options using wide formatting. A missing `_vswprintf` caused the three empty arguments: after bounded support was added, [heavy run 47630647942](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47630647942) showed all six option names and no empty operands. The handler then failed because child exec reset the private volume. Preserving the fork child's existing volume snapshot across exec moved it onward; this is **not** shared, synchronized parent/child filesystem semantics. [Heavy run 47631863743](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47631863743) then exposed missing `/dev/urandom`; a bounded virtual read-only entropy stream was added.

[Heavy run 47632162070](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47632162070) reached Crashpad's child-port handshake but stopped at its fatal `server_port.is_valid()` check: `_bootstrap_check_in` is not implemented. Handshake and functional Audacity remain unproven. A correct solution needs appropriately scoped service ownership and lookup, port-right transfer, and event/port-set behavior; returning success or bypassing the check would not be a valid fix. OBS still requires macOS 12.

[Arch run 47632162728](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47632162728) passed GCC, Clang and X11 at last inspection; Firefox failed and publisher was still running. Exact-package replay and independent Release Vulkan qualification are still open.


### Subsequent Audacity and application-loop investigation

The wx launch delegate intentionally sends `stop:` during its initial `run`. The runtime had made that stop permanent, causing the later main-loop invocation to spin. A fresh `run` now resets the stopped state, while termination remains distinct; the X11 Paper fixture exercises the restart. A nonblocking initial CF run-loop turn allows already scheduled work to run before requiring a window.

In [47653220843](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47653220843), this exposed the guest alert “SQLite library failed to initialize”. `malloc_zone_malloc` had been deferred to zero; default and registered zone allocation, plus zone free, are now bounded implementations with guest ABI probes. In [47654136311](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47654136311) Audacity no longer reported that alert, but exited with status 255 from guest code at Audacity offset `0x5eaad`, with no owned window. The cause of that exit is not established. This is not an application pass. OBS continues to reject the reported macOS version.

[47654136820](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47654136820) passed GCC, Clang, and X11 at inspection; Firefox failed and publisher was pending. Exact-package replay and independent Release Vulkan qualification remain open. Do not publish or claim beta readiness.


### Further Audacity configuration observation

The guest created its SessionData directory and wrote a configuration containing the temporary-directory key. A deferred `wcscasecmp` returned zero for every comparison during wx configuration lookup; C-locale bounded `wcscasecmp` and `wcscpy` now have ABI probes. [47655408999](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47655408999) subsequently progressed further, but Audacity still exited 255 without an owned window. The journal includes deferred SysV IPC entry points (`ftok`, `shmget`, `shmat`, `semget`, `semctl`, `semop`); these do not constitute a working cross-process IPC implementation, and their precise role in this exit remains to be established. [47655409416](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47655409416) passed GCC, Clang and X11, with Firefox failing and publisher pending at inspection. These observations are not a functional pass.


### Independent Release graphics fixture builds

[47657008973](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47657008973) built the X11 fixture from separate clean Release trees with GCC and Clang. Both passed the Vulkan software-driver exercise under validation layers, as well as EGL and CPU fallback exercises; this is fixture qualification on the GitHub Arch runner, not hardware-GPU qualification or a real-application functional pass. Both compiler/ctest jobs passed. The publisher and Firefox jobs failed. Exact-package replay remains open, and the release is not ready.


### SysV IPC failure semantics

The generic zero fallback could make unimplemented SysV IPC calls appear to create valid keys, semaphore IDs or shared memory IDs. These entry points now explicitly return Darwin ENOSYS, with guest probes for the documented failure shape; this is a safety correction, **not** a SysV IPC implementation. In [47658610026](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47658610026), Audacity still exited 255 without an owned window. In [47658610426](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47658610426), both Release GCC/Clang build and X11 fixture jobs passed at inspection, Firefox failed, publisher remained pending. A properly isolated, cross-process implementation and functional application tests are still required.


### Exact baseline replay workflow

The manually dispatchable `exact-baseline.yml` downloads only the named original archive from the staging draft, checks the pinned SHA-256 and package manifest, and attempts the original packaged Firefox test in an unprivileged disposable X11 session. [47667672046](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47667672046) failed at input acquisition: the staging release currently has no assets. No package replay or Firefox pass resulted, and the later workflow steps remain unvalidated until the exact archive is available. The beta candidate itself also still requires exact published-package replay after all gates pass.


### Original archive staged and Firefox replayed

The user-supplied original bytes were transferred via a temporary Git object and uploaded by the runner to the existing **draft staging release**; GitHub reports SHA-256 `267f9bbdf2449198c77a31bb05d0c8e7ba37161204a21f009e3cc279843057ba` and 6,762,943 bytes. No beta release was published. [47673477330](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47673477330) downloaded the staged asset, verified its SHA-256 and package manifest, and ran its original 0.10.0 executable against the pinned Firefox. The actual archived binary stopped at `Unlock of unowned mutex`, exit 69, without an owned browser window, renderer IPC, HTML rendering or navigation. This is a failed exact **baseline** browser replay, not an exact candidate-package replay or a successful browser qualification. The runner no longer uploads the asset. Read-only contents permission could not retrieve the draft asset ([47673639245](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47673639245)); contents write permission was restored for draft retrieval, with the token confined to the download step and not supplied to the guest test. Publisher and current Firefox validation still fail.


### Audacity SysV IPC boundary confirmed

[47674530734](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47674530734) observed Audacity calling `ftok` three times and then `shmget`; the latter returned ENOSYS. Its published 3.7.7 `CreateSingleInstanceChecker` returns failure when `shmget` fails, explaining the observed exit without a window. A private-volume `ftok` now computes the Darwin key from the virtual device/inode and project byte, with guest ABI probes. [47674964376](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47674964376) confirmed distinct keys and the remaining `shmget` ENOSYS; this does not implement shared memory or semaphores. [47674964674](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47674964674) passed GCC/Clang and both X11 fixture jobs at inspection; Firefox failed and publisher was pending. Functional application, candidate replay and release remain blocked.


### System malloc-zone callback and Drawpile

Drawpile's SQLite plugin called the default `malloc_zone_t` size function pointer, which was previously zero. The runtime now exposes a typed size callback for its two system zones and a bounded zone-realloc path, with indirect-call and allocation/reallocation ABI probes. The first run [47756979926](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47756979926) failed guest-general because the callback gate used a reserved name; this was corrected. [47757349520](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47757349520) passed GCC/Clang and both X11 jobs. Drawpile advanced past the null execute and mapped an Untitled window, but reached its startup wall deadline; it was not proven interactive. Publisher and Firefox gates still failed, so no release readiness is claimed.


### System-zone direct allocation callbacks

The default and purgeable system zones now expose typed direct malloc, calloc, free and realloc callbacks as well as size, with guest indirect-call probes. In [47764525477](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47764525477), the GCC build and both X11 jobs passed; Clang's first attempt failed guest-guards when a native worker did not initialize, while its rerun passed. The intermittent initialization failure is not explained by that rerun. Drawpile again mapped Untitled but hit the startup wall deadline, and publisher and Firefox gates failed. No interactive Drawpile or release pass is claimed.


### Termination delegate follow-up (2026-12-01)

[Arch run 47779091601](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47779091601) showed the Drawpile spin followed a termination with its window closed; it was not evidence of normal application functionality. The runtime now honors a guest application delegate's `applicationShouldTerminate:` cancellation, with a guest fixture exercising the callback. Deferred termination replies remain explicitly unsupported.

[Arch run 47779984376](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47779984376) passed GCC and Clang builds and X11 fixture jobs, but failed publisher and Firefox gates. Drawpile had one guest-created window and no termination at the wall deadline; this is not a verified interaction. Firefox functionality and candidate exact-package replay remain unverified. No beta release is qualified by these results.


### Firefox fault call-site diagnostics

[Arch run 47788414000](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47788414000) passed GCC/Clang build and X11 fixtures, but failed publisher and Firefox gates. A bounded resident-code sample confirms the apparent fault caller contains a direct call to the `MOZ_CRASH(OOM)` routine. A recent denied RX `_mprotect` request is followed by a conditional failure branch in its caller; the sampled frame is not a validated unwind and does not establish that the denial caused the crash. Executable anonymous memory remains denied pending a safe design. The candidate beta package has not passed exact-package replay and must not be published as qualified.

[Run 47786062684](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47786062684) initially hit intermittent native worker initialization exit 66 on Firefox; the rerun reached the prior fault. The worker mapping failure is unresolved.


### Autorelease and worker follow-up

[Run 47793453194](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47793453194) exposed an unbalanced autorelease-pool stop after Drawpile's window was closed. Pool pop now drains through nested boundaries in reverse order, including autoreleases triggered during release; regression coverage checks nested and stale tokens. This matches the boundary behavior documented by Apple's objc4 `releaseUntil`; whether it caused the observed stop remains unproven because the timing varied. Worker initialization failures now report bounded map-validation or `mmap` details, and a rejection/recovery test passed.

[Run 47794488091](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47794488091) passed GCC and Clang build/guard and X11 fixture jobs. Drawpile hit the wall deadline after mapping an Untitled window; no functional interaction was demonstrated. Firefox and publisher still failed, and exact beta-package replay remains outstanding. The intermittent worker mapping failure was not reproduced in this run; its cause is still unknown.


### Content-view detachment follow-up

[Run 47797841445](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47797841445) passed GCC/Clang and X11 fixture jobs, including a real Intel guest autorelease-boundary probe. Drawpile reached a `setContentView:nil` rejection while closing. The recorded guest call was recovered from that run's publisher artifact; Qt 5.15's `QCocoaWindow` destructor explicitly makes this call. The runtime now detaches the old view, handles an empty content view during paint, input and resize, and the X11 fixture verifies detach/reattach.

[Run 47801243888](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47801243888) passed GCC/Clang and X11 jobs but failed the publisher and Firefox gates. Drawpile passed the previous nil-content rejection and reached the invocation limit while closing, with samples in Qt object and connection destruction. This is not a functional Drawpile pass. Firefox still deliberately faults at the OOM crash routine; the cause is not established. Exact beta-package replay remains outstanding; do not publish as qualified.


### Exact unqualified candidate archive replay

[Run 47804043953](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47804043953) built and froze an **unqualified** installed Arch candidate archive, then downloaded and hash-verified those exact bytes in a separate job before running the original-app tests. Archive SHA-256: `3d5404720bff7b2e95f9beb5e2204209596f80c030f76a6133b6ae0f0523245f`. The archive and detailed evidence are Actions artifacts with a 14-day retention policy, not a release. Internal file hashes also passed. EdenMath displayed 56; Puzzles Flip and Fifteen interactions and fresh-process file reload/undo passed. Firefox exited 69 without a browser window, renderer IPC, HTML render or navigation, so the replay job failed. This archive is not the separately scripted final release package; a final published package must be frozen and tested by its own exact digest.

[Run 47804543748](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47804543748) passed GCC, Clang and X11 jobs; publisher and Firefox failed. The bounded resident-only candidate stack for Firefox's refused RX `mprotect` includes XUL function `+0x630dc0`, also the apparent fault caller's function. These frames are not a validated unwind and correlation does not prove causation. Executable anonymous memory remains denied until a secure design and its isolation tests exist.


### SpiderMonkey backend and Darwin VM investigation

[Run 47806602625](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47806602625) used an isolated diagnostic installation to request four documented SpiderMonkey JIT options off; Firefox read all four but still reached the same OOM fault. [Run 47808062302](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47808062302) additionally requested `JIT_OPTION_disableJitBackend=true`, and confirmed the option was read. The diagnostic avoided the recorded RX promotion refusal but reached XUL `+0x5728824`, whose candidate literal is `MOZ_RELEASE_ASSERT(mHandle.IsValid() && mMapping.IsValid())`; it did not reach a browser. This is not the default-browser gate or a functional pass.

The no-JIT run showed deferred zero values for Darwin `vm_page_size` and a false-success fallback for `mach_make_memory_entry_64`. The runtime now supplies Intel Darwin page size, mask and shift globals and returns `KERN_NOT_SUPPORTED` for unsupported memory-entry creation rather than falsely returning success. An Intel guest checks the constants, failure code and unchanged output arguments. [Run 47812531676](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47812531676) passed GCC/Clang and X11 fixtures; publisher and Firefox gates still failed, and the diagnostic still reached the shared-memory validity assertion. Real transferable Mach memory entries and mappings remain unimplemented; no capability or shared bytes are fabricated.


### Bounded Mach VM operations

The runtime now supports bounded self-task anonymous `mach_vm_allocate`/`vm_allocate` and `mach_vm_deallocate`/`vm_deallocate`, with fixed allocations refusing overlaps. Foreign tasks and unsupported memory-entry mappings return errors rather than fabricated success. The Intel guest checks writable allocated pages, fixed-overlap rejection, foreign-task denial, unsupported mapping and deallocation. This does **not** implement transferable Mach memory entries or cross-process shared memory.

[Run 47818092004](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47818092004) passed GCC and Clang build/guest tests and both X11 fixture jobs; publisher and Firefox gates still failed. The earlier frozen unqualified candidate archive predates these changes and is not a validated release package.


### Shared-backing foundation (not Mach IPC)

[Run 47821895846](https://github.com/tejaskhanna989/yunex-linux/actions/runs/47821895846) passed GCC and Clang 10/10 guest tests and both X11 fixture jobs; publisher and Firefox remained failed. The native worker can now map bounded, resize-sealed, non-executable shared memfds. Two independent sandboxed workers wrote bytes through their guest mappings and observed each other's writes, including after a worker restart. Forking a guest with these mappings is explicitly refused rather than silently copying shared data.

This is an internal mapping primitive only: Mach memory-entry creation, Mach rights transfer and guest shared-memory mapping are **not yet wired up**, and no Firefox or Audacity functional pass follows from this fixture. The earlier candidate archive predates this work and is not qualified for release.
