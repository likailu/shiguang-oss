#!/bin/bash
# 拾光本机版。使用 Python 自带的 SQLite，仅启动一个应用进程。
set -eu
cd "$(dirname "$0")"
address="http://127.0.0.1:5173/"
ready() {
  curl --noproxy '*' -fsS --max-time 2 "${address}api/health" 2>/dev/null | grep -q '"ok":true' &&
    curl --noproxy '*' -fsS --max-time 2 "$address" 2>/dev/null | grep -q '<title>拾光'
}
open_shiguang() {
  if [[ "${SG_OPEN_BROWSER:-1}" == 1 ]]; then
    open "$address"
  fi
}
if ready; then
  open_shiguang
  exit 0
fi
if [[ ! -f dist/index.html || ! -x .venv/bin/python ]]; then
  echo "请参阅 README.md，完成前端构建和项目虚拟环境初始化。"
  exit 1
fi
.venv/bin/python -m backend.local &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for attempt in {1..120}; do
  if ! kill -0 "$pid" 2>/dev/null; then
    echo "启动失败，请检查上面的错误信息和 5173 端口。"
    exit 1
  fi
  if ready; then
    echo "拾光已启动，访问 http://127.0.0.1:5173/ 。保留本窗口，按 Ctrl+C 停止。"
    open_shiguang
    wait "$pid"
    exit 0
  fi
  sleep 0.25
done
echo "未能启动拾光，请检查项目目录权限和 5173 端口。"
exit 1
