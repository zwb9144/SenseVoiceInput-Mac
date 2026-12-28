#!/bin/zsh
echo "=== 卸载 SenseVoice 本地语音输入法 ==="
osascript -e 'tell application "SenseVoiceInput" to quit' 2>/dev/null || true
launchctl bootout "gui/$(id -u)/com.voiceinput.sensevoice" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/com.voiceinput.sensevoice.plist"
if [[ -d "/Applications/SenseVoiceInput.app" ]]; then
  mv "/Applications/SenseVoiceInput.app" "$HOME/.Trash/SenseVoiceInput.app"
fi
echo "已移入废纸篓；如需清理配置与日志，可手动删除："
echo "  $HOME/Library/Application Support/SenseVoiceInput"
