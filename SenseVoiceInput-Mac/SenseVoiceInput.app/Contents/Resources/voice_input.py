#!/usr/bin/env python3
"""SenseVoice 本地语音输入法：菜单栏后台运行，F8 触发，说完自动识别上屏。"""
import collections, ctypes, json, os, queue, subprocess, threading, time, wave
from pathlib import Path
import numpy as np, Quartz, sounddevice as sd, webrtcvad
from AppKit import (NSApp, NSApplication, NSBezierPath, NSColor, NSFont, NSMenu, NSMenuItem,
                    NSObject, NSEvent, NSPanel, NSPasteboard, NSPasteboardTypeString, NSScreen,
                    NSStatusBar, NSTextField, NSTimer, NSURL, NSView,
                    NSVariableStatusItemLength, NSVisualEffectBlendingModeBehindWindow,
                    NSVisualEffectMaterialDark, NSVisualEffectView, NSWorkspace,
                    NSFloatingWindowLevel, NSMakeRect, NSNonactivatingPanelMask,
                    NSWindowCollectionBehaviorCanJoinAllSpaces, NSWindowCollectionBehaviorIgnoresCycle,
                    NSWindowCollectionBehaviorStationary)

ROOT = Path(__file__).resolve().parent          # .app/Contents/Resources，随包携带程序与模型
DATA = Path.home() / "Library/Application Support/SenseVoiceInput"
DATA.mkdir(parents=True, exist_ok=True)
CFG_PATH = DATA / "config.json"                # 用户配置：菜单栏可一键打开，改完保存即生效
if not CFG_PATH.exists():
    import shutil
    shutil.copy2(ROOT / "config.json", CFG_PATH)

# 本机实测的 macOS 虚拟键码（Apple Silicon 美式键盘布局）
KEYCODES = {
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97,
    "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
    "a": 0, "b": 11, "c": 8, "d": 2, "e": 14, "f": 3, "g": 5, "h": 4,
    "i": 34, "j": 38, "k": 40, "l": 37, "m": 46, "n": 45, "o": 31,
    "p": 35, "q": 12, "r": 15, "s": 1, "t": 17, "u": 32, "v": 9,
    "w": 13, "x": 7, "y": 16, "z": 6,
    "0": 29, "1": 18, "2": 19, "3": 20, "4": 21,
    "5": 23, "6": 22, "7": 26, "8": 28, "9": 25,
    "space": 49, "tab": 48, "return": 36, "enter": 36,
    "escape": 53, "esc": 53, "delete": 51, "backspace": 51, "forwarddelete": 117,
    "up": 126, "down": 125, "left": 123, "right": 124,
    ",": 43, ".": 47, "/": 44, ";": 41, "'": 39, "[": 33, "]": 30,
    "\\": 42, "-": 27, "=": 24, "`": 50,
}
MOD_MAP = {
    "cmd": Quartz.kCGEventFlagMaskCommand, "command": Quartz.kCGEventFlagMaskCommand, "⌘": Quartz.kCGEventFlagMaskCommand,
    "ctrl": Quartz.kCGEventFlagMaskControl, "control": Quartz.kCGEventFlagMaskControl, "⌃": Quartz.kCGEventFlagMaskControl,
    "opt": Quartz.kCGEventFlagMaskAlternate, "option": Quartz.kCGEventFlagMaskAlternate,
    "alt": Quartz.kCGEventFlagMaskAlternate, "⌥": Quartz.kCGEventFlagMaskAlternate,
    "shift": Quartz.kCGEventFlagMaskShift, "⇧": Quartz.kCGEventFlagMaskShift,
}
MOD_MASK = (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskControl
            | Quartz.kCGEventFlagMaskAlternate | Quartz.kCGEventFlagMaskShift)
MOD_SYMBOL = {Quartz.kCGEventFlagMaskCommand: "⌘", Quartz.kCGEventFlagMaskControl: "⌃",
              Quartz.kCGEventFlagMaskAlternate: "⌥", Quartz.kCGEventFlagMaskShift: "⇧"}

CFG, CFG_MTIME = {}, None
ui_ready = False

