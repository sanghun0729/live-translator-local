"""Adjust speech segmentation while monitoring the selected input."""
import math
import tkinter as tk
from tkinter import ttk

from appearance import FONT, INK, MINT, MUTED, NIGHT
from capture.continuous import LIVE_DEFAULTS, live_settings


class DetectionDialog(tk.Toplevel):
    def __init__(self, root, settings, device_name, apply, close, voice_filter=True, default_filter=True):
        super().__init__(root)
        self.title("음성 감지 설정")
        self.transient(root)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", close)
        self.bind("<Escape>", lambda _: close())
        self.level = None
        self.waiting = False
        self.preview_error = False
        self.threshold = tk.DoubleVar(self)
        self.silence = tk.DoubleVar(self)
        self.default_filter = default_filter
        self.voice_filter = tk.BooleanVar(self, value=voice_filter)
        pane = ttk.Frame(self, padding=18)
        pane.pack(fill="both", expand=True)
        pane.columnconfigure(0, weight=1)
        meter = tk.Frame(pane, bg=NIGHT, padx=14, pady=12)
        meter.grid(row=0, column=0, sticky="ew")
        tk.Label(meter, text="현재 입력 레벨", fg=MINT, bg=NIGHT, font=(FONT, 10, "bold")).pack(anchor="w")
        tk.Label(meter, text=device_name or "음성 입력을 선택하세요.", wraplength=365, justify="left",
                 bg=NIGHT, fg="white").pack(anchor="w")
        self.bar = tk.Canvas(meter, width=365, height=20, bg=NIGHT, highlightthickness=0)
        self.bar.pack(fill="x", pady=(6, 0))
        self.bar.bind("<Configure>", lambda _: self.draw())
        self.readout = tk.StringVar(value="입력 장치 연결 중…")
        tk.Label(meter, textvariable=self.readout, bg=NIGHT, fg="white", wraplength=365,
                 justify="left").pack(anchor="w")

        self.limit_label = tk.StringVar()
        self.pause_label = tk.StringVar()
        for row, var, label, lo, hi, hint in (
                (1, self.threshold, self.limit_label, 20*math.log10(.002), 20*math.log10(.2),
                 "왼쪽은 작은 목소리까지, 오른쪽은 큰 소리부터 감지합니다."),
                (4, self.silence, self.pause_label, .3, 2.5,
                 "짧으면 자막이 빨리 뜨고, 길면 말 사이의 쉼을 기다립니다.")):
            ttk.Label(pane, textvariable=label, foreground=INK, font=(FONT, 10, "bold")).grid(
                row=row, column=0, sticky="w", pady=(16, 0))
            ttk.Scale(pane, from_=lo, to=hi, variable=var, command=self.changed).grid(
                row=row+1, column=0, sticky="ew", pady=4)
            ttk.Label(pane, text=hint, foreground=MUTED).grid(row=row+2, column=0, sticky="w")
        ttk.Checkbutton(pane, text="말소리 판별 사용 · 배경 소리 줄이기", variable=self.voice_filter).grid(
            row=7, column=0, sticky="w", pady=(16, 0))
        ttk.Label(pane, text="일반은 켜짐, 밀리터리 게임은 꺼짐이 기본입니다.\n짧은 대사가 빠지면 끄세요. 끄면 음량 기준만 사용합니다.",
                  foreground=MUTED).grid(row=8, column=0, sticky="w")
        self.early_inference = tk.BooleanVar(self)
        self.edge_recovery = tk.BooleanVar(self)
        ttk.Checkbutton(pane, text="말끝 대기 중 미리 인식", variable=self.early_inference).grid(
            row=9, column=0, sticky="w", pady=(10, 0))
        ttk.Label(pane, text="대기 시간이 0.5초 이상이면 미리 계산합니다. 말이 이어지면 다시 인식해 부하가 늘 수 있습니다.",
                  wraplength=385, foreground=MUTED).grid(row=10, column=0, sticky="w")
        ttk.Checkbutton(pane, text="짧은 영어 무전의 첫소리·끝소리 보완", variable=self.edge_recovery).grid(
            row=11, column=0, sticky="w", pady=(10, 0))
        ttk.Label(pane, text="영어 → 한국어에서 작게 이어진 소리를 최대 0.06초 더 담습니다.",
                  wraplength=385, foreground=MUTED).grid(row=12, column=0, sticky="w")
        buttons = ttk.Frame(pane)
        buttons.grid(row=13, column=0, sticky="ew", pady=(20, 0))
        ttk.Button(buttons, text="기본값으로 되돌리기", command=self.reset).pack(side="left")
        ttk.Button(buttons, text="적용", style="Primary.TButton",
                   command=lambda: apply(self.values())).pack(side="right")
        ttk.Button(buttons, text="취소", command=close).pack(side="right", padx=5)
        self.set_values(settings)
        self.grab_set()

    def set_values(self, settings):
        self.early_inference.set(settings.early_inference)
        self.edge_recovery.set(settings.edge_recovery)
        self.threshold.set(20*math.log10(settings.threshold))
        self.silence.set(settings.silence_seconds)
        self.changed()

    def reset(self):
        self.set_values(LIVE_DEFAULTS)
        self.voice_filter.set(self.default_filter)

    def values(self):
        return live_settings(round(10**(self.threshold.get()/20), 6),
                             round(self.silence.get()*20)/20, self.early_inference.get(), self.edge_recovery.get())

    def changed(self, *_):
        self.limit_label.set(f"작은 소리 무시 기준    {self.threshold.get():.1f} dBFS")
        self.pause_label.set(f"말끝 대기 시간    {self.values().silence_seconds:.2f}초")
        self.draw()

    def program_status(self, message, connected):
        self.waiting = not connected
        self.level = None
        self.readout.set(message)
        self.draw()

    def show_level(self, rms):
        if self.waiting:
            return
        self.level = 20*math.log10(rms) if rms > 0 else -math.inf
        value = f"{self.level:.1f} dBFS" if rms > 0 else "무음"
        self.readout.set(f"{value}    ·    세로선은 감지 시작 기준")
        self.draw()

    def unavailable(self, message):
        self.preview_error = True
        self.level = None
        self.readout.set(message)
        self.draw()

    def draw(self):
        bar = self.bar
        width = max(1, bar.winfo_width()-2)
        def x(db):
            return 1 + width * max(0, min(1, (db+60)/60))
        bar.delete("all")
        bar.create_rectangle(1, 6, width+1, 15, fill="#31505D", outline="")
        if self.level is not None and self.level > -60:
            bar.create_rectangle(1, 6, x(self.level), 15, fill=MINT, outline="")
        marker = x(self.threshold.get())
        bar.create_line(marker, 2, marker, 19, fill="white", width=2)
