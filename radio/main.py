import ctypes as ct, threading, time, queue, webbrowser
import tkinter as tk
from tkinter import messagebox
from . import components as parts
from appearance import theme, BG, NIGHT as NAVY, PAPER as CARD, INK, MUTED as SUB, LINE, FIELD as PALE, FONT
from .local_engine import Models, ROOT, DISCORD, MODES, SAPI, VERSION, vp, ve
from . import desktop as dm

BLUE = "#848EFF"
RED = "#E66B72"


def label(p, txt="", size=10, fg=INK, bold=False, **kw):
    return tk.Label(
        p,
        text=txt,
        font=(FONT, size, "bold" if bold else "normal"),
        fg=fg,
        bg=kw.pop("bg", p.cget("bg")),
        anchor="w",
        **kw,
    )


def button(p, txt, cmd, bg=PALE, fg=BLUE, **kw):
    return tk.Button(
        p,
        text=txt,
        command=cmd,
        font=(FONT, 10, "bold"),
        bg=("#515BC0" if bg == BLUE else bg),
        fg=fg,
        bd=0,
        activebackground=LINE,
        activeforeground=INK,
        padx=12,
        pady=7,
        relief="flat",
        cursor="hand2",
        highlightthickness=0,
        **kw,
    )


def row(p, bg=None, **opts):
    f = tk.Frame(p, bg=bg or p.cget("bg"))
    f.pack(fill="x", **opts)
    return f


def value(w):
    return w.get("1.0", "end-1c").strip()


def fill(w, text):
    w.delete("1.0", "end")
    w.insert("1.0", text)
    w.edit_reset()
    w.edit_modified(False)


def tick(p, txt, var, callback=None):
    return tk.Checkbutton(
        p,
        text=txt,
        variable=var,
        command=callback,
        bg=p.cget("bg"),
        fg=INK,
        activebackground=p.cget("bg"),
        selectcolor=PALE,
        activeforeground=INK,
        font=(FONT, 10),
        cursor="hand2",
        highlightthickness=0,
        bd=0,
    )