def parse_hotkey(value=None):
    """把 'f8' / 'option+g' / 100 解析为 (keycode, modifier_flags, 显示名)。"""
    value = CFG.get("hotkey", "f8") if value is None else value
    if isinstance(value, int):
        return value, 0, str(value)
    parts = [p.strip().lower() for p in str(value).split("+") if p.strip()]
    key, mods = parts[-1] if parts else "f8", parts[:-1]
    flags = 0
    for m in mods:
        if m in MOD_MAP:
            flags |= MOD_MAP[m]
    code = KEYCODES.get(key)
    if code is None:
        print(f"热键无效：{value!r}，回退到 F8", flush=True)
        return 100, 0, "F8"
    label = "".join(MOD_SYMBOL[f] for f in (Quartz.kCGEventFlagMaskControl,
                                            Quartz.kCGEventFlagMaskAlternate,
                                            Quartz.kCGEventFlagMaskShift,
                                            Quartz.kCGEventFlagMaskCommand) if flags & f)
    label += key.upper() if len(key) > 1 else key.upper()
    return code, flags, label

def load_cfg(force=False):
    """检测配置文件修改时间，改完保存即热加载，无需重启应用。"""
    global CFG, CFG_MTIME
    try:
        st = CFG_PATH.stat()
    except OSError as e:
        print(f"配置文件不存在：{e}", flush=True)
        return
    if not force and st.st_mtime_ns == CFG_MTIME:
        return
    try:
        new = json.loads(CFG_PATH.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"配置文件格式错误，沿用旧配置：{e}", flush=True)
        return
    CFG, CFG_MTIME = new, st.st_mtime_ns
    code, _, label = parse_hotkey()
    print(f"配置已加载：hotkey={label}({code}) 文件={CFG_PATH}", flush=True)
    if ui_ready:
        refresh_ui()

def refresh_ui():
    """热键或 HUD 配置改动后同步菜单栏与悬浮提示。"""
    _, _, label = parse_hotkey()
    status_item.button().setToolTip_(f"SenseVoice 本地语音输入（{label} 听写）")
    if hud is not None:
        if not CFG.get("hud", True):
            hud.orderOut_(None)
        else:
            position_hud()
            if state != "idle":
                hud_label.setStringValue_(f"听写中 · {label} 退出")
                hud.orderFrontRegardless()

load_cfg(force=True)
RATE = 16000
FRAME_MS = 20                      # webrtcvad 只支持 10/20/30ms 帧
FRAME_BYTES = RATE * FRAME_MS // 1000 * 2
HIS = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/Frameworks/HIServices.framework/HIServices")
HIS.AXIsProcessTrusted.restype = ctypes.c_bool
LABELS = {"idle": "麦", "rec": "●麦", "busy": "…麦"}

trigger, stop, abort = (threading.Event() for _ in range(3))
audio_q, commit_q = queue.Queue(), queue.Queue()
state, target, menu_item, hud, hud_label, worker_started, last_tap, last_trusted = (
    "idle", None, None, None, None, False, None, None)
last_click = 0.0

class DotView(NSView):
    def drawRect_(self, rect):
        NSColor.systemRedColor().setFill()
        NSBezierPath.bezierPathWithOvalInRect_(self.bounds()).fill()

def position_hud():
    """按配置把悬浮胶囊放到指定位置，改动位置即时生效。"""
    if hud is None:
        return
    w, h = hud.frame().size.width, hud.frame().size.height
    f = NSScreen.mainScreen().frame()
    pos = CFG.get("hud_position", "top")
    if pos == "bottom":
        x, y = f.origin.x + (f.size.width - w) / 2, f.origin.y + 40
    elif pos == "top_right":
        x, y = f.origin.x + f.size.width - w - 20, f.origin.y + f.size.height - h - 34
    else:
        x, y = f.origin.x + (f.size.width - w) / 2, f.origin.y + f.size.height - h - 34
    hud.setFrame_display_(NSMakeRect(x, y, w, h), True)

def build_hud():
    """屏幕悬浮提示：深色胶囊 + 红点，听写时显示、退出即隐藏，不抢焦点不挡鼠标。"""
    global hud, hud_label
    if not CFG.get("hud", True):
        return
    w, h = 186, 38
    hud = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(0, 0, w, h), NSNonactivatingPanelMask, 2, False)
    hud.setLevel_(NSFloatingWindowLevel)
    hud.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                               | NSWindowCollectionBehaviorStationary
                               | NSWindowCollectionBehaviorIgnoresCycle)
    hud.setIgnoresMouseEvents_(True)
    hud.setOpaque_(False)
    hud.setBackgroundColor_(NSColor.clearColor())
    hud.setHasShadow_(True)
    box = NSVisualEffectView.alloc().initWithFrame_(NSMakeRect(0, 0, w, h))
    box.setMaterial_(NSVisualEffectMaterialDark)
    box.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
    box.setWantsLayer_(True)
    box.layer().setCornerRadius_(19.0)
    box.layer().setMasksToBounds_(True)
    box.addSubview_(DotView.alloc().initWithFrame_(NSMakeRect(16, 14, 10, 10)))
    hud_label = NSTextField.alloc().initWithFrame_(NSMakeRect(36, 8, 142, 22))
    hud_label.setEditable_(False)
    hud_label.setBordered_(False)
    hud_label.setDrawsBackground_(False)
    hud_label.setFont_(NSFont.systemFontOfSize_(14))
    hud_label.setTextColor_(NSColor.whiteColor())
    hud_label.setStringValue_(f"听写中 · {parse_hotkey()[2]} 退出")
    box.addSubview_(hud_label)
    hud.setContentView_(box)
    position_hud()

