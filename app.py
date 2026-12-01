"""Windows desktop interface for local game captions."""
import json
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from engine import LANGUAGES
from models import ROOT, installed, requirements
from model_manager import ModelManager

PREFS = Path(os.getenv("LOCALAPPDATA", Path.home())) / "LiveTranslatorLocal" / "settings.json"
DEVICES = {"CPU": "cpu", "NVIDIA GPU": "cuda", "Radeon Vulkan (번역은 CPU)": "vulkan"}
LANG = {label: key for key, (label, _) in LANGUAGES.items()}


class App:
    def __init__(self, root):
        self.root = root
        root.title("Live Translator Local")
        root.minsize(610, 420)
        self.events = queue.SimpleQueue()
        self.process = None
        self.busy = False
        self.options = {}
        self.overlay = None
        self.subtitle = tk.StringVar(value="음성을 기다리는 중")
        self.original = tk.StringVar()
        self.status = tk.StringVar(value="입력 장치를 선택하세요.")
        self.fields = []
        try:
            prefs = json.loads(PREFS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prefs = {}
        self.prefs = prefs if isinstance(prefs, dict) else {}
        pane = ttk.Frame(root, padding=18)
        pane.pack(fill="both", expand=True)
        pane.columnconfigure(1, weight=1)

        def field(row, title, key, values, default):
            ttk.Label(pane, text=title).grid(row=row, column=0, sticky="w", pady=4, padx=(0, 12))
            box = ttk.Combobox(pane, values=list(values), state="readonly")
            saved = self.prefs.get(key)
            box.set(saved if saved in values else default)
            box.grid(row=row, column=1, sticky="ew", pady=4)
            self.fields.append(box)
            return box

        self.input = field(0, "음성 입력", "input", [], "")
        self.refresh = ttk.Button(pane, text="장치 새로고침", command=self.refresh_devices)
        self.refresh.grid(row=0, column=2, padx=(8, 0))
        self.device = field(1, "연산 장치", "device", DEVICES, "CPU")
        self.model = field(2, "음성 인식 모델", "model", ["tiny", "base", "small"], "tiny")
        self.threads = field(3, "CPU 스레드", "threads", ["1", "2", "3", "4"], "2")
        self.source = field(4, "말하는 언어", "source", LANG, "영어")
        self.target = field(5, "자막 언어", "target", LANG, "한국어")
        actions = ttk.Frame(pane)
        actions.grid(row=6, column=0, columnspan=3, sticky="w", pady=10)
        self.download = ttk.Button(actions, text="모델 관리 · PC 테스트", command=self.install_models)
        self.go = ttk.Button(actions, text="자막 시작", command=self.start)
        self.stop_button = ttk.Button(actions, text="중지", command=self.stop)
        for button in (self.download, self.go, self.stop_button):
            button.pack(side="left", padx=(0, 7))
        ttk.Button(actions, text="자막 창", command=self.show_overlay).pack(side="left")
        ttk.Button(actions, text="모델별 사양", command=self.show_specs).pack(side="left", padx=7)
        ttk.Label(pane, textvariable=self.status, wraplength=560).grid(row=7, column=0, columnspan=3, sticky="w")
        ttk.Separator(pane).grid(row=8, column=0, columnspan=3, sticky="ew", pady=12)
        ttk.Label(pane, textvariable=self.original, wraplength=550).grid(row=9, column=0, columnspan=3, sticky="w")
        ttk.Label(pane, textvariable=self.subtitle, font=("Malgun Gothic", 15, "bold"), wraplength=550).grid(
            row=10, column=0, columnspan=3, sticky="w")
        self.controls()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(75, self.poll)
        self.refresh_devices()

    def controls(self):
        idle = not self.process and not self.busy
        for box in self.fields:
            box.configure(state="readonly" if idle else "disabled")
        for button in (self.refresh, self.download, self.go):
            button.configure(state="normal" if idle else "disabled")
        self.stop_button.configure(state="normal" if self.process else "disabled")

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

    def refresh_devices(self):
        self.status.set("오디오 장치 확인 중…")

        def refresh():
            result = subprocess.run([sys.executable, "worker.py", "--devices"], cwd=ROOT,
                                    stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
                                    timeout=30)
            event = json.loads(result.stdout)
            self.events.put((None, event))
        self.background(refresh)

    def install_models(self):
        ModelManager(self.root, DEVICES[self.device.get()], self.device.get(), int(self.threads.get()),
                     self.model.get(), self.model.set)

    def show_overlay(self):
        if self.overlay is not None and self.overlay.winfo_exists():
            self.overlay.lift()
            return
        self.overlay = tk.Toplevel(self.root)
        self.overlay.title("실시간 자막")
        self.overlay.attributes("-topmost", True)
        self.overlay.configure(bg="#17202b")
        label = tk.Label(self.overlay, textvariable=self.subtitle, bg="#17202b", fg="white",
                         font=("Malgun Gothic", 16, "bold"), wraplength=580, padx=14, pady=9)
        label.pack(fill="both", expand=True)
        self.overlay.geometry("620x100")
        label.bind("<Configure>", lambda event: label.configure(wraplength=max(60, event.width-30)))

    def show_specs(self):
        win = tk.Toplevel(self.root)
        win.title("모델별 사양")
        frame = ttk.Frame(win, padding=16)
        frame.pack()
        rows = [
            ("Whisper + NLLB", "모델 파일", "CPU 모드 RAM", "NVIDIA VRAM¹"),
            ("tiny", "708 MB", "939 MiB", "858 MiB"),
            ("base", "778 MB", "1,015 MiB", "986 MiB"),
            ("small", "1,116 MB", "1,262 MiB", "1,210 MiB"),
        ]
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                ttk.Label(frame, text=value).grid(row=i, column=j, sticky="w", padx=6, pady=4)
        ttk.Label(frame, text="Ryzen 7 5800H · RTX 3070 Laptop 8 GiB · 4.1초 합성 음성 기준\n"
                  "RAM은 추론 프로세스 최대 작업 집합입니다.\n"
                  "¹ GPU 전체 메모리의 실행 전 대비 최대 증가량입니다.\n"
                  "게임을 실행한 상태에서 CPU 모드는 여유 RAM 2–3 GiB,\n"
                  "NVIDIA 모드는 추가 여유 VRAM 1.5–2 GiB부터 시험하세요.\n"
                  "Radeon 내장 GPU는 시스템 메모리를 공유합니다.\n"
                  "Radeon의 모델별 다운로드와 처리 시간은 ‘모델 관리 · PC 테스트’에서 확인하세요.",
                  justify="left").grid(row=4, column=0, columnspan=4, sticky="w", padx=6, pady=10)

    def start(self):
        source, target = self.source.get(), self.target.get()
        model, label = self.model.get(), self.input.get()
        if label not in self.options:
            self.status.set("게임 소리가 나오는 스피커 또는 사용할 마이크를 선택하세요.")
            return
        if source == target:
            self.status.set("서로 다른 입력 언어와 자막 언어를 선택하세요.")
            return
        if not all(installed(key) for key in requirements(DEVICES[self.device.get()], [model])):
            self.status.set("‘모델 관리 · PC 테스트’에서 필요한 모델과 런타임을 설치하세요.")
            return
        cmd = [sys.executable, "-u", "worker.py", "--gui-session", "--model", model, "--device", DEVICES[self.device.get()],
               "--source", LANG[source], "--target", LANG[target], "--threads", self.threads.get(),
               "--input", json.dumps(self.options[label])]
        self.prefs = dict(source=source, target=target, model=model, input=label,
                          device=self.device.get(), threads=self.threads.get())
        try:
            PREFS.parent.mkdir(exist_ok=True, parents=True)
            PREFS.write_text(json.dumps(self.prefs, ensure_ascii=False), encoding="utf-8")
            proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW)
        except OSError as exc:
            self.status.set(str(exc))
            return
        self.process = proc
        self.controls()
        self.original.set("")
        self.subtitle.set("음성을 기다리는 중")
        self.status.set("로컬 모델을 불러오는 중…")

        def read():
            try:
                for line in proc.stdout:
                    self.events.put((proc, json.loads(line)))
            finally:
                self.events.put((proc, {"kind": "exit", "code": proc.wait()}))
        threading.Thread(target=read, daemon=True).start()

    def stop(self):
        proc = self.process
        if proc:
            proc.stdin.close()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait()
            self.process = None
        self.controls()
        if self.overlay is not None and self.overlay.winfo_exists():
            self.overlay.destroy()
        self.status.set("중지됨 · 모델 메모리를 해제했습니다.")

    def close(self):
        self.stop()
        self.root.destroy()

    def poll(self):
        while not self.events.empty():
            owner, event = self.events.get()
            if owner is not None and owner is not self.process:
                continue
            kind = event["kind"]
            if kind == "devices":
                self.options = event["options"]
                selected = self.input.get() or self.prefs.get("input", "")
                self.input.configure(values=list(self.options))
                self.input.set(selected if selected in self.options else "")
                self.status.set("입력 장치를 확인한 뒤 자막을 시작하세요.")
            elif kind == "ready":
                self.status.set("듣는 중 · " + event["device"])
                self.show_overlay()
            elif kind == "caption":
                self.original.set(event["original"])
                self.subtitle.set(event["translation"])
                self.status.set(f"듣는 중 · 발화 종료 후 {event['delay']:.2f}초 · 밀려서 건너뛴 발화 {event['dropped']}개")
            elif kind in ("status", "error"):
                self.status.set(event["message"])
                if kind == "error" and owner:
                    self.subtitle.set("번역이 중단되었습니다.")
            elif kind == "done":
                self.busy = False
                self.controls()
            elif kind == "exit":
                if self.subtitle.get() != "번역이 중단되었습니다.":
                    self.status.set(f"번역 작업 종료 (코드 {event['code']}). 장치와 모델 설치 상태를 확인하세요.")
                owner.stdin.close()
                self.process = None
                self.controls()
        self.root.after(100, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
