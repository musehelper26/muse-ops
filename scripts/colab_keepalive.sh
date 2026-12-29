#!/usr/bin/env bash
# Colab T4 心跳保活（google-colab-cli 官方 CLI，在 GitHub Actions 里跑，不依赖本机）
#
# 需要的 Secret：COLAB_TOKEN_JSON
#   = google-colab-cli 登录后 keyring 里那条 token JSON（{"token":..., "refresh_token":..., "client_id":..., ...}）
# 可选 Variables：COLAB_SESSION（默认 colab）、COLAB_GPU（默认 T4）
#
# 逻辑：每小时用 colab exec 往内核发一行打印（= kernel activity，防闲置回收）；
#       心跳失败就 colab new --gpu T4 重新申请；sessions.json 用 Actions 缓存跨运行保存。
set -uo pipefail

CFG="$HOME/.config/colab-cli"
mkdir -p "$CFG"

if [ -z "${COLAB_TOKEN_JSON:-}" ]; then
  echo "::notice::COLAB_TOKEN_JSON 未配置 —— 跳过 Colab 保活（等拿到 Google OAuth 授权后再启用）"
  exit 0
fi

# token.json：CLI 在无桌面 keyring 时读这个明文文件（~/.config/colab-cli/token.json）
printf '%s' "$COLAB_TOKEN_JSON" > "$CFG/token.json"
chmod 600 "$CFG/token.json" || true

echo "[keepalive] 安装 google-colab-cli ..."
python3 -m pip install -q --disable-pip-version-check google-colab-cli || { echo "pip install failed"; exit 1; }
colab version || true

SESSION="${COLAB_SESSION:-colab}"
GPU="${COLAB_GPU:-T4}"

heartbeat() {
  printf 'import datetime\nprint("muse-heartbeat", datetime.datetime.now().isoformat())\n' \
    | timeout 150 colab exec -s "$SESSION" --timeout 100
}

echo "[keepalive] 心跳检测 session=$SESSION"
if heartbeat; then
  echo "[keepalive] OK：会话存活，已续一次 kernel activity"
else
  echo "[keepalive] 心跳失败 → 重新申请 GPU 会话（--gpu $GPU）"
  timeout 280 colab new -s "$SESSION" --gpu "$GPU" </dev/null || echo "[keepalive] colab new 非 0 退出（配额不足/暂不可用）"
  sleep 3
  heartbeat || echo "[keepalive] 重建后心跳仍失败（可能今日 GPU 配额受限）"
fi

colab sessions || true
echo "[keepalive] done"
