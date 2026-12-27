"""Windows desktop interface for local game captions."""
import json
import os
import queue
import subprocess
import sys
import threading
import tempfile
import time
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from capture.continuous import filter_enabled, filter_key
from capture import program_input
from appearance import LINE, FIELD, BG, PAPER, INK, MUTED, SEA, MINT, NIGHT, FONT, theme
import setup_runtime
import updates
import models

from caption_overlay import CaptionOverlay
from caption_style import MAX_CAPTIONS, StyleDialog, read_style, render
from capture.continuous import saved_detection
from capture.devices import restored_input
from detection_dialog import DetectionDialog
from engine import LANGUAGES, PROFILES
from game_context import open_game_context, selected_context
from models import ROOT, installed, requirements
from model_manager import ModelManager

PREFS = Path(os.getenv("LOCALAPPDATA", Path.home())) / "LiveTranslatorLocal" / "settings.json"
WORKER_LOG = PREFS.parent / "logs" / "worker.log"


def worker_log(limit=1_000_000):
    """번역 작업의 오류 출력(stderr)을 남긴다. 1 MB를 넘으면 worker.log.1로 한 번 돌린다."""
    stream = None
    try:
        WORKER_LOG.parent.mkdir(parents=True, exist_ok=True)
        if WORKER_LOG.exists() and WORKER_LOG.stat().st_size > limit:
            os.replace(WORKER_LOG, WORKER_LOG.with_suffix(".log.1"))
        stream = WORKER_LOG.open("ab")
        stream.write(time.strftime("\n=== %Y-%m-%d %H:%M:%S ===\n").encode())
        stream.flush()
        return stream
    except OSError:
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass
        return subprocess.DEVNULL


DEVICES = models.DEVICES
LANG = {label: key for key, (label, _) in LANGUAGES.items()}


