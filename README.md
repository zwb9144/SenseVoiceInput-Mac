# SenseVoiceInput-Mac

macOS Apple Silicon 上的**本地离线语音输入法**：按一下热键（默认 `F8`）开始连续听写，停顿自动断句识别，文字直接上屏到当前输入框。识别全程在本机 CPU 完成，音频不上传、不联网。

## 特性

- **100% 离线识别**：FunASR llama.cpp 运行时 + SenseVoiceSmall Q8 量化模型 + FSMN-VAD
- **一次按键连续听写**：说完停顿约 0.7 秒自动识别上屏，可连续说多句
- **聊天窗口自动收尾**：按回车或点「发送」后自动退出听写，不用再按一次热键
- **屏幕悬浮提示**：顶部胶囊显示「听写中 · F8 退出」，不抢焦点、不挡鼠标
- **热键可配置**：改根目录 `config.json` 的 `hotkey` 字段，保存即生效，无需重启
- **菜单栏后台运行**：不进 Dock，不打断当前工作窗口

## 安装

1. 下载本仓库（或 `git clone`），进入 `SenseVoiceInput-Mac` 文件夹
2. 双击 `安装.command`
   - 自动安装 Python 依赖
   - 首次运行从 ModelScope 下载约 244 MB 模型并核对 SHA-256（仅此一步需要联网，之后识别全程离线）
   - 拷贝应用到 `/Applications`、同步配置、配置开机自启并启动
3. 按提示在「系统设置 → 隐私与安全性」中打开：
   - **辅助功能**：`语音输入法` 与安装所用的 `python3`
   - **输入监控**：`语音输入法` 与安装所用的 `python3`
   - **麦克风**：首次按热键时允许
4. 在任意输入框按 `F8` 开口说话

> 只支持 macOS Apple Silicon（M1/M2/M3/M4），需要 Python 3。

## 改快捷键

打开 `SenseVoiceInput-Mac/config.json`，修改 `hotkey`：

```json
{
  "hotkey": "option+g"
}
```

常用写法：

| 写法 | 含义 |
|---|---|
| `f8` | 单键 F8（默认，兼容 F8 媒体键） |
| `f9` | 单键 F9 |
| `option+g` | Option + G（推荐，不撞打字） |
| `ctrl+space` | Control + 空格 |
| `cmd+shift+f8` | Command + Shift + F8 |

支持 `f1~f12`、`a~z`、`0~9`、`space`、`tab`、`return`、`escape`、方向键，修饰键为 `cmd / ctrl / opt(alt) / shift`，用 `+` 连接。也可填 macOS 虚拟键码数字。保存即生效，菜单栏「麦」→「打开配置文件（改热键等）…」可一键编辑。

其他常用项见 `使用说明.txt`：`silence_ms`（断句停顿）、`vad_aggressiveness`（抗噪）、`hud` / `hud_position`（悬浮提示）、`idle_timeout`（闲置自动退出）、`mode`（`vad_auto` / `toggle`）。

## 日常使用

| 操作 | 效果 |
|---|---|
| `F8` | 开始 / 退出听写 |
| `Esc` | 取消当前录音并退出 |
| `回车` / 点「发送」 | 发送后自动退出听写 |
| 菜单栏「麦」 | 打开配置文件、状态、样例测试、授权设置、开机自启、退出 |

## 目录结构

```
SenseVoiceInput-Mac/
├── config.json                    # ★ 配置文件（根目录，改热键就改这里）
├── 安装.command                    # 一键安装 + 首次下载模型
├── 卸载.command                    # 卸载
├── 使用说明.txt                    # 详细使用与参数说明
├── com.voiceinput.sensevoice.plist # LaunchAgent 开机自启模板
└── SenseVoiceInput.app/            # 后台菜单栏 App（含脚本、二进制、样例音频）
```

运行时配置、日志与模型位于 `~/Library/Application Support/SenseVoiceInput/` 与 `/Applications/SenseVoiceInput.app/Contents/Resources/models/`。

## 常见问题

- **按热键没反应 / 光标没文字**：几乎都是权限问题。确认「辅助功能」和「输入监控」里**同时**打开了 `SenseVoiceInput` 和 `python3`（菜单栏「麦」→「辅助功能授权设置…」可直达）。
- **看不到菜单栏「麦」**：macOS 会把不常用图标折叠进控制中心，可在控制中心打开，或把 `/Applications/SenseVoiceInput.app` 固定显示。
- **F8 触发了播放/暂停**：说明输入监控没授权成功，热键事件没被拦截；也可以直接把 `hotkey` 改成 `option+g` 之类的组合键。
- **想换电脑用**：整个文件夹拷到新 Mac，双击 `安装.command` 即可。

## 致谢

- [FunASR](https://github.com/modelscope/FunASR) / [SenseVoice](https://github.com/QwenAudio/SenseVoice)（llama.cpp GGUF 运行时与模型）
- 模型权重来自 ModelScope `FunAudioLLM/SenseVoiceSmall-GGUF` 与 `FunAudioLLM/fsmn-vad-GGUF`
- Python 依赖：`sounddevice`、`numpy`、`pyobjc-framework-Quartz`、`webrtcvad-wheels`
