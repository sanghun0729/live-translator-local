"""Selective installs and reproducible per-PC model comparisons for the selected device."""
import json
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from benchmark import recommend
from models import (COHERE, CATALOG, ROOT, RADEON_EN, TINYASR, available_models, install,
                    installed, needed, requirements, tinyasr_native)


def volume(n):
    if 0 < n < 100_000:
        return f"{max(1, (n+999)//1000)} KB"
    return f"{n / 1e6:,.1f} MB"


def approval_text(plan):
    lines = [f"{key}    {volume(sum(files.values()))}" for key, files in plan.items() if files]
    total = sum(sum(files.values()) for files in plan.values())
    disk = ""
    if any(key in plan for key in TINYASR):
        lines.append("TinyASR · GPL 3.0 · 영어 입력 실험용. 게임 무전은 표현이 누락될 수 있습니다.")
    if plan.get("nllb"):
        lines.append("NLLB · CC BY-NC 4.0 비상업용 모델입니다.")
    if plan.get("bergamot-node"):
        executable = CATALOG["bergamot-node"]["executable"]["bytes"]
        disk = f"\n실행 파일 압축 해제 포함 필요 공간  {volume(total + executable)}"
    from cohere_asr import cache_dir
    unpack = sum(CATALOG[k]["unpacked"] for k in plan if CATALOG.get(k, {}).get("unpacked")
                 and not (cache_dir(k) / ".ready").is_file())
    if unpack:
        disk += f"\nCohere 실행 캐시 최대 {volume(unpack)} 추가 (Windows 사용자 폴더)"
    return "\n".join(lines) + f"\n\n예상 다운로드 합계  {volume(total)}{disk}\n다운로드를 진행할까요?"


