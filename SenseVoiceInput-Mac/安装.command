#!/bin/zsh
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
APP_SRC="$DIR/SenseVoiceInput.app"
APP_DST="/Applications/SenseVoiceInput.app"
AGENT="$HOME/Library/LaunchAgents/com.voiceinput.sensevoice.plist"
CFG_DST="$HOME/Library/Application Support/SenseVoiceInput/config.json"
HOTKEY="$(/usr/bin/python3 -c 'import json,sys; print(str(json.load(open(sys.argv[1]))["hotkey"]).upper())' "$DIR/config.json" 2>/dev/null || echo F8)"

echo "=== SenseVoice 本地语音输入法 · 安装（热键：$HOTKEY）==="
PY="$(command -v python3 2>/dev/null || true)"
if [[ -z "$PY" ]]; then
  echo "未检测到 python3。请先执行 xcode-select --install 或安装 Python 3 后重试。"
  exit 1
fi
echo "使用 Python: $PY"

echo "--- 检查/安装 Python 依赖 ---"
"$PY" -m pip install --user --quiet sounddevice numpy pyobjc-framework-Quartz webrtcvad-wheels
"$PY" - <<'PY'
import sounddevice, numpy, Quartz, webrtcvad
print("依赖校验通过")
PY

echo "--- 安装应用到 /Applications ---"
osascript -e 'tell application "SenseVoiceInput" to quit' 2>/dev/null || true
sleep 1
ditto "$APP_SRC" "$APP_DST"

echo "--- 检查/下载离线识别模型（首次安装需联网，约 244 MB）---"
MODELS="$APP_DST/Contents/Resources/models"
mkdir -p "$MODELS"
ensure_model() {
  local name="$1" url="$2" sha="$3" dst="$MODELS/$name"
  if [[ -f "$dst" ]] && [[ "$(shasum -a 256 "$dst" | awk '{print $1}')" == "$sha" ]]; then
    echo "  ✓ $name 已就位"
    return 0
  fi
  echo "  ↓ 下载 $name（来自 ModelScope FunAudioLLM）"
  if ! curl -fL --retry 2 --connect-timeout 15 "$url" -o "$dst.tmp"; then
    rm -f "$dst.tmp"
    echo "模型下载失败，请检查网络后重新运行本脚本。"
    exit 1
  fi
  local got
  got="$(shasum -a 256 "$dst.tmp" | awk '{print $1}')"
  if [[ "$got" != "$sha" ]]; then
    rm -f "$dst.tmp"
    echo "模型校验失败：$name 期望 $sha，实际 $got"
    exit 1
  fi
  mv "$dst.tmp" "$dst"
  echo "  ✓ $name 校验通过"
}
ensure_model "sensevoice-small-q8.gguf" \
  "https://modelscope.cn/models/FunAudioLLM/SenseVoiceSmall-GGUF/resolve/6f13884973ec2d74b57d2ffdb65f67c95614786f/sensevoice-small-q8.gguf" \
  "4ae45c94422de949b387e2e0fb10d7e14e4c42c69db30c3444ecc7d4b844b7c5"
ensure_model "fsmn-vad.gguf" \
  "https://modelscope.cn/models/FunAudioLLM/fsmn-vad-GGUF/resolve/f04fc3013641c8d59c156e2cbf171c1ad596f74d/fsmn-vad.gguf" \
  "1270f2559c495f4e7b6e739541151027d360761a3fda43fc147034f5719f5479"

codesign --force --deep --sign - "$APP_DST"

echo "--- 同步配置文件 ---"
mkdir -p "$(dirname "$CFG_DST")"
if [[ -f "$CFG_DST" ]] && ! cmp -s "$DIR/config.json" "$CFG_DST"; then
  cp "$CFG_DST" "$CFG_DST.bak.$(date +%Y%m%d%H%M%S)"
  echo "（已备份旧配置）"
fi
cp "$DIR/config.json" "$CFG_DST"
echo "配置已就位：$CFG_DST"

echo "--- 配置开机自启 ---"
mkdir -p "$HOME/Library/LaunchAgents"
cp "$DIR/com.voiceinput.sensevoice.plist" "$AGENT"
launchctl bootout "gui/$(id -u)/com.voiceinput.sensevoice" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$AGENT" 2>/dev/null || echo "（自启可在菜单栏「麦」→「开启开机自启」手动开启）"

echo "--- 启动应用 ---"
open -a "$APP_DST"
sleep 2

echo ""
echo "=== 最后一步：授予权限（只需一次）==="
echo "1) 辅助功能：系统设置 → 隐私与安全性 → 辅助功能 → 打开「语音输入法」和「$PY」"
echo "2) 输入监控：系统设置 → 隐私与安全性 → 输入监控 → 打开「语音输入法」和「$PY」"
echo "3) 麦克风：首次按 $HOTKEY 时允许"
echo ""
echo "授权后按 $HOTKEY 即可开口说话，说完自动上屏。"
echo "改快捷键：编辑 $CFG_DST，或点菜单栏「麦」→「打开配置文件」，保存即生效。"
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