class App:
    def __init__(self, root, qa=False):
        self.root = root
        self.qa = qa
        root.title("Live Translator Local  ·  한→영 무전  ·  " + VERSION)
        root.configure(bg=BG)
        # Keep both dialogs usable on a small display with large Windows fonts.
        native = root.winfo_fpixels("1i") / 96
        factor = min(
            native,
            max(0.85, (root.winfo_screenheight() - 120) / 650),
            max(0.85, (root.winfo_screenwidth() - 35) / 785),
        )
        if factor < native:
            root.tk.call("tk", "scaling", factor * 96 / 72)
        self.scale = factor
        self.px = lambda v: round(v * self.scale)
        w, h = self.px(845), self.px(726)
        root.geometry(f"{min(w, root.winfo_screenwidth() - 18)}x{min(h, root.winfo_screenheight() - 70)}")
        root.minsize(self.px(730), self.px(570))
        root.iconbitmap(str(ROOT.parent / "assets/app.ico"))
        theme(root)
        self.events = queue.SimpleQueue()
        self.cfg = dm.load()
        self.models = Models(self.cfg["mode"])
        try:
            self.lib = vp.Library()
        except (ValueError, KeyError, OSError, TypeError, AttributeError):
            # A broken personal store must not lock the user out of text or Windows speech.
            self.lib = vp.Library(empty=True)
            self.models.fallback = "개인 음성을 읽지 못했습니다. 원본을 보존하고 Windows 영어를 사용합니다."
            self.cfg["voice"] = ""
        if self.cfg["voice"] and (self.cfg["voice"] not in self.lib.items or not parts.ready("pocket")):
            self.cfg.update(voice="", auto=False)
            self.models.fallback = "개인 목소리를 다시 선택하세요. 자동 TTS를 껐습니다."
        self.pending_auto = None
        self.cfg["auto"] = False  # Require an explicit choice for each session.
        self.busy = ""
        self.job = 0
        self.history = []
        self.stop = threading.Event()
        self.release = threading.Event()
        self.settings = None
        self.overlay = None
        self.overlay_timeout = None
        self.bind_warning = ""
        self.auto = tk.BooleanVar(value=self.cfg["auto"])
        self.create()
        self.keys = None if qa else dm.Keys(self.post)
        if self.keys:
            self.keys.updates.put(self.cfg["keys"])
        self.sync()
        root.protocol("WM_DELETE_WINDOW", self.close)
        if self.models.fallback:
            self.tell(self.models.fallback, True)
        for widget in (self.left, self.right, root):
            widget.bind("<Control-Return>", lambda e: self.translate())
        root.bind("<Escape>", lambda e: self.cancel())
        self.mic.bind("<ButtonRelease-1>", lambda e: self.end_mic(), add="+")
        root.after(24, self.handle)

    def create(self):
        bar = row(self.root, NAVY)
        logo = tk.Canvas(bar, width=40, height=38, bg=NAVY, highlightthickness=0)
        logo.pack(side="left", padx=(20, 8), pady=13)
        for i, n in enumerate((6, 16, 27, 13, 23, 8)):
            x = 5 + 6 * i
            logo.create_line(
                x,
                19 - n / 2,
                x,
                19 + n / 2,
                width=4,
                capstyle="round",
                fill="#5CE5C3" if i < 3 else "#8EABFF",
            )
        tk.Label(bar, text="한→영 무전 · TTS", font=("Segoe UI", 17, "bold"), fg="white", bg=NAVY).pack(
            side="left"
        )
        label(bar, "Hy-MT3" if self.models.full else "기본 번역", 9, "#69E6C6", True).pack(
            side="left", padx=14
        )
        button(bar, "설정", self.configure, "#2B4162", "white").pack(side="right", padx=(6, 20))
        button(bar, "Discord  ↗", lambda: webbrowser.open(DISCORD), "#2B4162", "white").pack(side="right")
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=21, pady=(12, 10))
        bottom = row(body, side="bottom", pady=(5, 0))
        self.info = label(
            bottom,
            "설정에서 오디오 장치를 선택하세요."
            if not self.cfg["output"]
            else "준비됨  ·  게임 전에 모델을 예열할 수 있습니다.",
            9,
            SUB,
        )
        self.info.pack(side="left", fill="x", expand=True)
        self.hw = label(bottom, MODES[self.models.mode], 9, SUB, True)
        self.hw.pack(side="right")
        tools = row(body, pady=(0, 10))
        label(tools, "한국어  →  영어", 14, INK, True).pack(side="left")
        button(tools, "모델 예열", self.warm).pack(side="right")
        button(tools, "내 목소리", lambda: self.configure(True), CARD, INK).pack(side="right", padx=7)
        self.bar1 = tools
        self.left, self.right = None, None
        for en in [False, True]:
            panel = tk.Frame(body, bg=CARD, highlightbackground=LINE, highlightthickness=1)
            panel.pack(fill="both", expand=True, pady=(0, 10))
            head = row(panel, padx=15, pady=(9, 2))
            label(head, "EN   영어 대본" if en else "KO   한국어 입력", 10, BLUE, True).pack(side="left")
            if en:
                button(head, "복사", self.copy, CARD, SUB).pack(side="right")
                button(head, "TTS 예문", self.sample, CARD, BLUE).pack(side="right")
                label(head, "전송 전에 수정할 수 있습니다", 9, SUB).pack(side="right")
            else:
                button(head, "지우기", self.clear, CARD, SUB).pack(side="right")
                button(head, "예문", self.example, CARD, SUB).pack(side="right")
            editor = tk.Text(
                panel,
                wrap="word",
                height=2,
                padx=3,
                pady=3,
                spacing2=3,
                bd=0,
                highlightthickness=0,
                undo=True,
                font=("Segoe UI" if en else FONT, 15 if en else 13),
                fg=INK,
                bg=CARD,
                insertbackground=BLUE,
            )
            editor.pack(fill="both", expand=True, padx=14, pady=(0, 4))
            lower = row(panel, padx=15, pady=(2, 13))
            if not en:
                self.left = editor
                editor.bind("<<Modified>>", self.invalidate)
                self.mic = button(lower, "", None, NAVY, "white")
                self.mic.pack(side="left")
                self.mic.bind("<ButtonPress-1>", lambda e: self.start_mic())
                self.meter = tk.Canvas(lower, width=80, height=20, highlightthickness=0, bg=CARD)
                self.meter.pack(side="left", padx=9)
                self.level(0)
                self.toenglish = button(lower, "번역하기   Ctrl+Enter", self.translate, BLUE, "white")
                self.toenglish.pack(side="right")
            else:
                self.right = editor
                editor.bind("<<Modified>>", self.changed_script)
                self.play = button(lower, "", self.say, BLUE, "white")
                self.play.pack(side="left")
                self.halt = button(lower, "", self.cancel, BG, INK)
                self.halt.pack(side="left", padx=6)
                tick(lower, "번역 후 자동 TTS", self.auto, self.toggle).pack(side="right")
        detail = row(body, CARD, pady=(0, 6))
        self.details = label(detail, "", 9, SUB, True)
        self.details.pack(side="left", padx=14, pady=10, fill="x", expand=True)
        button(detail, "변경", self.configure, CARD, BLUE).pack(side="right")
        last = row(body)
        label(last, "최근 번역", 10, INK, True).pack(side="left")
        label(last, "창을 닫으면 기록이 사라집니다", 9, SUB).pack(side="right")
        self.recent = tk.Listbox(
            body,
            height=3,
            bd=0,
            highlightthickness=0,
            bg=BG,
            fg=SUB,
            font=("Segoe UI", 11),
            selectbackground=PALE,
            selectforeground=BLUE,
            activestyle="none",
            cursor="hand2",
        )
        self.recent.pack(fill="x", pady=3)
        self.recent.bind("<<ListboxSelect>>", self.recall)
        self.left.focus_set()

    def tell(self, txt, error=False):
        self.info.configure(text=txt[:78], fg=RED if error else SUB)

    def post(self, topic, data):
        self.events.put((topic, data))

    def sync(self):
        rec, send, end = self.cfg["keys"]
        self.mic.configure(text="●  누르고 말하기   " + rec)
        self.play.configure(text="▶  TTS 재생   " + send)
        self.halt.configure(text="■  중지   " + end)
        self.details.configure(
            text=f"{self.cfg['voice'] or SAPI}   ·   {self.cfg['speed']}%     →     {(self.cfg['output'] or '출력 미지정')[:42]}"
        )
        self.auto.set(self.cfg["auto"])
        self.hw.configure(text=self.models.title())

    def level(self, v):
        self.meter.delete("all")
        for i in range(10):
            self.meter.create_rectangle(
                i * 8, 5, i * 8 + 5, 16, width=0, fill="#11B994" if i < round(v * 30) else "#DBE5EE"
            )

    def changed_script(self, e):
        if self.right.edit_modified():
            self.right.edit_modified(False)
            if self.busy in ("play", "translate", "record"):
                self.cancel()

    def invalidate(self, e):
        if self.left.edit_modified():
            self.left.edit_modified(False)
            if self.busy in ("translate", "record", "play"):
                self.cancel()
            if self.right:
                fill(self.right, "")

    def clear(self):
        self.cancel()
        fill(self.left, "")
        fill(self.right, "")

    def example(self):
        self.clear()
        fill(self.left, "4분대, 우리가 측면으로 공격할 테니까 너희도 같이 정면에서 공격해 줄래?")

    def sample(self):
        self.clear()
        fill(self.right, "Squad four, we'll flank them. Can you attack from the front at the same time?")
        self.tell("영어 예문입니다. 출력 장치를 확인한 뒤 TTS 재생을 누르세요.")

    def copy(self):
        if value(self.right):
            self.root.clipboard_clear()
            self.root.clipboard_append(value(self.right))
            self.tell("영어 대본을 복사했습니다.")

    def recall(self, e):
        sel = self.recent.curselection()
        if sel and not self.busy:
            _, a, b = self.history[sel[0]]
            fill(self.left, a)
            fill(self.right, b)
            self.tell("최근 대본을 불러왔습니다.")

    def toggle(self):
        if self.busy:
            self.cancel()
            self.pending_auto = None
            self.cfg["auto"] = False
            self.sync()
            return
        obj = dict(self.cfg, auto=self.auto.get())
        try:
            if obj["auto"]:
                dm.reference(obj["output"])
                if not messagebox.askyesno(
                    "자동 TTS",
                    f"검사를 통과한 번역을 다음 장치로 자동 재생합니다.\n\n{obj['output']}\n\n가상 케이블은 다른 앱으로 전달될 수 있습니다. 켤까요?",
                ):
                    return
            dm.save(obj)
            self.cfg = obj
        except (ValueError, OSError):
            self.tell("설정에서 먼저 사용할 출력 장치를 선택하세요.", True)
        finally:
            self.sync()

    def raw(self):
        name = self.cfg["voice"]
        if not name:
            return None
        if not parts.ready("pocket"):
            raise ValueError("무전 관리에서 Pocket을 등록하세요.")
        if name not in self.lib.items:
            raise ValueError("저장된 목소리를 다시 선택하세요.")
        return self.lib.items[name]

    def launch(self, kind, fn, desc):
        if self.busy:
            self.tell("처리 중입니다. 완료를 기다리거나 중지를 누르세요.")
            return
        self.job += 1
        idx = self.job
        self.busy = kind
        self.pending_auto = self.cfg.copy() if kind in ("translate", "record") and self.auto.get() else None
        self.stop = stop = threading.Event()
        self.tell(desc)
        t = time.monotonic()

        def task():
            try:
                result = fn(stop, idx)
                event = ("ok", result)
            except InterruptedError:
                event = ("cancel", "취소했습니다.")
            except Exception as exc:
                msg = (
                    str(exc)
                    if isinstance(exc, ValueError) and len(str(exc)) < 100
                    else {
                        "record": "녹음 또는 인식 실패 · 마이크와 Windows 권한을 확인하세요.",
                        "play": "TTS 실패 · 출력 장치와 음성 팩, 모델 예열 상태를 확인하세요.",
                        "enroll": "녹음 실패 · 마이크와 Windows 권한을 확인하세요.",
                    }.get(kind, "무전 관리에서 구성 파일과 여유 메모리를 확인하세요.")
                )
                event = ("error", msg)
            self.post("done", (idx, kind, event, time.monotonic() - t))

        self.root.config(cursor="watch")
        threading.Thread(target=task, daemon=True).start()

    def warm(self):
        try:
            raw = self.raw()
        except ValueError as e:
            return self.tell(str(e), True)
        self.launch(
            "warm",
            lambda stop, i: self.models.warm(raw, stop),
            "모델 예열 중  ·  처음에는 1분 이상 걸릴 수 있습니다.",
        )

    def start_mic(self):
        if self.busy or self.settings:
            return
        import models

        if not self.models.full and not all(models.installed(k) for k in ("tiny", "nllb")):
            return self.tell("무전 관리에서 기본 번역 또는 무전 번역을 먼저 설치하세요.", True)
        if self.models.full:
            if not models.installed(models.TURBO):
                return self.tell("무전 관리에서 Whisper large-v3-turbo를 설치하세요.", True)
        if not self.cfg["mic"]:
            return self.tell("설정에서 사용할 마이크를 먼저 선택하세요.", True)
        self.clear()
        self.release = release = threading.Event()

        def work(stop, i):
            x = dm.capture(self.cfg["mic"], release, stop, lambda sec, v: self.post("level", (i, sec, v)))
            if stop.is_set():
                raise InterruptedError
            self.post("phase", (i, "한국어 인식 및 영어 번역 중…"))
            return self.models.translate(x)

        self.mic.configure(bg=RED)
        self.launch("record", work, "듣는 중  ·  버튼을 놓으면 번역합니다.")

    def end_mic(self):
        if self.busy == "record":
            self.release.set()

    def translate(self):
        if self.busy or self.settings:
            return "break"
        s = value(self.left)
        if not s:
            self.tell("한국어로 입력하거나 마이크 버튼을 누른 채 말하세요.")
            return "break"
        fill(self.right, "")
        self.launch("translate", lambda stop, i: self.models.translate(s), "영어로 번역 중…")
        return "break"

    def say(self):
        if self.busy or self.settings:
            return
        text = value(self.right)
        try:
            ve.sentence(text)
            device = dm.reference(self.cfg["output"])
            raw = self.raw()
        except Exception as e:
            return self.tell(str(e) if isinstance(e, ValueError) else "출력 장치를 확인하세요.", True)
        self.launch(
            "play",
            lambda stop, i: self.models.speak(
                text, raw, self.cfg["speed"], device, stop, lambda: self.post("playing", (i, text))
            ),
            "음성 준비 중  ·  첫 실행은 예열이 필요합니다.",
        )

    def cancel(self):
        if self.busy:
            self.stop.set()
            self.release.set()
            if self.busy in ("play", "warm"):
                self.models.stop_sound()
            self.tell("취소 중  ·  처리 결과를 폐기합니다.")
        self.hide()

    def hide(self):
        if self.overlay_timeout:
            self.root.after_cancel(self.overlay_timeout)
            self.overlay_timeout = None
        if self.overlay:
            self.overlay.destroy()
            self.overlay = None

    def show(self, text, ms):
        self.hide()
        if not self.cfg["overlay"] or self.qa:
            return
        win = self.overlay = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        label(win, text, 14, "white", True, bg=NAVY, wraplength=self.px(680), padx=21, pady=10).pack()
        win.update_idletasks()
        win.geometry(
            f"+{max(0, (self.root.winfo_screenwidth() - win.winfo_reqwidth()) // 2)}+{int(self.root.winfo_screenheight() * 0.14)}"
        )
        user = ct.windll.user32
        hwnd = user.GetParent(win.winfo_id())
        user.SetWindowLongW(hwnd, -20, user.GetWindowLongW(hwnd, -20) | 0x080800A0)
        win.deiconify()
        user.ShowWindow(hwnd, 4)
        self.overlay_timeout = self.root.after(ms, self.hide)

    def handle(self):
        try:
            for _ in range(60):
                if self.events.empty():
                    break
                topic, data = self.events.get()
                if topic == "shutdown":
                    self.close()
                    return
                if topic == "abort":
                    self.cancel()
                    continue
                if topic == "keys":
                    self.bind_warning = ", ".join(data)
                    if data:
                        self.tell(
                            "다른 앱에서 사용 중인 키입니다. 설정에서 변경하세요. " + self.bind_warning, True
                        )
                elif topic == "key":
                    if self.settings:
                        continue
                    {1: self.start_mic, 2: self.say, 3: self.cancel}[data]()
                elif topic == "release":
                    self.end_mic()
                elif topic == "done":
                    self.done(*data)
                elif data[0] == self.job and not self.stop.is_set():
                    if topic == "level":
                        self.level(data[2])
                        self.tell(f"녹음 중   {data[1]:.1f}초")
                        if self.busy == "enroll" and self.settings:
                            self.settings.hint.configure(text=f"녹음 중   {data[1]:.1f}초")
                    if topic == "phase":
                        self.level(0)
                        self.tell(data[1])
                    if topic == "playing":
                        self.tell("TTS 재생 중  ·  " + self.cfg["output"])
                        self.show("(TTS 송출)  " + data[1], 40000)
        finally:
            if not getattr(self, "closed", False):
                self.root.after(24, self.handle)

    def done(self, idx, kind, event, elapsed):
        if idx != self.job:
            return
        self.sync()
        self.busy = ""
        self.root.config(cursor="")
        self.level(0)
        self.mic.configure(bg=NAVY)
        state, result = event
        if self.stop.is_set():
            state, result = "cancel", "취소했습니다."
        if kind == "enroll" and self.settings:
            self.settings.recorded(state, result)
            return
        if state != "ok":
            self.hide()
            self.tell(result, True)
            return
        suffix = f"  ·  {elapsed:.2f}초"
        if kind == "warm":
            self.tell(self.models.fallback or "예열 완료" + suffix)
            self.sync()
        elif kind == "play":
            self.tell("TTS 끝" + suffix)
            self.show("(TTS 끝)", 1300)
        elif kind in ("record", "translate"):
            a, b, notes = result
            fill(self.left, a)
            fill(self.right, b)
            self.history.insert(0, (time.strftime("%H:%M"), a, b))
            self.history = self.history[:15]
            self.recent.delete(0, "end")
            for stamp, _, text in self.history:
                self.recent.insert("end", stamp + "    " + text.replace("\n", " "))
            self.show(("검토 필요   " if notes else "") + b, 9000)
            self.tell(("자동 재생 보류  ·  " + str(notes[0])) if notes else "번역 완료" + suffix, bool(notes))
            if not notes and self.auto.get() and self.pending_auto == self.cfg and not self.settings:
                self.say()

    def configure(self, voice=False):
        if self.busy:
            self.cancel()
            return self.tell("작업을 취소합니다. 취소 후 설정을 다시 열어 주세요.")
        if self.settings:
            return self.settings.win.lift()
        from .preferences import Preferences

        self.settings = Preferences(self, voice)

    def close(self):
        self.closed = True
        if self.keys:
            self.keys.updates.put(None)
            self.keys.join(timeout=0.5)
        self.cancel()
        self.models.close()
        self.root.destroy()