def test_one(size, device, threads, cancel, profile="general", game_args=(), translator="nllb"):
    cmd = [sys.executable, "-u", "worker.py", "--gui-session", "--benchmark", "--model", size,
           "--device", device, "--threads", str(threads), "--profile", profile, "--translator", translator, *game_args]
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
    with subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=flags) as proc:
        deadline = time.monotonic() + 300
        try:
            while proc.poll() is None:
                if cancel.wait(.12):
                    raise InterruptedError("테스트를 취소했습니다.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("테스트 시간 제한(5분)을 넘었습니다.")
            output = proc.stdout.read()
            if not output:
                raise RuntimeError(f"테스트 작업 종료 (코드 {proc.returncode}). 드라이버와 메모리를 확인하세요.")
            event = json.loads(output)
            if proc.returncode or event.get("kind") != "benchmark":
                raise RuntimeError(event.get("message", "측정 결과가 없습니다."))
            return event
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()


class TestDialog:
    """Shared approval, cancellation and sequential worker lifecycle for both comparisons."""

    def format_score(self, result):
        score = f"{result['seconds']:.2f}초 · 영어 오류 {result['errors']}/{result['words']}단어"
        if result.get("model") in TINYASR:
            score += " · " + ("WASM" if "WASM" in result["device"] else "네이티브")
        return score

    def destroyed(self, event):
        if event.widget is self.win:
            self.cancel.set()
            self.win.after_cancel(self.timer)

    def controls(self, busy):
        self.busy = busy
        for widget in self.inputs:
            widget.configure(state="disabled" if busy else "normal")
        self.stop.configure(state="normal" if busy else "disabled")
        self.use.configure(state="normal" if not busy and self.choice else "disabled")

    def close(self):
        self.cancel.set()
        if self.busy:
            self.message.set("진행 중인 작업을 취소하는 중…")
            self.close_pending = True
        else:
            self.win.destroy()

    def use_choice(self):
        if self.choice:
            self.apply(self.choice)
            self.win.destroy()

    def background(self, fn):
        def run():
            try:
                fn()
            except Exception as exc:
                self.events.put(("done", str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def clear_scores(self):
        for score in self.scores.values():
            score.set("—")

    def prepare(self, mode):
        sizes = [s for s in self.sizes if self.checked[s].get()]
        if not sizes:
            self.message.set("비교하거나 설치할 항목을 한 개 이상 선택하세요.")
            return
        self.cancel.clear()
        self.choice = None
        self.results = {}
        self.clear_scores()
        self.controls(True)
        self.message.set("설치된 파일을 검증하고 필요한 다운로드 용량을 계산하는 중…")

        def plan():
            files = {}
            for key in self.dependencies(sizes):
                if self.cancel.is_set():
                    raise InterruptedError("취소했습니다.")
                files[key] = needed(key, verify=True)
            self.events.put(("plan", (mode, sizes, files)))
        self.background(plan)

    def execute(self, mode, sizes, plan):
        def status(message):
            self.events.put(("status", message))

        def run():
            for key, files in plan.items():
                if files:
                    install(key, status, files=files, cancelled=self.cancel.is_set)
            if mode == "test":
                for size in sizes:
                    if self.cancel.is_set():
                        raise InterruptedError("테스트를 취소했습니다.")
                    status(f"{self.title_for(size)} 로딩 · 예열 1회, 측정 3회 진행 중…")
                    try:
                        result = self.measure(size)
                    except InterruptedError:
                        raise
                    except Exception as exc:
                        self.events.put(("failed", (size, str(exc))))
                    else:
                        self.events.put(("score", (size, result)))
                self.events.put(("recommend", None))
            else:
                self.events.put(("done", "선택한 모델과 공통 파일이 설치되었습니다."))
        self.background(run)

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "plan":
                mode, sizes, plan = value
                if self.cancel.is_set() or (any(plan.values()) and not messagebox.askyesno(
                        "다운로드 확인", approval_text(plan), parent=self.win, default="no")):
                    self.events.put(("done", "취소했습니다."))
                else:
                    self.execute(mode, sizes, plan)
            elif kind == "status":
                self.message.set(value)
            elif kind == "failed":
                size, reason = value
                self.scores[size].set(f"실패 · {reason}")
            elif kind == "score":
                size, result = value
                self.results[size] = result
                self.scores[size].set(self.format_score(result))
            elif kind == "recommend":
                self.events.put(("done", self.recommendation()))
            elif kind == "done":
                self.message.set(value)
                self.refresh()
                self.controls(False)
                if self.close_pending:
                    self.win.destroy()
                    return
        self.timer = self.win.after(80, self.poll)


class ModelManager(TestDialog):
    def __init__(self, parent, device, device_label, threads, selected, apply, connect=None, profile="general",
                 game_args=(), source="en", translator="nllb"):
        self.sizes = available_models(device, source)
        self.translator = translator
        self.game_args = game_args
        self.profile = profile
        self.win = win = tk.Toplevel(parent)
        win.title("모델 관리 및 PC 테스트")
        win.transient(parent)
        win.grab_set()
        self.device, self.threads, self.apply = device, threads, apply
        self.events = queue.SimpleQueue()
        self.cancel = threading.Event()
        self.busy = False
        self.close_pending = False
        self.choice = None
        self.checked, self.states, self.scores, self.inputs = {}, {}, {}, []
        frame = ttk.Frame(win, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"{device_label}  ·  CPU {threads}스레드", font=("Malgun Gothic", 14, "bold")).grid(
            row=0, column=0, columnspan=5, sticky="w", pady=(0, 10))
        for col, title in enumerate(("사용할 모델", "형식", "전체 크기", "설치 상태 / 필요 용량", "테스트 결과")):
            ttk.Label(frame, text=title).grid(row=1, column=col, sticky="w", padx=6)
        keys = requirements(device, self.sizes, self.translator)
        for row, key in enumerate(keys, start=2):
            col = 0
            if row < 2 + len(self.sizes):
                size = self.sizes[row-2]
                auto_check = selected not in TINYASR and size not in COHERE + TINYASR
                value = tk.BooleanVar(value=size == selected or (auto_check and installed(key)))
                self.checked[size] = value
                title = f"{size} (영어 전용)" if size == RADEON_EN or size in TINYASR else size
                box = ttk.Checkbutton(frame, text=title, variable=value)
                self.inputs.append(box)
                box.grid(row=row, column=col, sticky="w")
                fmt = "Cohere 2.0" if size in COHERE else "GGML" if device == "vulkan" else "CTranslate2"
                if size in TINYASR:
                    fmt = "INT4 · 네이티브" if tinyasr_native() else "INT4 · WASM"
                label = self.scores[size] = tk.StringVar(value="—")
                ttk.Label(frame, textvariable=label, wraplength=240).grid(row=row, column=4, sticky="w", padx=6)
            else:
                fmt = "Cohere 전용" if key.startswith("cohere-") else "공통 필수"
                if key.startswith("tinyasr-") or (key == "bergamot-node" and translator != "bergamot"):
                    fmt = "TinyASR 전용"
                label = CATALOG[key].get("label") or ("NLLB 번역" if key == "nllb" else "Vulkan 런타임")
                ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w")
            total = sum(f["bytes"] for f in CATALOG[key]["files"].values())
            self.states[key] = tk.StringVar()
            for idx, widget in enumerate((ttk.Label(frame, text=fmt), ttk.Label(frame, text=volume(total)),
                                          ttk.Label(frame, textvariable=self.states[key])), start=1):
                widget.grid(row=row, column=idx, sticky="w", padx=6, pady=2 if len(keys) > 10 else 4)
        actions = ttk.Frame(frame)
        action_row = len(keys) + 2
        actions.grid(row=action_row, column=0, columnspan=5, sticky="w", pady=(14, 7))
        for label, mode in (("선택 다운로드", "install"), ("선택 모델 테스트", "test")):
            b = ttk.Button(actions, text=label, command=lambda m=mode: self.prepare(m))
            b.pack(side="left", padx=(0, 6))
            self.inputs.append(b)
        self.use = ttk.Button(actions, text="추천 모델 적용", command=self.use_choice)
        self.use.pack(side="left", padx=4)
        self.stop = ttk.Button(actions, text="취소", command=self.cancel.set)
        self.stop.pack(side="left", padx=4)
        self.message = tk.StringVar(value="4.1초 영어 음성의 전사 오류와 한국어 자막 처리 시간을 비교합니다.")
        ttk.Label(frame, textvariable=self.message, wraplength=620, justify="left").grid(
            row=action_row+1, column=0, columnspan=5, sticky="w")
        if any(m in self.sizes for m in TINYASR):
            self.message.set("TinyASR은 영어 CPU 실험용입니다. 4.1초 예제의 오류 수는 게임 무전 정확도와 다릅니다.")
        self.results = {}
        if connect:
            def choose_folder():
                connect(win)
                if keys != self.dependencies(self.sizes):
                    # The new folder may supply a verified native TinyASR runtime.
                    win.destroy()
                    ModelManager(parent, device, device_label, threads, selected, apply, connect,
                                 profile, game_args, source, translator)
                    return
                self.choice = None
                self.results.clear()
                for score in self.scores.values():
                    score.set("—")
                self.refresh()
                self.controls(False)
            button = ttk.Button(frame, text="기존 모델 폴더 연결", command=choose_folder)
            button.grid(row=action_row+2, column=0, columnspan=5, sticky="w", pady=(12, 0))
            self.inputs.append(button)
        self.refresh()
        self.controls(False)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.timer = win.after(80, self.poll)
        win.bind("<Destroy>", self.destroyed)

    def refresh(self):
        for key, status in self.states.items():
            missing = needed(key)
            if not missing:
                status.set("설치됨")
            else:
                label = "일부 설치" if len(missing) < len(CATALOG[key]["files"]) else "미설치"
                status.set(f"{label} · {volume(sum(missing.values()))} 필요")

    def dependencies(self, sizes):
        return requirements(self.device, sizes, self.translator)

    def title_for(self, size):
        return size

    def measure(self, size):
        return test_one(size, self.device, self.threads, self.cancel, self.profile, self.game_args, self.translator)

    def recommendation(self):
        self.choice, reason = recommend(self.results)
        if self.choice in TINYASR:
            reason = "영어 예제 기준 · 게임 무전의 숫자와 용어는 확인 필요"
        label = f"추천 모델 {self.choice} · " if self.choice else ""
        device = self.results.get(self.choice, {}).get("device")
        return label + reason + (f" · {device}" if device else "")
