"""Compare device placement with a fixed speech model and explicit download consent."""
from contextlib import contextmanager
import queue
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import ttk

from benchmark import GAME_BUDGET
from model_manager import TestDialog, test_one, volume
from models import CUDA_MODES, DEVICES, GUIDE, available_models, needed, requirements, supports_bergamot

PRIORITIES = ("게임 GPU 여유", "자막 속도", "CPU 여유", "부하 분산")
LABELS = {v: k for k, v in DEVICES.items()}


def routes(model, source, target):
    for device in LABELS:
        if model in available_models(device, source):
            yield device, "nllb"
            if supports_bergamot(device, source, target):
                yield device, "bergamot"


def title(route):
    device, backend = route
    return LABELS[device] + " · " + ("Bergamot" if backend == "bergamot" else "NLLB")


def choose(results, priority):
    eligible = [k for k, r in results.items() if r["ratio"] <= GAME_BUDGET]
    if not eligible:
        live = [k for k, r in results.items() if r["ratio"] < 1]
        if live:
            return min(live, key=lambda k: (results[k]["ratio"], results[k]["seconds"])), "절반 시간 목표를 넘겨 실시간 가능한 최단 시간을 선택했습니다."
        return None, "음성 길이보다 빠르게 처리한 방식이 없습니다. 더 작은 모델을 시험하세요."
    best = min(results[k]["errors"] for k in eligible)
    candidates = [k for k in eligible if results[k]["errors"] == best]

    def rank(k):
        device = k[0]
        if priority == PRIORITIES[0]:
            return {"cpu": 0, "hybrid": 1, "vulkan": 1, "cuda": 2}[device]
        if priority == PRIORITIES[2]:
            return {"cuda": 0, "hybrid": 1, "vulkan": 1, "cpu": 2}[device]
        if priority == PRIORITIES[3]:
            return int(device not in ("hybrid", "vulkan"))
        return 0

    winner = min(candidates, key=lambda k: (rank(k), results[k]["seconds"]))
    reason = ("음성 길이 절반 이내 · 영어 오류 최소 · " + priority +
              (" 우선(연산 배치 기준), 동률이면 빠른 방식" if priority != PRIORITIES[1] else " 우선"))
    return winner, reason


