# YunX 0.10.0 — Intel macOS apps on x86-64 Arch Linux

The four specific 0.9.0 stops were cleared on the original DMGs. Clipy 1.4.2 now returns 0 without a mapped client. HandBrake, Drawpile and Firefox still stop (69) at different, identified boundaries. None of the four has a verified usable UI. EdenMath, Puzzles and the three previously measured utility behaviors were retested separately.

[Application results and journal deltas](VERIFICATION.md) · [Four site checks](evidence/arch/progress-gate.json) · [Firefox byte comparison](evidence/arch/vector-control/comparison.json) · [Arch build & X11 transcript](evidence/arch/verification.log) · [Implementation limits](ENGINE.md)

## Run the packaged Arch installation

```sh
sudo pacman -S --needed python tk 7zip cairo pango fontconfig ttf-dejavu libx11 libglvnd mesa capstone sqlite openssl-3 vulkan-icd-loader vulkan-swrast
tar -xzf YunX-0.10.0-arch-x86_64.tar.gz
cd YunX-0.10.0
sha256sum --quiet -c SHA256SUMS
./yunx --version
./yunx --report "$PWD/launch-1.json" "/path/to/Some Editor.app"
```

Run as a normal user on X11, with a private `$XDG_RUNTIME_DIR`. Keep your hardware Vulkan ICD installed if applicable; `vulkan-swrast` provides software Vulkan. Use trusted inputs in a disposable session: the filtered worker is **not** a hardened security boundary. No Apple SDK, macOS VM, privileged image mount or host-side guest command is required. Close old clients and let their `yunxd` exit before switching installations.

`./yunx --info <input>` inspects without executing. `./yunx-mount <image.dmg>` stages an identified bundle; use `--member 'Volume/Chosen.app'` when needed. The default prefix is `~/.local/share/yunx/prefix` (`XDG_DATA_HOME` is respected).

## Reading a result

`metal.device_probe` is not a swapchain. `metal.vk_presents` counts actual Vulkan presentations; `surface_compositor.egl_draws` and `cpu_draws` are separate paths. The default is `YUNX_METAL_BACKEND=auto`; `egl` bypasses Vulkan, `cpu` bypasses both graphics APIs for surfaces, and `off` also returns nil to Metal device queries. A software Vulkan ICD is still Vulkan, not the EGL fallback. Only the independent window-capture oracle grades visible output.

`launcher_exit=69` means a runtime stop, not a normal guest return. Inspect `stopped`, `active_stage`, `memory_stop`, `metal`, `helper_processes` and `missing_first_use`. The session journal is `$XDG_RUNTIME_DIR/yunx/missing_symbols.log`, one deduplicated JSON pair per line. A recovery interface, projected menu or error alert is not a usable document/browser window.

On a multi-image launch, `dispatch_queues.samples` includes the attribute, queue and return site; `utf8_fallback` records only safe empty-string returns, not ordinary string conversions. `image_table` reports the live count, two independent limits and sampled `dlopen` returns. `native_execution.vector_state_restarts` counts replacements carrying live extended vector state; it is not an instruction count. The [paired Firefox control](evidence/arch/vector-control/comparison.json) compares actual compiler input with the independently inflated bytes from the publisher's Intel XUL. The ordinary launch has no publisher-specific breakpoints.

`abi_progress` identifies guarded empty hooks, resolved weak services, returned allocations, static block copies, default-log decisions and sysctl output bytes. The [native control](evidence/arch/gcc/cocoa-probe-optional-abi.json) proves that genuinely empty call sites return zero. It is separate from the publisher journal. A NULL jump or bad return is **not** automatically recoverable.

For startup loops, inspect `native_execution.budget.windows` and `last_limit`: the unit is a dispatch return, not a basic block. To compare with the old boundary, use a **separate run and report**, e.g. `YUNX_CALL_BUDGET=32000 ./yunx --report old-budget.json Example.app`. Default 250,000, permitted range 1–250,000; wall/time and cumulative limits remain. `anonymous_vm.samples` records large successful Linux reservations and clean refusals. The `set_storage` subsection of `objective_c.class_realization` shows typed growth and sampled initialized-bucket counts.

For a failed store inspect `write_faults.events` in the launch report or `$XDG_RUNTIME_DIR/yunx/write_faults.jsonl` (private, size-limited; created only on use). It gives the faulting guest PC, destination, registers, instruction bytes, module/function offsets when known, and active/recent hosted calls. Addresses are in the **guest**. `memory_stop.stack_word` is not a backtrace. A failed read, refused `mmap` flag or exhausted budget is not logged as a store. See also `last_rejected_abi` on multi-image runs. A report path must be a **new** file.

## Build and repeat

```sh
sudo pacman -S --needed base-devel clang lld cmake capstone vulkan-headers vulkan-icd-loader
for cxx in g++ clang++; do
  cmake -S . -B "build-$cxx" -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_COMPILER="$cxx"
  cmake --build "build-$cxx" --parallel 1
  ctest --test-dir "build-$cxx" --output-on-failure || break
done
```

The default builds the Vulkan plugin. `-DYUNX_VULKAN=OFF` explicitly builds an EGL/CPU-only installation (the positive Vulkan X11 gate then cannot pass). The same ten CTest modes run; `guest-guards` also exercises concurrent and derived queues, stable C-string returns, object/override precedence, restart of a cross-page vector store, and 48-image admission at startup and runtime. Negative controls are separate from the shared publisher journal. The full VM success test needs an address-space limit that permits roughly 4.3 GiB of virtual space; this is **not** a physical RAM requirement. For X11 install `xorg-server-xvfb xorg-xauth xorg-xprop xorg-xwininfo xdotool openbox`; add `vulkan-validation-layers` and set `YUNX_VALIDATE_VK=1` to enable the validation-layer run. Keep `:93` free, allow at least 2 GiB of scratch space, and obtain the six utility/heavy inputs plus Firefox listed in [SOURCES.md](SOURCES.md).

```sh
YUNX_EVIDENCE_DIR="$PWD/proofs/full" bash scripts/verify.sh \
  "/path/to/Firefox 161.0.dmg" "/path/to/Bean.app" "/path/to/Hex_Fiend_2.17.1.dmg" \
  "/path/to/Sloth.app" "/path/to/Clipy_1.4.2.dmg" "/path/to/HandBrake-1.8.2.dmg" \
  "/path/to/Drawpile-2.2.2-Qt5-x86_64.dmg"
```

The Firefox gate requires a mapped browser, renderer IPC and rendered, navigable local HTML; it is not relaxed to accept startup progress. The [0.9.0 measurements and replay](evidence/history/0.9.0/VERIFICATION.md) and the earlier downloads are unchanged.

The `guest-general` CTest builds an SDK-free Intel Darwin ABI fixture in temporary scratch using `clang` and `ld64.lld`; both are required even when the host build uses GCC.