def set_status(text):
    def ui():
        load_cfg()
        menu_item.setTitle_(f"状态：{text}")
        status_item.button().setTitle_(text)
        if hud is not None:
            if text == LABELS["idle"] or not CFG.get("hud", True):
                hud.orderOut_(None)
            else:
                position_hud()
                label = parse_hotkey()[2]
                hud_label.setStringValue_("识别中…" if text == LABELS["busy"] else f"听写中 · {label} 退出")
                hud.orderFrontRegardless()
    Quartz.CFRunLoopPerformBlock(Quartz.CFRunLoopGetMain(), Quartz.kCFRunLoopCommonModes, ui)
    Quartz.CFRunLoopWakeUp(Quartz.CFRunLoopGetMain())

def toggle():
    global target
    print(f"toggle: state={state}", flush=True)
    if state == "idle":
        target = NSWorkspace.sharedWorkspace().frontmostApplication()
        trigger.set()
    else:
        stop.set()

def is_f8_media(event):
    """F8 默认作为媒体键（播放/暂停）：NSSystemDefined subtype=8, key=16(NX_KEYTYPE_PLAY)。"""
    try:
        e = NSEvent.eventWithCGEvent_(event)
        return (e.subtype() == 8 and (e.data1() >> 16) == 16
                and ((e.data1() >> 8) & 0xFF) in (0x0A, 0x0B))
    except Exception:
        return False

def tap_cb(proxy, etype, event, _):
    global last_click
    load_cfg()  # 每次按键顺带检查配置是否改动，改完保存立即生效
    hot_code, hot_mods, _ = parse_hotkey()
    if etype == 14:  # NSSystemDefined：F8 默认被映射成媒体键（播放/暂停）
        if hot_code == 100 and hot_mods == 0 and is_f8_media(event):
            if ((NSEvent.eventWithCGEvent_(event).data1() >> 8) & 0xFF) == 0x0A:
                toggle()
            return None  # 吞掉，避免系统触发播放/暂停
        return event
    if etype == Quartz.kCGEventLeftMouseDown and state != "idle":
        last_click = time.monotonic()
        return event
    if etype == Quartz.kCGEventKeyDown:
        code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
        flags = Quartz.CGEventGetFlags(event)
        if code == hot_code and (flags & MOD_MASK) == hot_mods:
            toggle()
            return None
        if code == 53 and state != "idle":  # Esc 取消
            abort.set(); stop.set()
            return None
        if (code == 36 and state != "idle" and CFG.get("exit_on_enter", True)
                and not (flags & (Quartz.kCGEventFlagMaskCommand | Quartz.kCGEventFlagMaskShift
                                  | Quartz.kCGEventFlagMaskAlternate))):
            # Enter 发送：放行让消息发出，稍后退出听写
            threading.Timer(0.15, stop.set).start()
            return event
    return event

def beep(name):
    if CFG.get("sound", True):
        subprocess.Popen(["afplay", f"/System/Library/Sounds/{name}.aiff"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def record(seconds, device):
    frames = []
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16", device=device,
                        callback=lambda d, *_: frames.append(d.copy())):
        stop.wait(seconds)
    return np.concatenate(frames) if frames else np.zeros((0, 1), np.int16)

def transcribe(wav):
    cmd = [str(ROOT / CFG["binary"]), "-m", str(ROOT / CFG["model"]),
           "--vad", str(ROOT / CFG["vad"]), "-a", str(wav), *CFG.get("extra_args", [])]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=True)
    return "\n".join(line.strip() for line in out.stdout.splitlines() if line.strip())

def paste(text):
    global target
    app = target or NSWorkspace.sharedWorkspace().frontmostApplication()
    if app and NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier() != app.processIdentifier():
        app.activateWithOptions_(0)
    pb = NSPasteboard.generalPasteboard()
    old = pb.stringForType_(NSPasteboardTypeString) if CFG.get("keep_clipboard") else None
    pb.clearContents(); pb.setString_forType_(text, NSPasteboardTypeString)
    if CFG.get("paste", True):
        for down in (True, False):
            e = Quartz.CGEventCreateKeyboardEvent(None, 9, down)
            Quartz.CGEventSetFlags(e, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, e)
    if old is not None:
        threading.Timer(0.6, lambda: (pb.clearContents(), pb.setString_forType_(old, NSPasteboardTypeString))).start()

