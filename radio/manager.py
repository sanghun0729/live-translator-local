"""On-demand installer and lifecycle for the optional radio tool. Stdlib only."""

from pathlib import Path
import os
import queue
import subprocess
import sys
import threading
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from appearance import FONT, MUTED
import models
from . import components as c, downloads


def mb(size):
    return f"{size / 1e6:,.1f} MB"


def need(keys):
    return sum(sum(models.needed(k).values()) for k in keys)


class Manager:
    def __init__(self, app):
        self.app = app
        self.process = self.win = None
        self.watch = None
        self.working = False
        self.cancel = threading.Event()
        self.events = queue.SimpleQueue()

    def running(self):
        return self.process is not None and self.process.poll() is None

    def show(self):
        if self.win:
            self.win.lift()
            return
        w = self.win = tk.Toplevel(self.app.root)
        w.title("한→영 무전 · TTS")
        w.transient(self.app.root)
        w.grab_set()
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.hide)
        pane = ttk.Frame(w, padding=18)
        pane.pack(fill="both", expand=True)
        pane.columnconfigure(0, weight=1)
        self.labels = {}
        self.buttons = []

        def action(text, fn, row, col, primary=False):
            b = ttk.Button(pane, text=text, command=fn, style="Primary.TButton" if primary else "TButton")
            b.grid(row=row, column=col, sticky="ew", padx=3, pady=4)
            self.buttons.append(b)
            return b

        title = ttk.Label(pane, text="한→영 무전 · TTS", font=(FONT, 15, "bold"))
        title.grid(row=0, column=0, sticky="w")
        self.launch = action("무전 창 열기", self.open, 0, 1, True)
        self.switch = action("", self.toggle, 0, 2)
        self.state = tk.StringVar()
        ttk.Label(pane, textvariable=self.state, foreground=MUTED).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(4, 14)
        )
        self.shared = {"basic": ("tiny", "nllb"), "turbo": (models.TURBO,)}
        for row, (key, text) in enumerate(
            (
                ("basic", "기본 번역 · tiny + NLLB"),
                ("core", "무전 번역 · Hy-MT3 1.8B Q8"),
                ("turbo", "무전 인식 · Whisper large-v3-turbo"),
                ("cuda", "Hy-MT3 번역 가속 · NVIDIA"),
                ("pocket", "내 목소리 · Pocket 18.2M"),
            ),
            2,
        ):
            box = ttk.Frame(pane)
            box.grid(row=row, column=0, sticky="ew", pady=6, padx=(0, 14))
            ttk.Label(box, text=text, font=(FONT, 10, "bold")).pack(anchor="w")
            self.labels[key] = ttk.Label(box, foreground=MUTED)
            self.labels[key].pack(anchor="w")
            if key in self.shared:
                action("설치 · 복구", lambda k=key: self.download(k), row, 1)
                ttk.Label(pane, text="공용 모델", foreground=MUTED).grid(row=row, column=2)
            else:
                if key == "pocket":
                    box = ttk.Frame(pane)
                    box.grid(row=row, column=1, sticky="ew", padx=3)
                    for title, command in (
                        ("승인 페이지 ↗", lambda: webbrowser.open(downloads.APPROVAL)),
                        ("파일 선택 · 복구", lambda: self.fetch("pocket")),
                    ):
                        button = ttk.Button(box, text=title, command=command)
                        button.pack(fill="x", pady=1)
                        self.buttons.append(button)
                else:
                    action("다운로드 · 복구", lambda k=key: self.fetch(k), row, 1)
                action("제거", lambda k=key: self.remove(k), row, 2)
        ttk.Separator(pane).grid(row=7, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Label(
            pane,
            text=(
                "직접 입력은 무전 번역만, 마이크는 무전 인식도 설치하세요. 기본 번역은 별도 대안입니다.\n"
                "NVIDIA 번역 가속은 무전 번역과 메인 창의 NVIDIA 구성이 필요합니다.\n"
                "내 목소리는 승인 페이지에서 model.safetensors와 tokenizer.model을 받은 뒤 선택하세요.\n"
                "기본 번역의 NLLB는 비상업용입니다. 실시간 자막과 동시에 쓰면 메모리 사용량이 늘어납니다."
            ),
            foreground=MUTED,
            wraplength=570,
            justify="left",
        ).grid(row=8, column=0, columnspan=3, sticky="w", pady=5)
        self.notice = tk.StringVar(value="무전 창을 열 때만 전역 단축키를 사용합니다.")
        ttk.Label(pane, textvariable=self.notice, wraplength=540).grid(
            row=9, column=0, columnspan=3, sticky="w", pady=8
        )
        action("무전 기능 제거", self.uninstall, 10, 1)
        legacy = ttk.Menubutton(pane, text="기존 폴더 가져오기 ▾")
        menu = tk.Menu(legacy, tearoff=False)
        for key, title in (
            ("core", "기존 무전 번역"),
            ("cuda", "기존 NVIDIA 가속팩"),
            ("pocket", "기존 Pocket 실행 환경"),
        ):
            menu.add_command(label=title, command=lambda k=key: self.import_group(k))
        legacy.configure(menu=menu)
        legacy.grid(row=10, column=0, sticky="w")
        self.buttons.append(legacy)
        self.done = action("닫기", self.hide, 10, 2)
        self.refresh()

    def refresh(self):
        if not self.win:
            return
        running = self.running()
        active = c.enabled()
        for key, label in self.labels.items():
            if key in self.shared:
                size = need(self.shared[key])
                hint = "설치됨 · 공유" if not size else "다운로드 " + mb(size)
            else:
                ready = c.ready(key)
                hint = "설치됨" if ready else "복구 필요" if c.directory(key).exists() else "미설치"
                if ready:
                    hint += " · 공식 배포처" if c.public(key) else " · 로컬 등록"
                else:
                    hint += " · 최대 " + mb(downloads.sizes(key)[0])
                    if key == "pocket":
                        hint += " + 승인 파일 112 MB"
            label.configure(text=hint)
        self.state.set(
            ("사용 중" if running else "사용 가능" if active else "꺼짐")
            + "   ·   Windows 영어 음성   ·   추가 다운로드 없음"
        )
        self.switch.configure(
            text="비활성화" if active else "다시 활성화" if c.configured() else "설치 · 활성화"
        )
        self.launch.configure(text="무전 창 닫기" if running else "무전 창 열기")
        for b in self.buttons:
            allowed = not self.working and (
                not running or b in (self.launch, self.switch) or b.cget("text") == "닫기"
            )
            if b is self.launch and not active:
                allowed = False
            b.configure(state="normal" if allowed else "disabled")
        if not self.working or self.cancellable:
            self.done.configure(text="설치 취소" if self.working else "닫기", state="normal")

    def hide(self):
        if self.working:
            if not self.cancellable:
                return
            self.cancel.set()
            self.notice.set("현재 작업이 끝나면 설치를 취소합니다.")
            return
        if self.win:
            self.win.grab_release()
            self.win.destroy()
            self.win = None

    def toggle(self):
        if c.enabled():
            self.stop()
            c.enable(False)
            self.notice.set("비활성화했습니다. 설치 파일과 내 목소리를 유지합니다.")
        else:
            c.enable(True)
            self.notice.set("무전 창을 열어 장치와 단축키를 선택하세요.")
        self.refresh()

    def open(self):
        if self.running():
            self.stop()
            self.refresh()
            return
        if not c.enabled() or self.working or self.app.busy:
            return
        if not self.app.base_ready:
            self.notice.set("메인 창에서 번역 엔진을 먼저 설치하세요.")
            return
        env = dict(os.environ, LIVE_TRANSLATOR_MODELS=str(models.MODELS.resolve()), PYTHONUTF8="1")
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-B", "-m", "radio"],
                cwd=models.ROOT,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS,
                env=env,
            )
        except OSError:
            self.notice.set("무전 창을 시작하지 못했습니다. 설치 폴더를 확인하세요.")
            return
        self.hide()
        self.watch = self.app.root.after(350, self.poll)

    def poll(self):
        self.watch = None
        if self.running():
            self.watch = self.app.root.after(350, self.poll)
        elif self.process:
            if self.process.returncode:
                self.app.status.set("무전 창을 열지 못했습니다. 중복 실행 또는 선택 구성 설치를 확인하세요.")
            self.process.stdin.close()
            self.process = None
            self.refresh()

    def stop(self):
        if self.watch:
            self.app.root.after_cancel(self.watch)
            self.watch = None
        if self.process:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process = None

    def shutdown(self):
        if self.working:
            self.app.status.set("무전 구성 설치가 끝난 뒤 종료하세요.")
            return False
        self.stop()
        self.hide()
        return True

    def run(self, fn, *, cancellable=False):
        if self.working or self.running() or self.app.busy:
            return
        self.cancellable = cancellable
        self.cancel.clear()
        self.working = True
        self.refresh()
        self.notice.set("구성 확인 중…")

        def task():
            try:
                with c.operation_lock():
                    fn(lambda text: self.events.put((False, text)))
                result = "완료했습니다. 사용 설정 후 무전 창을 열어 주세요."
            except InterruptedError as e:
                result = str(e)
            except (OSError, ValueError, RuntimeError) as e:
                result = "설치 상태를 확인하세요. " + str(e)[:140]
            except Exception:
                result = "구성 처리 실패 · 설치 위치와 여유 공간을 확인하세요."
            self.events.put((True, result))

        threading.Thread(target=task, daemon=True).start()
        self.win.after(100, self.progress)

    def progress(self):
        while not self.events.empty():
            done, text = self.events.get()
            self.notice.set(text)
            if done:
                self.working = False
                self.refresh()
                self.app.controls()
                return
        self.win.after(100, self.progress)

    def download(self, key):
        keys = self.shared[key]
        if messagebox.askyesno(
            "공용 모델",
            ("NLLB · CC BY-NC 4.0 비상업용입니다.\n" if key == "basic" else "")
            + f"필요한 용량은 {mb(need(keys))}입니다. 기존 파일은 검사 후 손상된 경우에만 다시 받습니다. 계속할까요?",
            parent=self.win,
            default="no",
        ):

            def install(progress):
                for k in keys:
                    models.install(k, progress, cancelled=self.cancel.is_set)

            self.run(install, cancellable=True)

    def fetch(self, key):
        if not self.app.base_ready:
            self.notice.set("메인 창에서 번역 엔진을 먼저 설치하세요.")
            return
        selected = None
        if key == "pocket":
            if (
                not c.ready("pocket")
                or not c.public("pocket")
                or not messagebox.askyesno(
                    "Pocket 복구",
                    "기존 승인 파일을 다시 사용할까요? 새 파일을 고르려면 아니요를 누르세요.",
                    parent=self.win,
                )
            ):
                selected = {}
                for name, label in (
                    ("p18.safetensors", "model.safetensors"),
                    ("p18.model", "tokenizer.model"),
                ):
                    path = filedialog.askopenfilename(
                        parent=self.win,
                        title="승인 파일 · " + label,
                        filetypes=[(label, "*" + Path(name).suffix)],
                    )
                    if not path:
                        return
                    selected[name] = path
        network, space = downloads.sizes(key)
        details = {
            "core": "Hugging Face · Tencent Hy-MT3 1.8B Q8_0 (Apache 2.0)\nGitHub · llama.cpp CPU (MIT)\n공개용 무전 용어와 숫자·부정 검사를 사용합니다.",
            "cuda": "GitHub · llama.cpp CUDA 12.4 (MIT)\n메인 창의 NVIDIA 라이브러리와 호환 드라이버가 필요합니다. NVIDIA 사용 조건이 적용됩니다.",
            "pocket": "PyPI · Pocket TTS와 종속 패키지 / PyTorch CPU\nKyutai Pocket TTS (CC BY 4.0 및 접근 조건)\n승인받은 파일로 본인 음성만 사용해 주세요.",
        }[key]
        if c.directory(key).exists():
            details += "\n기존 등록 구성이 교체됩니다. 원본 폴더는 유지됩니다."
        if messagebox.askyesno(
            "선택 구성 다운로드",
            details
            + f"\n\n최대 다운로드 {mb(network)}\n임시 공간 포함 약 {mb(space)}\n\n조건을 확인하고 설치하시겠습니까?",
            parent=self.win,
            default="no",
        ):
            self.run(
                lambda progress: downloads.install(key, progress, self.cancel.is_set, selected),
                cancellable=True,
            )

    def import_group(self, key):
        tip = {
            "core": "JustTranslator 1.0 폴더 (app, llama, models)",
            "cuda": "가속팩 폴더 (acceleration)",
            "pocket": "승인받은 Pocket 폴더 (engine, p18.model, p18.safetensors)",
        }[key]
        source = filedialog.askdirectory(parent=self.win, title=tip, mustexist=True)
        if not source:
            return
        source = Path(source)
        if (source / "build/bundle").is_dir():
            source /= "build/bundle"
        selected = None
        if key == "pocket":
            if (source / "pocket").is_dir():
                source /= "pocket"
            if not (source / "engine/Scripts/python.exe").is_file():
                self.notice.set(
                    "전용 실행 환경이 필요합니다. engine 폴더가 들어 있는 Pocket 폴더를 고르세요."
                )
                return
            if not all((source / f).is_file() for f in ("p18.model", "p18.safetensors")):
                selected = {}
                for name, label in (
                    ("p18.safetensors", "승인받은 Pocket 18.2M 가중치"),
                    ("p18.model", "영어 토크나이저"),
                ):
                    path = filedialog.askopenfilename(
                        parent=self.win, title=label, filetypes=[(label, "*" + Path(name).suffix)]
                    )
                    if not path:
                        return
                    selected[name] = path
        msg = tip + "\n" + mb(c.pins()[key]["bytes"]) + "를 이 계정에 복사합니다."
        share = key == "core" and need(self.shared["turbo"]) and (Path(source) / "models/whisper").is_dir()
        if share:
            msg += "\n공용 Whisper " + mb(need(self.shared["turbo"])) + "도 로컬에서 가져옵니다."
        if key == "pocket":
            msg += "\n접근을 승인받은 모델이며 본인의 음성에만 사용하겠습니까?"
        else:
            msg += "\n사용 권한이 있는 파일을 등록할까요?"
        if messagebox.askyesno("로컬 등록", msg, parent=self.win):

            def install(progress):
                c.install(key, source, progress, selected=selected)
                if share:
                    c.install_whisper(source, progress)

            self.run(install)

    def remove(self, key):
        if messagebox.askyesno(
            "선택 구성 제거", "이 구성만 제거할까요? 공용 모델과 내 목소리는 보존합니다.", parent=self.win
        ):
            self.run(lambda _: c.remove(key))

    def uninstall(self):
        if messagebox.askyesno(
            "무전 기능 제거",
            "무전 기능을 끄고 전용 파일을 제거할까요? 공용 모델, 원본, 설정, 내 목소리는 보존합니다.",
            parent=self.win,
        ):

            def uninstall(progress):
                c.uninstall()

            self.run(uninstall)
