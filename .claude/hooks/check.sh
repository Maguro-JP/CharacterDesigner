#!/usr/bin/env bash
# 編集のたびに走る検査
# 落ちたら exit 2 で止め、出力を Claude に返す。通れば黙る。
# コマンドは bootstrap.sh が推定した。違っていればここを直す。
set -uo pipefail
input="$(cat)"
# 自分が止めた直後の再実行では走らない（無限ループ防止）
if python3 -c 'import json, sys; sys.exit(0 if json.load(sys.stdin.buffer).get("stop_hook_active") else 1)' <<<"$input" 2>/dev/null; then exit 0; fi  # no-fake: ignore（読めない入力では、Traceback を出さずに、いつも通り走る）
cd "$(git rev-parse --show-toplevel)"
# コマンドが見つからなかったので何もしない。分かったら足す。
exit 0