@contextmanager
def gpu_memory(device):
    """Optional device-wide sampling. Missing counters must never fail a translation test."""
    values = []
    exe = shutil.which("nvidia-smi") if device in CUDA_MODES else None
    if not exe:
        yield values
        return
    try:
        proc = subprocess.Popen([exe, "-i", "0", "--query-gpu=memory.used", "--format=csv,noheader,nounits",
                                 "--loop-ms=200"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        yield values
        return
    ready = threading.Event()

    def read():
        with proc.stdout:
            for line in proc.stdout:
                if line.strip().isdigit():
                    values.append(int(line))
                    ready.set()
        ready.set()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        if not ready.wait(2):
            values.append(None)
        yield values
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        reader.join(timeout=2)


class ModeComparison(TestDialog):
    def __init__(self, parent, model, threads, source, target, cuda_ready, current, translator,
                 profile, game_args, apply):
        self.model, self.threads, self.profile, self.game_args = model, threads, profile, game_args
        self.apply = apply
        self.events, self.cancel = queue.SimpleQueue(), threading.Event()
        self.busy = self.close_pending = False
        self.choice = None
        self.completed = False
        self.unavailable = set()
        self.results, self.checked, self.scores, self.inputs = {}, {}, {}, []
        self.win = win = tk.Toplevel(parent)
        win.title("연산 방식 비교 및 추천")
        win.transient(parent)
        win.grab_set()
        frame = ttk.Frame(win, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"{model}   ·   CPU {threads}스레드   ·   현재 {title((current, translator))}", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w")
        for i, device in enumerate(LABELS, 1):
            ttk.Label(frame, text=LABELS[device]).grid(row=i, column=0, sticky="w", pady=2)
            ttk.Label(frame, text=GUIDE[device], wraplength=475).grid(row=i, column=1, columnspan=2, sticky="w")
        for col, label in enumerate(("비교할 방식", "추가 다운로드", "처리 시간 · 영어 오류 · VRAM 증가")):
            ttk.Label(frame, text=label).grid(row=5, column=col, sticky="w", pady=(14, 5))
        self.sizes = list(routes(model, source, target))
        self.costs = {}
        for row, key in enumerate(self.sizes, 6):
            device, mt = key
            enabled = cuda_ready or device not in CUDA_MODES
            selected = device == current or (device != "vulkan" and current != "vulkan")
            value = self.checked[key] = tk.BooleanVar(value=enabled and selected)
            box = ttk.Checkbutton(frame, text=title(key), variable=value, command=self.invalidate)
            box.grid(row=row, column=0, sticky="w", padx=(0, 12), pady=2)
            if enabled:
                self.inputs.append(box)
            else:
                self.unavailable.add(key)
                box.configure(state="disabled")
            cost = self.costs[key] = tk.StringVar()
            score = self.scores[key] = tk.StringVar(value="—" if enabled else "NVIDIA 구성 요소 설치 필요")
            for col, var in enumerate((cost, score), 1):
                ttk.Label(frame, textvariable=var, wraplength=330).grid(row=row, column=col, sticky="w", padx=(0, 10))
        actions = ttk.Frame(frame)
        row = 6 + len(self.sizes)
        actions.grid(row=row, column=0, columnspan=3, sticky="w", pady=(14, 6))
        ttk.Label(actions, text="추천 우선순위").pack(side="left")
        self.priority = tk.StringVar(value=PRIORITIES[0])
        picker = ttk.Combobox(actions, state="readonly", values=PRIORITIES, textvariable=self.priority, width=15)
        picker.pack(side="left", padx=6)
        picker.bind("<<ComboboxSelected>>", self.rerank)
        run = ttk.Button(actions, text="선택 방식 비교", command=lambda: self.prepare("test"))
        self.inputs.append(run)
        run.pack(side="left")
        self.use = ttk.Button(actions, text="추천 방식 적용", command=self.use_choice)
        self.use.pack(side="left", padx=5)
        self.stop = ttk.Button(actions, text="취소", command=self.cancel.set)
        self.stop.pack(side="left")
        self.message = tk.StringVar(value="비교할 방식을 고르세요. 공통 파일은 한 번만 받고 다운로드 전에 합계를 확인합니다.")
        ttk.Label(frame, textvariable=self.message, wraplength=675).grid(row=row+1, column=0, columnspan=3, sticky="w")
        note = ("현재 모델과 언어에 맞는 방식만 표시합니다. 시험은 영어 4.11초 → 한국어로 진행합니다.\n"
                "VRAM은 NVIDIA 첫 장치 전체의 관측 증가량으로 다른 앱의 영향을 받습니다. 게임 FPS와 번역 품질은 측정하지 않습니다.")
        if not cuda_ready:
            note += "\nNVIDIA 비교는 메인 화면에서 NVIDIA GPU를 고르고 구성 요소를 설치한 후 가능합니다."
        ttk.Label(frame, text=note, wraplength=680).grid(row=row+2, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.refresh()
        self.controls(False)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.timer = win.after(80, self.poll)
        win.bind("<Destroy>", self.destroyed)

    def invalidate(self):
        self.choice = None
        self.results.clear()
        self.clear_scores()
        self.message.set("선택이 바뀌었습니다. 다시 비교하세요.")
        self.controls(False)

    def clear_scores(self):
        for key, score in self.scores.items():
            score.set("NVIDIA 구성 요소 설치 필요" if key in self.unavailable else "—")

    def dependencies(self, keys):
        return list(dict.fromkeys(k for device, mt in keys for k in requirements(device, [self.model], mt)))

    def refresh(self):
        for key, var in self.costs.items():
            size = sum(sum(needed(k).values()) for k in self.dependencies([key]))
            var.set(volume(size) if size else "설치됨")

    def title_for(self, key):
        return title(key)

    def measure(self, key):
        device, mt = key
        with gpu_memory(device) as samples:
            result = test_one(self.model, device, self.threads, self.cancel, self.profile, self.game_args, mt)
        if len(samples) > 1 and None not in samples:
            result["vram"] = max(samples) - samples[0]
        return result

    def format_score(self, result):
        memory = f"+{result['vram']:,} MiB" if "vram" in result else "—"
        return f"{result['seconds']:.2f}초 · {result['errors']}/{result['words']} · {memory}"

    def recommendation(self):
        self.completed = True
        self.choice, reason = choose(self.results, self.priority.get())
        winners = set()
        for group in (("cpu",), ("cuda",), ("hybrid", "vulkan")):
            subset = {k: v for k, v in self.results.items() if k[0] in group}
            winner, _ = choose(subset, self.priority.get())
            if winner:
                winners.add(winner)
        for key, result in self.results.items():
            marker = "전체 추천 · " if key == self.choice else ("방식별 추천 · " if key in winners else "")
            self.scores[key].set(marker + self.format_score(result))
        if self.choice:
            return f"추천   {title(self.choice)}\n{reason}"
        return reason

    def prepare(self, mode):
        self.completed = False
        super().prepare(mode)

    def rerank(self, event):
        if not self.busy and self.results and self.completed:
            self.message.set(self.recommendation())
            self.controls(False)