class App:
    def __init__(self, root):
        self.root = root
        root.title("Live Translator Local")
        theme(root)
        root.iconbitmap(str(ROOT / "assets/app.ico"))
        root.minsize(890, 660)
        root.geometry(f"{min(1030, root.winfo_screenwidth()-35)}x{min(720, root.winfo_screenheight()-90)}")
        self.base_ready = setup_runtime.matches(setup_runtime.BASE)
        self.repair_base = False
        self.cuda_ready = setup_runtime.matches(setup_runtime.NVIDIA)
        self.checking = False
        self.available = None
        self.update_dialog_open = False
        self.update_target = os.environ.get("LIVE_TRANSLATOR_EXE")
        self.pending_refresh = False
        self.events = queue.SimpleQueue()
        self.process = None
        self.busy = False
        self.options = {}
        self.detection = None
        self.preview = None
        self.overlay = None
        self.subtitle = tk.StringVar(value="자막을 시작해 주세요")
        self.original = tk.StringVar()
        self.status = tk.StringVar(value="입력 장치를 선택하세요.")
        self.fields = []
        try:
            prefs = json.loads(PREFS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prefs = {}
        self.prefs = prefs if isinstance(prefs, dict) else {}
        self.caption_history = deque(maxlen=MAX_CAPTIONS)
        self.caption_style = read_style(self.prefs.get("caption_style"))
        if self.prefs.get("device") == "Radeon Vulkan (번역은 CPU)":
            self.prefs["device"] = "하이브리드 · Radeon"
        saved_folder = self.prefs.get("models_folder")
        if isinstance(saved_folder, str) and Path(saved_folder).is_dir():
            models.MODELS = Path(saved_folder)
            os.environ["LIVE_TRANSLATOR_MODELS"] = saved_folder
        header = tk.Frame(root, bg=BG, padx=22, pady=14)
        header.pack(fill="x")
        mark = tk.Canvas(header, width=31, height=31, bg=BG, highlightthickness=0)
        mark.pack(side="left", padx=(0, 10))
        for x, height in enumerate((9, 18, 28, 20, 12)):
            mark.create_line(3+x*6, 16-height/2, 3+x*6, 16+height/2, fill=MINT, width=3, capstyle="round")
        tk.Label(header, text="Live Translator Local", bg=BG, fg="white",
                 font=("Segoe UI", 15, "bold")).pack(side="left")
        self.update_button = tk.Button(header, text="업데이트 확인", bg=BG,
                                      fg=MINT, activebackground=FIELD, activeforeground="white", relief="flat",
                                      command=lambda: self.check_updates(manual=True))
        tk.Label(header, text="v" + updates.VERSION, bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(side="left", padx=10)
        self.update_button.pack(side="right")
        tk.Button(header, text="라이선스", bg=BG, fg=MUTED, activebackground=FIELD,
                  activeforeground="white", relief="flat", cursor="hand2",
                  command=lambda: os.startfile(str(Path(__file__).with_name("THIRD-PARTY.txt")))).pack(side="right")
        self.radio = None
        tk.Button(header, text="한→영 무전 · TTS", command=self.open_radio, bg=FIELD,
                  fg=INK, activebackground=FIELD, activeforeground=MINT,
                  padx=12, relief="flat", cursor="hand2").pack(side="right", padx=10)

        body = tk.Frame(root, bg=BG, padx=18)
        body.pack(fill="both", expand=True, pady=(0, 18))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1, minsize=380)
        body.columnconfigure(1, weight=5)
        left = tk.Frame(body, bg=PAPER, padx=18, pady=14, highlightthickness=1, highlightbackground=LINE)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.columnconfigure(0, weight=1, uniform="settings")
        left.columnconfigure(1, weight=1, uniform="settings")
        ttk.Label(left, text="입력 및 번역", font=(FONT, 14, "bold")).grid(row=0,column=0,columnspan=2,sticky="w")
        def field(row, column, span, title, key, values, default):
            ttk.Label(left, text=title, foreground=MUTED).grid(row=row, column=column,
                columnspan=span, sticky="w", pady=(8, 2), padx=(0, 4))
            box = ttk.Combobox(left, values=list(values), state="readonly", width=12)
            saved = self.prefs.get(key)
            box.set(saved if isinstance(saved, str) and saved in values else default)
            box.grid(row=row+1, column=column, columnspan=span, sticky="ew", padx=(0, 4))
            self.fields.append(box)
            return box
        self.input = field(1, 0, 2, "음성 입력", "input", [], "")
        inputs = ttk.Frame(left)
        inputs.grid(row=3, column=0, columnspan=2, sticky="ew", padx=(0, 4), pady=(7, 2))
        self.program = ttk.Button(inputs, text="프로그램 지정", style="Source.TButton", command=lambda: program_input.choose(root, self.select_program))
        self.program.pack(side="left", fill="x", expand=True)
        self.refresh = ttk.Button(inputs, text="새로고침", command=self.refresh_devices)
        self.refresh.pack(side="left", padx=5)
        self.detect_button = ttk.Button(inputs, text="음성 감지 설정", command=self.open_detection)
        self.detect_button.pack(side="left", fill="x", expand=True)
        self.input.bind("<<ComboboxSelected>>", self.remember_input, add="+")
        self.source = field(4, 0, 1, "말하는 언어", "source", LANG, "영어")
        self.target = field(4, 1, 1, "자막 언어", "target", LANG, "한국어")
        self.device = field(6, 0, 1, "연산 장치", "device", DEVICES, "CPU")
        self.translator = field(6, 1, 1, "번역기", "translator", models.TRANSLATORS, "다국어 · NLLB")
        self.preferred_translator = self.translator.get()
        self.translator.bind("<<ComboboxSelected>>", self.select_translator)
        choices = models.available_models(DEVICES[self.device.get()], LANG[self.source.get()])
        self.model = field(8, 0, 1, "음성 인식 모델", "model", choices, "tiny")
        self.threads = field(8, 1, 1, "CPU 스레드", "threads", ["1", "2", "3", "4"], "2")
        self.profile = field(10, 0, 2, "번역 모드", "profile", PROFILES, "일반")
        self.profile.bind("<<ComboboxSelected>>", self.save_profile)
        self.game_button = ttk.Button(left, text="게임 지도 설정",
                                      command=lambda: open_game_context(root, self.prefs, self.save_prefs))
        self.game_button.grid(row=11, column=1, sticky="ew", padx=(0, 4))
        self.download = ttk.Button(left, text="모델 관리 · PC 테스트", command=self.install_models)
        self.download.grid(row=12, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        self.compare = ttk.Button(left, text="CPU · GPU · 하이브리드 비교 및 추천", command=self.compare_modes)
        self.compare.grid(row=13, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.mode_hint = ttk.Label(left, wraplength=310, foreground=MUTED, justify="left")
        self.mode_hint.grid(row=14, column=0, columnspan=2, sticky="w", pady=(10, 0))
        for box in (self.model, self.device, self.source, self.target, self.input):
            box.bind("<<ComboboxSelected>>", lambda _: self.controls(), add="+")

        right = tk.Frame(body, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)
        card = tk.Frame(right, bg=NIGHT, padx=22, pady=19, highlightthickness=1, highlightbackground=LINE)
        card.grid(row=0, column=0, sticky="nsew")
        bar = tk.Frame(card, bg=NIGHT)
        bar.pack(fill="x")
        tk.Label(bar, text="실시간 자막", bg=NIGHT, fg=INK, font=(FONT, 14, "bold")).pack(side="left")
        self.program_state = None
        self.input_state = ""
        self.badge = tk.Label(bar, text="●  대기 중", bg=FIELD, fg=MUTED, padx=10, pady=4, font=(FONT, 9, "bold"))
        self.badge.pack(side="right")
        overlay_actions = tk.Frame(card, bg=NIGHT)
        overlay_actions.pack(side="bottom", fill="x")
        self.overlay_button = ttk.Button(overlay_actions, text="오버레이 열기", command=self.toggle_overlay)
        self.overlay_button.pack(side="left", padx=(0, 6))
        self.edit_button = ttk.Button(overlay_actions, text="위치·크기 편집", command=self.edit_overlay)
        self.edit_button.pack(side="left")
        ttk.Button(overlay_actions, text="자막 스타일", command=self.open_caption_style).pack(side="left", padx=6)
        content = tk.Frame(card, bg=NIGHT)
        content.pack(fill="both", expand=True, pady=14)
        content.columnconfigure(0, weight=1)
        content.rowconfigure((0, 4), weight=1)
        self.wave = tk.Canvas(content, width=202, height=72, bg=NIGHT, highlightthickness=0)
        heights = (3,5,8,4,10,17,8,6,13,24,38,22,12,27,48,65,39,18,12,32,49,30,16,9,21,14,6,10,5,3,2)
        for i, h in enumerate(heights):
            x = 11 + i * 6
            color = ("#515482", "#767BCD", "#A9ADFF")[min(i, 30-i)//6]
            self.wave.create_line(x, 36-h/2, x, 36+h/2, fill=color, width=3, capstyle="round")
        self.wave.grid(row=1, column=0, pady=(0, 15))
        self.caption_status = tk.Label(content, textvariable=self.subtitle, bg=NIGHT, fg=INK, justify="center",
                                       font=(FONT, 18, "bold"), wraplength=350)
        self.caption_status.grid(row=2, column=0)
        content.bind("<Configure>", lambda e: self.caption_status.configure(wraplength=max(150, e.width-8)))
        self.history_view = tk.Canvas(content, bg=NIGHT, bd=0, highlightthickness=0, yscrollincrement=16)
        self.history_view.bind("<Configure>", self.draw_history)
        self.history_view.bind("<MouseWheel>", lambda e: self.history_view.yview_scroll(-int(e.delta/120), "units"))
        panel = tk.Frame(right, bg=PAPER, padx=20, pady=16, highlightthickness=1, highlightbackground=LINE)
        panel.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        self.readiness = tk.StringVar()
        ttk.Label(panel, textvariable=self.readiness, foreground=SEA, font=(FONT, 11, "bold")).pack(anchor="w")
        info = ttk.Label(panel, textvariable=self.status, foreground=MUTED, wraplength=330)
        info.pack(anchor="w", pady=(5, 14))
        self.filter_warning = ttk.Label(panel, foreground="#F5C77B", wraplength=370)
        self.activity = ttk.Progressbar(panel, mode="indeterminate")
        panel.bind("<Configure>", lambda e: info.configure(wraplength=max(170, e.width-44)))
        actions = ttk.Frame(panel)
        actions.pack(fill="x")
        ttk.Button(actions, text="모델별 사양", command=self.show_specs).pack(side="right", padx=(10, 0))
        self.go = ttk.Button(actions, text="자막 시작", style="Primary.TButton", command=self.primary_action)
        self.go.pack(side="left", fill="x", expand=True)
        self.controls()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(75, self.poll)
        if self.base_ready:
            self.refresh_devices()
        elif "--setup" in sys.argv:
            root.after(100, lambda: self.install_components(False))
        else:
            self.status.set("버튼을 눌러 이 PC에 번역 엔진을 설치하세요.")
        if self.update_target:
            root.after(500, self.check_updates)

    def controls(self):
        idle = not self.process and not self.busy
        choices = models.available_models(DEVICES[self.device.get()], LANG[self.source.get()])
        self.model.configure(values=choices)
        if self.model.get() not in choices:
            self.model.set("tiny")
            self.status.set("선택한 장치·언어에 맞춰 음성 모델을 tiny로 변경했습니다.")
        for box in self.fields:
            box.configure(state="readonly" if idle else "disabled")
        light = models.supports_bergamot(DEVICES[self.device.get()], LANG[self.source.get()], LANG[self.target.get()])
        self.translator.set(self.preferred_translator if light else "다국어 · NLLB")
        self.translator.configure(state="readonly" if light and idle else "disabled")
        if PROFILES[self.profile.get()] == "military":
            self.profile.grid_configure(columnspan=1)
            self.game_button.grid()
            self.game_button.configure(state="normal" if idle else "disabled")
        else:
            self.game_button.grid_remove()
            self.profile.grid_configure(columnspan=2)
        self.program.configure(state="normal" if idle and self.base_ready else "disabled")
        self.refresh.configure(state="normal" if idle and self.base_ready else "disabled")
        self.detect_button.configure(state="disabled" if self.busy else "normal")
        hint = models.GUIDE[DEVICES[self.device.get()]]
        if self.model.get() in models.TINYASR:
            runtime = "네이티브" if models.tinyasr_native() else "WASM 1스레드"
            hint = f"영어 CPU 실험용 · {runtime}. 게임 무전의 숫자와 차량명은 잘못 인식할 수 있습니다."
        self.mode_hint.configure(text=hint)
        self.compare.configure(state="normal" if idle and self.base_ready else "disabled")
        self.download.configure(state="normal" if idle and self.engine_ready() else "disabled")
        self.update_button.configure(state="normal" if idle and not self.checking else "disabled")
        self.go.configure(state="disabled" if self.busy else "normal")
        device = DEVICES[self.device.get()]
        if self.process:
            action, state = "자막 중지", self.input_state or "음성 입력 연결 중"
        elif not self.base_ready:
            action, state = "번역 엔진 설치", "첫 실행 준비"
        elif not self.engine_ready():
            action, state = "NVIDIA 구성 요소 설치", "GPU 라이브러리 필요"
        elif not self.models_ready():
            action, state = "모델 설치", "선택한 모델 설치 필요"
        else:
            action, state = "자막 시작", "번역 준비 완료"
        self.go.configure(text=action, style="Stop.TButton" if self.process else "Primary.TButton")
        if not self.process:
            self.filter_warning.pack_forget()
            self.badge.configure(text="●  대기 중", fg=MUTED, bg=FIELD)
            self.wave.grid()
            if self.subtitle.get() != "번역이 중단되었습니다.":
                self.subtitle.set("자막을 시작해 주세요" if action == "자막 시작" else "번역 준비를 마쳐 주세요")
        self.readiness.set(state)
        if self.busy and not self.activity.winfo_manager():
            self.activity.pack(fill="x", pady=(8, 0))
            self.activity.start(24)
        elif not self.busy and self.activity.winfo_manager():
            self.activity.stop()
            self.activity.pack_forget()

    def select_translator(self, event):
        self.preferred_translator = self.translator.get()
        self.save_prefs({"translator": self.preferred_translator})
        self.controls()

    def translation_engine(self):
        return models.TRANSLATORS[self.translator.get()]

    def models_ready(self):
        return all(installed(k) for k in requirements(DEVICES[self.device.get()], [self.model.get()],
                                                      self.translation_engine()))

    def engine_ready(self):
        return self.base_ready and (DEVICES[self.device.get()] not in models.CUDA_MODES or self.cuda_ready)

    def primary_action(self):
        if self.process:
            self.stop()
        elif not self.engine_ready():
            self.install_components(DEVICES[self.device.get()] in models.CUDA_MODES)
        elif not self.models_ready():
            self.install_models()
        else:
            self.start()

    def open_radio(self):
        if self.busy:
            self.status.set("설치 또는 업데이트가 끝난 뒤 열어 주세요.")
            return
        if self.radio is None:
            from radio.manager import Manager
            self.radio = Manager(self)
        self.radio.show()

    def install_components(self, cuda):
        if cuda and not self.cuda_ready and not messagebox.askyesno("NVIDIA 구성 요소 설치",
                "CUDA 라이브러리를 내려받습니다. 예상 다운로드 용량은 약 1.37 GB입니다. 진행할까요?",
                parent=self.root, default="no"):
            return
        self.status.set("번역 환경을 준비하는 중…")
        def install():
            setup_runtime.install_engine(cuda, lambda msg: self.events.put((None, {"kind":"status","message":msg})),
                                         repair_base=self.repair_base)
            self.events.put((None, {"kind":"installed"}))
        self.background(install)

    def check_updates(self, manual=False):
        if self.checking or self.update_dialog_open:
            return
        self.checking = True
        self.controls()
        def check():
            try:
                release = updates.latest()
                event = {"kind":"release", "release":release, "manual":manual}
            except Exception as exc:
                event = {"kind":"release", "release":None, "manual":manual, "error":str(exc)}
            self.events.put((None, event))
        threading.Thread(target=check, daemon=True).start()

    def offer_update(self):
        release, self.available = self.available, None
        self.update_dialog_open = True
        win = tk.Toplevel(self.root)
        win.title("프로그램 업데이트")
        win.transient(self.root)
        win.grab_set()
        pane = ttk.Frame(win, padding=20)
        pane.pack(fill="both", expand=True)
        ttk.Label(pane, text="새 버전 " + release["tag"], style="Heading.TLabel").pack(anchor="w")
        ttk.Label(pane, text=f"현재 v{updates.VERSION}   ·   설치 EXE {release['size']/1024:.0f} KiB",
                  foreground=MUTED).pack(anchor="w", pady=(4, 10))
        notes = tk.Text(pane, width=54, height=12, wrap="word", font=(FONT, 10), padx=10, pady=8)
        notes.insert("1.0", release["notes"])
        notes.configure(state="disabled")
        notes.pack(fill="both", expand=True)
        ttk.Label(pane, text="변경된 프로그램 파일은 기존 설치 폴더에 내려받습니다.", foreground=MUTED).pack(anchor="w", pady=5)
        buttons = ttk.Frame(pane)
        buttons.pack(fill="x", pady=(12, 0))
        def dismiss():
            self.update_dialog_open = False
            win.destroy()
        def accept():
            if self.radio and not self.radio.shutdown():
                return
            dismiss()
            def fetch():
                staged = updates.stage_launcher(release, lambda msg: self.events.put((None, {"kind":"status","message":msg})))
                self.events.put((None, {"kind":"restart", "target":str(staged)}))
            self.background(fetch)
        ttk.Button(buttons, text="나중에", command=dismiss).pack(side="left")
        ttk.Button(buttons, text="업데이트하고 다시 시작", style="Primary.TButton", command=accept).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", dismiss)

    def background(self, job):
        self.busy = True
        self.controls()

        def run():
            try:
                job()
            except Exception as error:
                self.events.put((None, {"kind": "error", "message": str(error)}))
            finally:
                self.events.put((None, {"kind": "done"}))
        threading.Thread(target=run, daemon=True).start()

    def remember_input(self, event=None):
        label = self.input.get()
        if label in self.options:
            self.save_prefs(dict(input=label, input_ref=self.options[label]))
        self.controls()

    def select_program(self, ref):
        label = program_input.label(ref)
        self.options = {k: v for k, v in self.options.items() if not program_input.selected(v)}
        self.options[label] = ref
        self.input.configure(values=list(self.options))
        self.input.set(label)
        self.status.set("선택한 프로그램과 하위 프로세스만 번역합니다. 전체 소리로 돌아가려면 음성 입력에서 스피커를 고르세요.")
        self.remember_input()

    def refresh_devices(self):
        self.status.set("오디오 장치 확인 중…")

        def refresh():
            result = subprocess.run([sys.executable, "worker.py", "--devices"], cwd=ROOT,
                                    stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
                                    timeout=30)
            if not result.stdout.strip():
                raise RuntimeError(f"오디오 장치를 확인할 수 없습니다 (종료 코드 {result.returncode}). 장치를 연결하고 다시 시도하세요.")
            event = json.loads(result.stdout)
            self.events.put((None, event))
        self.background(refresh)

    def compare_modes(self):
        from mode_comparison import ModeComparison
        ModeComparison(self.root, self.model.get(), int(self.threads.get()), LANG[self.source.get()],
                       LANG[self.target.get()], self.cuda_ready, DEVICES[self.device.get()],
                       self.translation_engine(), PROFILES[self.profile.get()], self.game_args(), self.apply_mode)

    def apply_mode(self, choice):
        device, translator = choice
        self.device.set(next(k for k, v in DEVICES.items() if v == device))
        self.preferred_translator = next(k for k, v in models.TRANSLATORS.items() if v == translator)
        self.controls()
        if self.save_prefs(dict(device=self.device.get(), translator=self.preferred_translator,
                                model=self.model.get(), source=self.source.get(), target=self.target.get())):
            self.status.set("추천 방식 적용 · " + self.device.get() + " · " + self.translator.get())

    def install_models(self):
        ModelManager(self.root, DEVICES[self.device.get()], self.device.get(), int(self.threads.get()),
                     self.model.get(), self.apply_model, self.connect_models, PROFILES[self.profile.get()],
                     self.game_args(), source=LANG[self.source.get()], translator=self.translation_engine())
        self.root.after(150, self.follow_model_window)

    def apply_model(self, model):
        self.model.set(model)
        self.controls()

    def connect_models(self, parent):
        chosen = filedialog.askdirectory(parent=parent, title="기존 모델이 담긴 models 폴더 선택",
                                         mustexist=True)
        if not chosen:
            return
        if not any((Path(chosen)/key/spec["revision"]).is_dir() for key, spec in models.CATALOG.items()):
            messagebox.showinfo("모델 폴더", "이 앱의 모델 하위 폴더(tiny, nllb 등)가 있는 폴더를 선택하세요.", parent=parent)
            return
        models.MODELS = Path(chosen)
        os.environ["LIVE_TRANSLATOR_MODELS"] = chosen
        self.prefs["models_folder"] = chosen
        self.save_prefs()

    def save_prefs(self, changes=None):
        prefs = {**self.prefs, **(changes or {})}
        temp_path = None
        try:
            PREFS.parent.mkdir(exist_ok=True, parents=True)
            with tempfile.NamedTemporaryFile(dir=PREFS.parent, delete=False, mode="w", encoding="utf-8") as out:
                temp_path = Path(out.name)
                json.dump(prefs, out, ensure_ascii=False)
            os.replace(temp_path, PREFS)
            self.prefs = prefs
            return True
        except OSError as error:
            self.status.set(f"설정 저장 실패 · {error}")
            return False
        finally:
            if temp_path:
                temp_path.unlink(missing_ok=True)

    def send_control(self, **values):
        if self.process is not None:
            try:
                self.process.stdin.write((json.dumps(values) + "\n").encode())
                self.process.stdin.flush()
            except (OSError, ValueError):
                return False
            return True
        return False

    def open_detection(self):
        if self.detection:
            self.detection.lift()
            return
        label = self.input.get()
        self.detection = DetectionDialog(self.root, saved_detection(self.prefs), label,
                                         self.apply_detection, self.close_detection,
                                         voice_filter=filter_enabled(PROFILES[self.profile.get()], self.prefs),
                                         default_filter=filter_enabled(PROFILES[self.profile.get()], {}))
        if self.process is not None:
            if self.program_state:
                self.detection.program_status(self.program_state["message"], self.program_state["connected"])
            if not self.send_control(meter=True):
                self.detection.unavailable("번역 작업이 종료되었습니다.")
        elif self.base_ready and label in self.options:
            cmd = [sys.executable, "-u", "worker.py", "--gui-session", "--meter-only",
                   "--input", json.dumps(self.options[label])]
            try:
                log = worker_log()
                try:
                    self.preview = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                    stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
                finally:
                    if log is not subprocess.DEVNULL:
                        log.close()
                self.read_worker(self.preview)
            except OSError as error:
                self.detection.unavailable(f"입력 레벨 확인 실패 · {error}")
        else:
            self.detection.unavailable("번역 엔진을 설치하고 음성 입력을 선택하면 레벨을 볼 수 있습니다.")

    def apply_detection(self, settings):
        profile = PROFILES[self.profile.get()]
        voice_filter = self.detection.voice_filter.get() if self.detection else filter_enabled(profile, self.prefs)
        if not self.save_prefs({"voice_threshold": settings.threshold, "voice_silence": settings.silence_seconds,
                                filter_key(profile): voice_filter, "early_inference": settings.early_inference,
                                "edge_recovery": settings.edge_recovery}):
            messagebox.showerror("설정 저장", self.status.get(), parent=self.detection)
            return
        self.send_control(threshold=settings.threshold, silence=settings.silence_seconds, voice_filter=voice_filter,
                          early_inference=settings.early_inference, edge_recovery=settings.edge_recovery)
        self.close_detection()
        self.status.set("음성 감지 설정을 적용했습니다.")

    def close_detection(self):
        if self.detection is None:
            return
        self.send_control(meter=False)
        if self.preview is not None:
            self.release_worker(self.preview)
            self.preview = None
        self.detection.destroy()
        self.detection = None

    def save_profile(self, event):
        self.prefs["profile"] = self.profile.get()
        self.save_prefs()
        self.controls()

    def game_args(self):
        if PROFILES[self.profile.get()] != "military":
            return ()
        name, mode = selected_context(self.prefs)
        if name is None:
            return ()
        return ("--game-map", name, "--game-mode", mode) if mode else ("--game-map", name)

    def follow_model_window(self):
        if self.root.grab_current() is not None:
            self.root.after(250, self.follow_model_window)
        else:
            self.controls()

    def open_caption_style(self):
        return StyleDialog(self.root, self.caption_style, self.apply_caption_style)

    def apply_caption_style(self, style):
        if not self.save_prefs({"caption_style": style}):
            messagebox.showerror("자막 스타일", self.status.get(), parent=self.root.grab_current() or self.root)
            return False
        self.caption_style = style
        self.draw_history()
        if self.overlay is not None:
            self.overlay.style = style
            self.overlay.draw()
        return True

    def clear_history(self):
        self.caption_history.clear()
        self.history_view.delete("all")
        self.history_view.place_forget()
        self.caption_status.grid()

    def draw_history(self, event=None):
        if not self.caption_history:
            return
        c = self.history_view
        needed, _ = render(c, self.caption_history, self.caption_style)
        height = c.winfo_height()
        if height > needed:
            c.move("caption", 0, (height-needed)//2)
        c.configure(scrollregion=(0, 0, c.winfo_width(), max(height, needed)))
        c.yview_moveto(0 if self.caption_style["newest_first"] else 1)

    def display_caption(self, original, translated):
        self.caption_status.grid_remove()
        self.caption_history.append((original, translated))
        self.original.set(original)
        self.subtitle.set(translated)
        self.history_view.place(x=0, y=0, relwidth=1, relheight=1)
        self.draw_history()

    def show_overlay(self):
        if self.overlay is None:
            self.overlay = CaptionOverlay(self.root, self.subtitle, self.prefs.get("overlay_rect"),
                                          self.save_overlay_rect, self.caption_history, self.caption_style)
            self.overlay_button.configure(text="오버레이 닫기")

    def save_overlay_rect(self, rect):
        self.prefs["overlay_rect"] = rect
        self.save_prefs()

    def hide_overlay(self):
        if self.overlay is not None:
            self.overlay.destroy()
            self.overlay = None
        self.overlay_button.configure(text="오버레이 열기")
        self.edit_button.configure(text="위치·크기 편집")

    def toggle_overlay(self):
        if self.overlay is None:
            self.show_overlay()
        else:
            self.hide_overlay()

    def edit_overlay(self):
        self.show_overlay()
        self.overlay.set_locked(not self.overlay.locked)
        self.edit_button.configure(text="위치·크기 편집" if self.overlay.locked else "오버레이 잠금")

    def show_specs(self):
        win = tk.Toplevel(self.root)
        win.title("모델별 사양")
        frame = ttk.Frame(win, padding=16)
        frame.pack()
        rows = [
            ("구성", "다운로드", "CPU 모드 RAM", "NVIDIA VRAM¹"),
            ("tiny + Bergamot · CPU 영→한", "157.6 MB³", "645 MiB³", "—"),
            ("TinyASR-R / E · 영어 CPU", "33.4 / 32.2 MB⁵", "여유 2 GiB 권장", "—"),
            ("tiny", "708 MB", "939 MiB", "858 MiB"),
            ("base", "778 MB", "1,015 MiB", "986 MiB"),
            ("small", "1,116 MB", "1,262 MiB", "1,210 MiB"),
            ("large-v3-turbo · NVIDIA", "2,252 MB", "—", "1,976 MiB²"),
            ("Cohere-Nano", "1,544 MB⁴", "2.84 GiB", "여유 3 GiB 권장"),
            ("Cohere-2B", "4,927 MB⁴", "8.73 GiB", "여유 6 GiB 이상"),
            ("base.en-q5_1 · Radeon 영어", "690 MB", "—", "—"),
        ]
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                ttk.Label(frame, text=value).grid(row=i, column=j, sticky="w", padx=6, pady=4)
        ttk.Label(frame, text="Ryzen 7 5800H · RTX 3070 Laptop 8 GiB · 4.1초 합성 음성 기준\n"
                  "⁵ 영어 팩 단독 용량입니다. 감지·실행 환경과 번역기는 별도로 계산됩니다.\n"
                  "⁴ Cohere는 NLLB 포함입니다. 실행 파일은 CPU 151 MB 또는 NVIDIA 2.79 GB 별도입니다.\n"
                  "Cohere RAM은 자식 프로세스 포함 관측값이며 VRAM은 시험 시작 시 권장 여유량입니다.\n"
                  "³ 경량 구성은 실행 환경 포함 다운로드, 게임·면접 등에서 관측한 프로세스 메모리 합계입니다.\n"
                  "² Turbo는 게임 음성 19초, Radeon 용량은 공통 런타임 36.9 MB 별도입니다.\n"
                  "RAM은 추론 프로세스 최대 작업 집합입니다.\n"
                  "¹ GPU 전체 메모리의 실행 전 대비 최대 증가량입니다.\n"
                  "게임을 실행한 상태에서 CPU 모드는 여유 RAM 2–3 GiB,\n"
                  "NVIDIA tiny·base·small은 추가 여유 VRAM 1.5–2 GiB부터 시험하세요.\n"
                  "Radeon Q5 프로세스 RAM은 977 MiB였고, 내장 GPU는 시스템 메모리를 공유합니다.\n"
                  "Radeon의 모델별 다운로드와 처리 시간은 ‘모델 관리 · PC 테스트’에서 확인하세요.",
                  justify="left").grid(row=len(rows), column=0, columnspan=4, sticky="w", padx=6, pady=10)

    def start(self):
        source, target = self.source.get(), self.target.get()
        model, label = self.model.get(), self.input.get()
        if label not in self.options:
            self.status.set("게임 소리가 나오는 스피커, 프로그램 또는 마이크를 선택하세요.")
            return
        if source == target:
            self.status.set("서로 다른 입력 언어와 자막 언어를 선택하세요.")
            return
        if not self.models_ready():
            self.status.set("‘모델 관리 · PC 테스트’에서 필요한 모델과 런타임을 설치하세요.")
            return
        detection = saved_detection(self.prefs)
        cmd = [sys.executable, "-u", "worker.py", "--gui-session", "--model", model, "--device", DEVICES[self.device.get()],
               "--threshold", str(detection.threshold), "--silence-seconds", str(detection.silence_seconds),
               "--voice-filter", "silero" if filter_enabled(PROFILES[self.profile.get()], self.prefs) else "off",
               "--source", LANG[source], "--target", LANG[target], "--threads", self.threads.get(),
               "--input", json.dumps(self.options[label]), "--profile", PROFILES[self.profile.get()],
               "--translator", self.translation_engine(), *self.game_args()]
        if detection.early_inference:
            cmd.append("--early-inference")
        if detection.edge_recovery:
            cmd.append("--edge-recovery")
        self.prefs.update(source=source, target=target, model=model, input=label, input_ref=self.options[label],
                          device=self.device.get(), threads=self.threads.get(), profile=self.profile.get())
        if not self.save_prefs():
            return
        log = worker_log()
        try:
            proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                    creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW)
        except OSError as exc:
            self.status.set(str(exc))
            return
        finally:
            if log is not subprocess.DEVNULL:
                log.close()
        self.log_available = log != subprocess.DEVNULL
        self.process = proc
        self.input_state = ""
        self.program_state = None
        self.badge.configure(text="●  준비 중", fg=MINT)
        self.controls()
        self.clear_history()
        self.original.set("")
        self.subtitle.set("음성을 기다리는 중")
        self.status.set("로컬 모델을 불러오는 중…")

        self.read_worker(proc)

    def read_worker(self, proc):
        def read():
            try:
                with proc.stdout:
                    for line in proc.stdout:
                        try:
                            event = json.loads(line)
                        except (UnicodeDecodeError, ValueError):
                            continue
                        if isinstance(event, dict) and isinstance(event.get("kind"), str):
                            self.events.put((proc, event))
            finally:
                self.events.put((proc, {"kind": "exit", "code": proc.wait()}))
        threading.Thread(target=read, daemon=True).start()

    @staticmethod
    def release_worker(proc):
        proc.stdin.close()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait()

    def stop(self):
        if self.process:
            self.release_worker(self.process)
            self.process = None
        self.controls()
        self.hide_overlay()
        self.clear_history()
        self.original.set("")
        self.subtitle.set("자막을 시작해 주세요")
        self.status.set("중지됨 · 모델 메모리를 해제했습니다.")

    def close(self):
        if self.busy:
            self.status.set("진행 중인 작업이 끝나면 창을 닫을 수 있습니다.")
            return
        if self.radio and not self.radio.shutdown():
            return
        self.close_detection()
        self.stop()
        self.root.destroy()

    def poll(self):
        while not self.events.empty():
            owner, event = self.events.get()
            kind = event["kind"]
            if owner is not None and owner is self.preview:
                if kind == "level":
                    self.detection.show_level(event["rms"])
                elif kind == "program":
                    self.detection.program_status(event["message"], event["connected"])
                elif kind == "error":
                    self.detection.unavailable(event["message"])
                elif kind == "exit":
                    owner.stdin.close()
                    self.preview = None
                    if not event["code"] or not self.detection.preview_error:
                        self.detection.unavailable("입력 장치 연결이 종료되었습니다.")
                continue
            if owner is not None and owner is not self.process:
                continue
            if kind == "level":
                if self.detection:
                    self.detection.show_level(event["rms"])
                continue
            if kind == "release":
                self.checking = False
                self.available = event["release"]
                if event["manual"] and not self.available:
                    self.status.set("업데이트 확인 실패 · " + event["error"] if "error" in event else "현재 최신 버전입니다.")
                self.controls()
            elif kind == "restart":
                try:
                    args = ["--upgrade", self.update_target] if self.update_target else []
                    subprocess.Popen([event["target"], *args], cwd=Path(event["target"]).parent)
                except OSError as exc:
                    self.status.set(f"업데이트 실행 실패 · {exc}")
                else:
                    self.root.destroy()
                    return
            elif kind == "installed":
                self.base_ready = setup_runtime.matches(setup_runtime.BASE)
                self.repair_base = False
                self.cuda_ready = setup_runtime.matches(setup_runtime.NVIDIA)
                self.pending_refresh = True
            elif kind == "devices":
                selected = self.input.get() or self.prefs.get("input", "")
                previous = self.options.get(selected) if isinstance(selected, str) else None
                if selected == self.prefs.get("input"):
                    previous = previous or self.prefs.get("input_ref")
                self.options = event["options"]
                if program_input.selected(previous):
                    try:
                        self.options[program_input.label(previous)] = previous
                    except ValueError:
                        self.status.set("저장된 프로그램 경로를 확인하고 다시 지정하세요.")
                self.input.configure(values=list(self.options))
                self.input.set(restored_input(self.options, selected, previous))
                if not self.input.get() and not selected:
                    self.input.set(event.get("default", ""))
                self.status.set(event.get("message") or "입력 장치를 확인한 뒤 자막을 시작하세요.")
            elif kind == "program":
                self.program_state = event
                connected = event["connected"]
                self.status.set(event["message"])
                self.badge.configure(text="●  듣는 중" if connected else "●  연결 대기", fg="#86E5B5" if connected else "#F5C77B")
                self.input_state = "프로그램 연결됨" if connected else "프로그램 연결 대기"
                self.readiness.set(self.input_state)
                if self.detection:
                    self.detection.program_status(event["message"], connected)
                if not connected:
                    self.clear_history()
                    self.original.set("")
                    self.subtitle.set("프로그램 연결을 기다리는 중")
                    self.wave.grid()
                elif not self.original.get():
                    self.subtitle.set("음성을 기다리는 중")
            elif kind == "filter_warning":
                self.filter_warning.configure(text=event["message"])
                if event["message"]:
                    self.filter_warning.pack(anchor="w", pady=(6, 0))
                else:
                    self.filter_warning.pack_forget()
            elif kind == "ready":
                self.input_state = "음성 입력 연결됨"
                self.readiness.set(self.input_state)
                self.badge.configure(text="●  듣는 중", fg="#86E5B5")
                self.status.set("듣는 중 · " + event["device"])
                self.show_overlay()
            elif kind == "caption":
                self.wave.grid_remove()
                labels = []
                if event.get("partial"):
                    labels.append("일부 인식")
                warnings = event.get("warnings", ())
                if warnings:
                    labels.append("번역 확인 필요")
                self.display_caption(event["original"], " · ".join([*labels, event["translation"]]))
                status = f"듣는 중 · 발화 종료 후 {event['delay']:.2f}초 · 밀려서 건너뛴 발화 {event['dropped']}개"
                if event.get("early"):
                    status += " · 미리 인식"
                self.status.set(" / ".join(warnings) + "\n" + status if warnings else status)
            elif kind in ("status", "error"):
                self.status.set(event["message"])
                if event.get("repair_base"):
                    self.repair_base = True
                    self.base_ready = False
                    self.controls()
                if kind == "error" and owner:
                    self.clear_history()
                    self.subtitle.set("번역이 중단되었습니다.")
            elif kind == "done":
                self.busy = False
                self.controls()
                if self.pending_refresh:
                    self.pending_refresh = False
                    self.refresh_devices()
            elif kind == "exit":
                self.clear_history()
                self.original.set("")
                if self.detection:
                    self.detection.unavailable("번역 입력 연결이 종료되었습니다.")
                if self.subtitle.get() != "번역이 중단되었습니다.":
                    detail = f"오류 기록 · {WORKER_LOG}" if self.log_available else "오류 기록을 열 수 없습니다."
                    self.status.set(f"번역 작업 종료 (코드 {event['code']}). 장치와 모델 설치 상태를 확인하세요. {detail}")
                owner.stdin.close()
                self.process = None
                self.hide_overlay()
                self.controls()
        if self.available and not self.process and not self.busy and self.root.grab_current() is None:
            self.offer_update()
        self.root.after(100, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