def commit_worker():
    """按队列顺序逐句转写并上屏，保证不会两句同时粘贴。"""
    n = 0
    while True:
        item = commit_q.get()
        if item is None:
            commit_q.task_done(); return
        n += 1
        try:
            if abort.is_set():
                continue
            wav = DATA / f"utter_{os.getpid()}_{n}.wav"
            with wave.open(str(wav), "wb") as f:
                f.setnchannels(1); f.setsampwidth(2); f.setframerate(RATE)
                f.writeframes(b"".join(item))
            text = transcribe(wav)
            print(f"transcribed: {text!r}", flush=True)
            if text and not abort.is_set():
                paste(text)
                if CFG.get("utterance_sound", False):
                    beep("Tink")
            wav.unlink(missing_ok=True)
        except Exception as e:
            print("识别失败:", e, flush=True); beep("Purr")
        finally:
            commit_q.task_done()

def audio_cb(indata, *_):
    if not stop.is_set() and not abort.is_set():
        audio_q.put(bytes(indata))

def flush_utterance(frames, min_ms):
    if frames and len(frames) * FRAME_MS >= min_ms:
        commit_q.put(list(frames))

def dictation():
    """一次 F8 进入连续听写：静音自动断句 → 识别 → 上屏；发送或再按 F8 退出。"""
    global last_click
    vad = webrtcvad.Vad(int(CFG.get("vad_aggressiveness", 2)))
    silence_ms = int(CFG.get("silence_ms", 700))
    min_ms = int(CFG.get("min_speech_ms", 250))
    max_ms = int(CFG.get("max_seconds", 30)) * 1000
    prefill_n = max(0, int(CFG.get("prefill_ms", 100)) // FRAME_MS)
    idle_timeout = float(CFG.get("idle_timeout", 5))
    click_idle = float(CFG.get("click_idle", 1.2))
    session_max = float(CFG.get("session_max_seconds", 300))
    prefill = collections.deque(maxlen=prefill_n) if prefill_n else None
    buf, speaking, speech_ms, silent_ms = [], False, 0, 0
    started = time.monotonic()
    last_voice = started
    last_click = 0.0

    def check_auto_exit():
        now = time.monotonic()
        if not speaking and now - last_voice > 0.4:
            if idle_timeout and now - last_voice > idle_timeout:
                stop.set(); return True
            if (CFG.get("click_send_exit", True) and last_click > started + 0.3
                    and now - last_click < 2.0 and now - last_voice > click_idle):
                stop.set(); return True
        return False

    while not audio_q.empty():
        audio_q.get_nowait()
    with sd.InputStream(samplerate=RATE, channels=1, dtype="int16",
                        device=CFG.get("input_device"), blocksize=RATE * FRAME_MS // 1000,
                        callback=audio_cb):
        while not stop.is_set() and not abort.is_set():
            if session_max and time.monotonic() - started > session_max:
                stop.set(); break
            if check_auto_exit():
                break
            try:
                frame = audio_q.get(timeout=0.05)
            except queue.Empty:
                check_auto_exit()
                continue
            if len(frame) != FRAME_BYTES:
                continue
            voiced = vad.is_speech(frame, RATE)
            if voiced:
                last_voice = time.monotonic()
            if not speaking:
                if prefill is not None:
                    prefill.append(frame)
                if voiced:
                    speaking = True
                    buf = (list(prefill) if prefill else []) + [frame]
                    speech_ms, silent_ms = FRAME_MS, 0
            else:
                buf.append(frame)
                if voiced:
                    speech_ms += FRAME_MS; silent_ms = 0
                else:
                    silent_ms += FRAME_MS
                if silent_ms >= silence_ms or speech_ms >= max_ms:
                    flush_utterance(buf, min_ms)
                    buf, speaking, speech_ms, silent_ms = [], False, 0, 0
    if not abort.is_set():
        flush_utterance(buf, min_ms)

def worker():
    global state
    threading.Thread(target=commit_worker, daemon=True).start()
    while True:
        trigger.wait(); trigger.clear()
        state = "rec"; stop.clear(); abort.clear(); set_status(LABELS[state]); beep("Pop")
        if CFG.get("mode", "vad_auto") == "vad_auto":
            dictation()
        else:  # toggle：按一次开始，再按一次识别上屏
            data = record(CFG.get("max_seconds", 30), CFG.get("input_device"))
            state = "busy"; set_status(LABELS[state])
            if abort.is_set() or len(data) < RATE // 5:
                state = "idle"; set_status(LABELS[state]); beep("Purr"); continue
            wav = DATA / "last.wav"
            with wave.open(str(wav), "wb") as f:
                f.setnchannels(1); f.setsampwidth(2); f.setframerate(RATE); f.writeframes(data.tobytes())
            try:
                text = transcribe(wav)
            except Exception as e:
                print("识别失败:", e); beep("Purr")
            else:
                print(f"transcribed: {text!r}", flush=True)
                if text: paste(text); beep("Tink")
                else: beep("Purr")
        state = "idle"; set_status(LABELS[state])
        if abort.is_set(): beep("Purr")

class AppDelegate(NSObject):
    def applicationDidFinishLaunching_(self, note):
        global status_item, menu_item, ui_ready
        pidfile = DATA / "app.pid"
        try:
            os.kill(int(pidfile.read_text()), 0)
            NSApp.terminate_(None); return
        except (FileNotFoundError, ValueError, ProcessLookupError):
            pidfile.write_text(str(os.getpid()))
        bar = NSStatusBar.systemStatusBar()
        status_item = bar.statusItemWithLength_(NSVariableStatusItemLength)
        status_item.button().setTitle_("麦")
        status_item.button().setToolTip_(f"SenseVoice 本地语音输入（{parse_hotkey()[2]} 听写）")
        menu = NSMenu.alloc().init()
        menu_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("状态：麦", None, "")
        menu.addItem_(menu_item)
        cfg_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("打开配置文件（改热键等）…", "openConfig:", "")
        cfg_item.setTarget_(self); menu.addItem_(cfg_item)
        test = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("样例测试（粘贴到当前窗口）", "selftest:", "")
        test.setTarget_(self); menu.addItem_(test)
        settings = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("辅助功能授权设置…", "openSettings:", "")
        settings.setTarget_(self); menu.addItem_(settings)
        auto = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("开启开机自启", "enableAutostart:", "")
        auto.setTarget_(self); menu.addItem_(auto)
        menu.addItem_(NSMenuItem.separatorItem())
        menu.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("退出", "terminate:", ""))
        status_item.setMenu_(menu)
        build_hud()
        ui_ready = True
        print(f"启动完成 pid={os.getpid()} 配置={CFG_PATH} 热键={parse_hotkey()[2]}", flush=True)
        if not self.install_tap():
            NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                2.0, self, "retryTap:", None, True)

    def install_tap(self):
        global worker_started, last_tap, last_trusted
        mask = ((1 << Quartz.kCGEventKeyDown) | (1 << Quartz.kCGEventLeftMouseDown)
                | (1 << 14))  # 普通键 + 鼠标点击 + 媒体功能键
        tap = Quartz.CGEventTapCreate(Quartz.kCGHIDEventTap, Quartz.kCGHeadInsertEventTap,
                                      Quartz.kCGEventTapOptionDefault, mask, tap_cb, None)
        ok = tap is not None
        trusted = HIS.AXIsProcessTrusted()
        if ok:
            src = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
            Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetMain(), src, Quartz.kCFRunLoopCommonModes)
            Quartz.CGEventTapEnable(tap, True)
            if not worker_started:
                threading.Thread(target=worker, daemon=True).start()
                worker_started = True
        status_item.button().setTitle_("麦" if ok else "!麦")
        if ok != last_tap or trusted != last_trusted:
            print(f"pid={os.getpid()} trusted={trusted} tap={'ok' if ok else 'fail'}", flush=True)
            last_tap, last_trusted = ok, trusted
        return ok

    def retryTap_(self, timer):
        if self.install_tap():
            timer.invalidate()

    def selftest_(self, _):
        def run():
            global target
            target = NSWorkspace.sharedWorkspace().frontmostApplication()
            paste(transcribe(ROOT / "sample.wav"))
        threading.Thread(target=run, daemon=True).start()

    def openConfig_(self, _):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(CFG_PATH)))

    def openSettings_(self, _):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_("x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"))

    def enableAutostart_(self, _):
        plist = Path.home() / "Library/LaunchAgents/com.voiceinput.sensevoice.plist"
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], capture_output=True)

if __name__ == "__main__":
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(0)  # NSApplicationAccessory：不出现在 Dock，不抢焦点
    delegate = AppDelegate.alloc().init()
    app.setDelegate_(delegate)
    app.run()
