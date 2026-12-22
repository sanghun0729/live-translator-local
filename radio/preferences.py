import os, threading
from . import components as parts
import setup_runtime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from .local_engine import vp, MODES, SAPI, VERSION
from . import desktop as dm
from .main import button, label, row, tick, INK, BLUE, CARD, SUB, PALE, RED, BG, NAVY


class Preferences:
    def __init__(self, app, voice):
        self.app = app
        self.win = w = tk.Toplevel(app.root)
        w.title("한→영 무전 · 설정")
        w.configure(bg=BG)
        w.transient(app.root)
        w.protocol("WM_DELETE_WINDOW", self.close)
        self.new = None
        if app.keys:
            app.keys.updates.put(["없음"] * 3)
        style = ttk.Style(w)
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(10, 7), background=PALE, foreground=SUB)
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#515BC0"), ("active", PALE)],
            foreground=[("selected", INK), ("active", INK)],
        )
        tabs = ttk.Notebook(w)
        tabs.pack(fill="both", expand=True, padx=14, pady=(14, 8))
        general = tk.Frame(tabs, bg=CARD, padx=18, pady=14)
        voices = tk.Frame(tabs, bg=CARD, padx=18, pady=14)
        tabs.add(general, text="   장치와 단축키   ")
        tabs.add(voices, text="   내 목소리   ")
        tabs.select(voices if voice else general)
        self.opts = {}
        self.choices = {}
        cfg = app.cfg

        def combo(box, title, key, items, value):
            r = row(box, pady=4)
            label(r, title, 10, INK, True, width=14).pack(side="left")
            v = self.opts[key] = tk.StringVar(value=value)
            c = self.choices[key] = ttk.Combobox(
                r, textvariable=v, values=list(items), state="readonly", font=("맑은 고딕", 10), width=39
            )
            c.pack(side="left", fill="x", expand=True)

        label(general, "오디오 장치", 12, INK, True).pack(anchor="w")
        combo(general, "마이크", "mic", [], cfg["mic"] or "")
        combo(general, "TTS 출력", "output", [], cfg["output"] or "")
        self.refresh()
        label(
            general,
            "혼자 들을 때는 헤드셋을, 가상 마이크로 보낼 때는 CABLE Input 등을 선택하세요.\n게임 입력은 짝이 되는 CABLE Output으로 설정하고 무전 키는 직접 누르세요.",
            9,
            SUB,
            justify="left",
        ).pack(anchor="w", pady=6)
        label(general, "전역 단축키", 12, INK, True).pack(anchor="w", pady=(12, 4))
        for i, title in enumerate(["누르고 말하기", "TTS 재생", "중지 및 취소"]):
            combo(general, title, i, dm.KEYS, cfg["keys"][i])
        self.overlay = tk.BooleanVar(value=cfg["overlay"])
        tick(general, "다른 창 위에 영어 자막과 TTS 상태 표시", self.overlay).pack(anchor="w", pady=7)
        label(general, "모델 실행", 12, INK, True).pack(anchor="w", pady=(9, 4))
        combo(general, "연산 방식", "mode", MODES, MODES[cfg["mode"]])
        label(
            general,
            "NVIDIA 구성 요소는 메인 화면에서 설치합니다. 연산 방식 변경은 재시작 후 적용됩니다.\n오디오 장치를 추가하거나 제거했다면 프로그램을 다시 시작하세요.",
            9,
            SUB,
            justify="left",
        ).pack(anchor="w", pady=4)
        label(voices, "음성 선택", 12, INK, True).pack(anchor="w")
        combo(voices, "사용할 음성", "voice", [SAPI, *app.lib.items], cfg["voice"] or SAPI)
        combo(voices, "말하기 속도", "speed", [f"{v}%" for v in vp.SPEEDS], str(cfg["speed"]) + "%")
        bar = row(voices, pady=7)
        button(bar, "JustTranslator 가져오기", lambda: self.import_prev(True)).pack(side="left")
        button(bar, "Squad 가져오기", lambda: self.import_prev(False)).pack(side="left", padx=4)
        button(bar, "선택한 목소리 삭제", self.delete, BG, RED).pack(side="right")
        label(voices, "새 목소리 등록  ·  Pocket 18.2M", 12, INK, True).pack(anchor="w", pady=(13, 6))
        label(
            voices,
            "본인의 목소리만 등록하세요. 마이크를 선택하고 조용한 곳에서 10~20초 읽어 주세요.\n등록 음성은 현재 Windows 계정에 암호화하여 저장합니다.",
            9,
            SUB,
            justify="left",
        ).pack(anchor="w")
        combo(voices, "참조 언어", "lang", ["영어", "한국어"], "영어")
        self.phrase = label(
            voices, "", 10, BLUE, True, justify="left", wraplength=app.px(490), bg=PALE, padx=12, pady=9
        )
        self.phrase.pack(fill="x", pady=6)
        self.opts["lang"].trace_add("write", self.script)
        self.script()
        bar = row(voices, pady=5)
        self.name = tk.StringVar(value="내 목소리")
        ttk.Entry(bar, textvariable=self.name, width=16, font=("맑은 고딕", 10)).pack(
            side="left", padx=(0, 6)
        )
        self.rec = button(bar, "● 녹음", self.record, NAVY, "white")
        self.rec.pack(side="left")
        button(bar, "WAV 열기", self.wav).pack(side="left", padx=5)
        button(bar, "등록", self.register, BLUE, "white").pack(side="right")
        self.hint = label(voices, "5~30초 길이의 16비트 PCM WAV도 사용할 수 있습니다.", 9, SUB)
        self.hint.pack(anchor="w", pady=(6, 0))
        foot = row(w, padx=15, pady=(4, 13))
        label(foot, "Live Translator Local   " + VERSION, 9, SUB).pack(side="left")
        button(foot, "저장하고 닫기", self.save, BLUE, "white").pack(side="right")
        button(foot, "닫기", self.close, CARD, INK).pack(side="right", padx=6)
        w.bind("<Escape>", lambda e: self.close())
        w.update_idletasks()
        x = max(0, app.root.winfo_rootx() + (app.root.winfo_width() - w.winfo_reqwidth()) // 2)
        y = max(0, min(app.root.winfo_rooty() + 20, w.winfo_screenheight() - w.winfo_reqheight() - 70))
        w.geometry(f"+{x}+{y}")
        w.grab_set()

    def script(self, *args):
        self.phrase.configure(
            text=(
                "Squad four, we’re moving up the west side. Can you cover the road and watch the bridge? Hold your position for a minute. I’ll let you know when we’re ready."
                if self.opts["lang"].get() == "영어"
                else "4분대, 우리는 서쪽으로 이동하고 있어. 길을 엄호하고 다리를 지켜 줄래? 잠깐만 그 자리에서 기다려 줘. 준비가 끝나면 다시 연락할게."
            )
        )

    def alert(self, s):
        messagebox.showwarning("한→영 무전", str(s), parent=self.win)

    def refresh(self):
        for key, kind in [("mic", "input"), ("output", "output")]:
            try:
                names = list(dm.endpoints(kind))
            except Exception:
                names = []
            self.choices[key]["values"] = ["", *names]
            if self.opts[key].get() not in names:
                self.opts[key].set("")

    def record(self):
        if self.app.busy == "enroll":
            self.app.release.set()
            return
        if not self.consent():
            return
        mic = self.opts["mic"].get()
        if not mic:
            return self.alert("장치와 단축키 탭에서 마이크를 선택하세요.")
        self.new = None
        self.app.release = release = threading.Event()
        self.rec.configure(text="■ 완료", bg=RED)
        self.app.launch(
            "enroll",
            lambda stop, i: dm.capture(
                mic, release, stop, lambda t, v: self.app.post("level", (i, t, v)), True
            ),
            "목소리 녹음 중",
        )

    def recorded(self, status, data):
        self.rec.configure(text="● 녹음", bg=NAVY)
        self.app.tell("녹음 종료")
        if status != "ok":
            self.alert(data)
            return
        self.check(data)

    def check(self, raw):
        self.new = None
        try:
            self.hint.configure(text=vp.quality(raw))
            self.new = raw
        except ValueError as e:
            self.alert(e)

    def wav(self):
        if self.app.busy:
            return
        if not self.consent():
            return
        name = filedialog.askopenfilename(parent=self.win, filetypes=[("PCM WAV", "*.wav")])
        if name:
            self.new = None
            try:
                self.check(vp.read_wav(name))
            except Exception:
                self.alert("5~30초의 16비트 PCM WAV를 확인하세요.")

    def consent(self):
        if not parts.ready("pocket"):
            self.alert("무전 관리에서 승인받은 Pocket 18.2M을 먼저 등록하세요.")
            return False
        return messagebox.askyesno(
            "내 목소리 확인",
            "본인의 목소리만 사용하며, 타인을 사칭하지 않겠습니다. 계속할까요?",
            parent=self.win,
        )

    def import_prev(self, source):
        if self.app.busy or not self.consent():
            return
        self.new = None
        try:
            folder = "JustTranslator/voice" if source else "SquadTranslatorMerged/my-voice"
            old = vp.Library(Path(os.environ["LOCALAPPDATA"]) / folder)
            if not old.items:
                raise ValueError
            pick = tk.Toplevel(self.win)
            pick.title("가져올 내 목소리")
            choice = ttk.Combobox(pick, values=list(old.items), state="readonly", width=38)
            choice.set(old.selected or next(iter(old.items)))
            choice.pack(padx=18, pady=12)

            def accept():
                key = choice.get()
                self.opts["lang"].set(key.split(" · ")[0])
                self.check(old.items[key])
                if self.new:
                    self.hint.configure(text="확인했습니다. 등록을 눌러 이 계정에 사본을 저장하세요.")
                close()

            def close():
                pick.destroy()
                self.win.grab_set()

            ttk.Button(pick, text="선택", command=accept).pack(pady=(0, 12))
            pick.protocol("WM_DELETE_WINDOW", close)
            pick.transient(self.win)
            pick.grab_set()
        except Exception:
            self.alert("이 계정에 저장된 음성을 읽을 수 없습니다.")

    def register(self):
        if self.app.busy:
            return
        if not self.new:
            return self.alert("녹음하거나 WAV를 먼저 선택하세요.")
        if not messagebox.askyesno(
            "본인 목소리 등록", "본인이 녹음한 목소리가 맞으며 이 PC에 등록할까요?", parent=self.win
        ):
            return
        try:
            name = self.app.lib.add(self.opts["lang"].get(), self.name.get(), self.new)
        except (OSError, ValueError) as e:
            return self.alert(e)
        self.choices["voice"]["values"] = [SAPI, *self.app.lib.items]
        self.opts["voice"].set(name)
        self.new = None
        self.hint.configure(text="등록 완료 · 저장하고 닫은 뒤 모델 예열을 눌러 주세요.")

    def delete(self):
        name = self.opts["voice"].get()
        if self.app.busy or name not in self.app.lib.items:
            return
        if messagebox.askyesno("목소리 삭제", "JustTranslator의 선택한 음성을 삭제할까요?", parent=self.win):
            self.app.models.stop_sound()
            self.app.lib.delete(name)
            self.choices["voice"]["values"] = [SAPI, *self.app.lib.items]
            self.opts["voice"].set(SAPI)
            if self.app.cfg["voice"] == name:
                self.app.cfg.update(voice="", auto=False)
                dm.save(self.app.cfg)
                self.app.sync()

    def save(self):
        if self.app.busy:
            return
        obj = self.app.cfg.copy()
        for k in ("mic", "output"):
            obj[k] = self.opts[k].get() or None
        if obj["output"] != self.app.cfg["output"] or self.opts["voice"].get() != (obj["voice"] or SAPI):
            obj.update(auto=False)
        obj.update(
            voice="" if self.opts["voice"].get() == SAPI else self.opts["voice"].get(),
            mode=MODES.index(self.opts["mode"].get()),
            speed=int(self.opts["speed"].get()[:-1]),
            overlay=self.overlay.get(),
            keys=[self.opts[i].get() for i in range(3)],
        )
        if obj["voice"] and not parts.ready("pocket"):
            return self.alert("무전 관리에서 Pocket을 등록하거나 Windows 영어를 선택하세요.")
        if obj["mode"] and not setup_runtime.matches(setup_runtime.NVIDIA):
            return self.alert("메인 화면에서 NVIDIA 구성 요소를 먼저 설치하세요.")
        if obj["mode"] == 2 and self.app.models.full and not parts.ready("cuda"):
            return self.alert("무전 관리에서 Hy-MT3 번역 가속팩을 등록하세요.")
        if obj != self.app.cfg:
            obj["auto"] = False
        try:
            dm.validate(obj)
            if obj["voice"] != self.app.cfg["voice"]:
                self.app.models.stop_sound()
            if not self.app.lib.readonly and (
                obj["voice"] != self.app.lib.selected or obj["speed"] != self.app.lib.speed
            ):
                self.app.lib.choose(obj["voice"], obj["speed"], "p18")
            dm.save(obj)
        except (ValueError, OSError) as e:
            return self.alert(e)
        self.app.cfg = obj
        self.app.sync()
        self.app.tell(
            "저장했습니다."
            + (" 연산 방식은 다시 실행하면 바뀝니다." if obj["mode"] != self.app.models.mode else "")
        )
        self.close()

    def close(self):
        if self.app.busy == "enroll":
            self.app.cancel()
        self.win.grab_release()
        self.win.destroy()
        self.app.settings = None
        self.new = None
        if self.app.keys:
            self.app.keys.updates.put(self.app.cfg["keys"])
