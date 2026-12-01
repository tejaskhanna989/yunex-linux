#!/usr/bin/env bash
# Separate private X11 sessions for measurement. The ordinary install, publisher
# DMG, original byte stream, and full-suite journals remain untouched.
set -euo pipefail;umask 077;t=$(mktemp -d /qa/yxstate.XXXXXX);out=/qa/proofs/yunx-100-vectors;mkdir "$out";b=;wm=;xv=;trap 'for p in "$b" "$wm" "$xv";do test -z "$p" || kill "$p" 2>/dev/null || :;done;rm -rf -- "$t"' EXIT
export DISPLAY=:98 XAUTHORITY=$t/auth;touch "$XAUTHORITY";xauth add "$DISPLAY" . "$(python3 -c 'import secrets;print(secrets.token_hex(16))')";Xvfb "$DISPLAY" -auth "$XAUTHORITY" -nolisten tcp -noreset -screen 0 1024x768x24 >"$t/display" 2>&1 & xv=$!;for i in {1..100};do xprop -root >/dev/null 2>&1 && break;sleep .04;done;openbox >"$t/wm" 2>&1 & wm=$!
sha256sum /qa/Firefox-161.0.dmg;sha256sum /qa/diag-inputs-070/Firefox.app/Contents/MacOS/XUL
for kind in baseline current legacy-handoff;do
  ver=100;[[ $kind != baseline ]]||ver=090;inst=/qa/yunx-install-$ver;q=/qa/proofs/yunx-$ver;p=$t/$kind;s=$out/$kind;mkdir "$p" "$s";cp -a "$inst" "$p/install";(cd "$p/install" && sha256sum -c --status "$q/install.sha256")
  export XDG_RUNTIME_DIR=$p/run HOME=$p/home YUNX_FRAME_TRACE=$s/trace.jsonl;mkdir -m700 "$XDG_RUNTIME_DIR" "$HOME";dir=$p/install/share/yunx/runtime;cp /qa/yunx-100-sample.py "$dir/frame_sample.py";python3 - "$dir" "$kind" <<'PY'
from pathlib import Path as P
import sys
d=P(sys.argv[1]);p=d/'startup.py';s=p.read_text();line='            self.setup_tls(m)\n';assert s.count(line)==1;p.write_text(s.replace(line,line+'            from frame_sample import attach as observe\n            observe(self,m)\n'))
if sys.argv[2]=='legacy-handoff':
 p=d/'native.py';s=p.read_text();line='                self.spawn()\n';assert s.count(line)==1;p.write_text(s.replace(line,line+"                self.fx[416:] = bytes(len(self.fx)-416)  # comparison: only omit extended vector handoff to a NEW worker\n"))
PY
  diff -u --label installed --label observed "$inst/share/yunx/runtime/startup.py" "$dir/startup.py" >"$s/instrumentation.diff" || test $? -eq 1
  if [[ $kind == legacy-handoff ]];then diff -u --label current --label legacy "$inst/share/yunx/runtime/native.py" "$dir/native.py" >"$s/handoff.diff"||test $? -eq 1;fi
  "$p/install/bin/yunxd" >"$s/broker.log" 2>&1 & b=$!;set +e;timeout 180 "$p/install/bin/yunx" --report "$s/report.json" /qa/Firefox-161.0.dmg >"$s/launcher.log" 2>&1;rc=$?;set -e;kill "$b";wait "$b" || :;b=;test "$rc" = 69;cp "$XDG_RUNTIME_DIR/yunx/missing_symbols.log" "$s/first-use.log";(cd "$inst" && sha256sum -c --status "$q/install.sha256");rm -rf -- "$p";echo "$kind launcher=$rc"
done
python3 -IB /qa/yunx-100-causal.py "$out"
