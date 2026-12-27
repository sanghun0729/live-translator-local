"""Live Translator Local. The UI serializes work, a single local worker owns the models."""

import base64
import os
from pathlib import Path
import socket
import subprocess
import sys

os.environ.update(
    HF_HUB_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    TRANSFORMERS_OFFLINE="1",
    TOKENIZERS_PARALLELISM="false",
    OPENBLAS_NUM_THREADS="1",
)
import numpy as np
from . import voice_engine as ve, voice_profile as vp, voice_output as vo  # noqa: F401
import models
from . import components as parts
from .components import DATA as DATA
from updates import VERSION as VERSION
from engine import gpu_libraries, configure

ROOT = Path(__file__).resolve().parent
BUNDLE = parts.directory("core")
ACCEL = parts.directory("cuda") / "acceleration"
DISCORD = "https://discord.com/channels/1115527621619503174/1584831501596495872"
SAPI = "Windows 영어"


def safe_result(source, result, voice=False):
    text = result.get("text", "").strip()
    if not text or result.get("filtered_reason"):
        raise ValueError("말소리를 확인할 수 없습니다. 마이크와 입력 음량을 확인하세요.")
    notes = list(result.get("quality_issues") or [])
    if not notes and parts.ready("core"):
        from server.translation_quality import quality_issues

        notes = list(quality_issues(source, text))
    if voice and not result.get("auto_play_allowed"):
        notes.append(result.get("auto_play_block_reason") or "인식문 확인 필요")
    try:
        ve.sentence(text)
    except ValueError:
        notes.append("영문과 길이 확인 필요")
    return source, text, list(dict.fromkeys(notes))


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


MODES = ("CPU", "NVIDIA · 음성 인식", "NVIDIA · 인식 + 번역")


class Models:
    def __init__(self, mode=0):
        self.mode = mode
        self.fallback = ""
        self._handles = []
        configure(2)
        self.full = parts.ready("core")
        self.public = self.full and parts.public("core")
        if self.full and not self.public:
            location = str(BUNDLE / "app")
            if location not in sys.path:
                sys.path.insert(0, location)
        self.basic = None
        if self.mode:
            try:
                import ctypes

                lib = ctypes.WinDLL("nvcuda.dll")
                if lib.cuInit(0) != 0:
                    raise RuntimeError
                self._handles = gpu_libraries()
                if self.mode == 2 and self.full and not parts.ready("cuda"):
                    self.mode = 1
                    self.fallback = "번역 가속팩 없음 · 인식만 NVIDIA를 사용합니다."
            except Exception:
                self.mode = 0
                self.fallback = "NVIDIA 가속을 사용할 수 없어 CPU로 전환했습니다."
        self.mt = self.asr = None
        self.voice = ve.Engine(parts.directory("pocket"))
        self.windows = WindowsSpeech()

    def title(self):
        if self.asr and self.asr.device.startswith("cpu/"):
            return "NVIDIA · 번역만" if self.mode == 2 else "CPU"
        return MODES[self.mode]

    def translation(self):
        if self.mt is None:

            def load(gpu):
                if self.public:
                    from .public_engine import Translator

                    return Translator(
                        BUNDLE / "models" / parts.GGUF,
                        (ACCEL if gpu else BUNDLE / "llama") / "llama-server.exe",
                        free_port(),
                        gpu,
                    )
                from server.hymt_translation import HyMtTextTranslator

                return HyMtTextTranslator(
                    BUNDLE / "models/Hy-MT3-1.8B-Q8_0.gguf",
                    device="CUDA" if gpu else "CPU",
                    server_exe=(ACCEL if gpu else BUNDLE / "llama") / "llama-server.exe",
                    port=free_port(),
                    log_path=Path(os.devnull),
                )

            try:
                self.mt = load(self.mode == 2)
            except Exception:
                if self.mode != 2:
                    raise
                self.mode = 1
                self.fallback = "GPU 번역을 시작할 수 없어 CPU 번역으로 전환했습니다."
                self.mt = load(False)
        return self.mt

    def recognizer(self):
        if not models.installed(models.TURBO):
            raise ValueError("무전 관리에서 공용 Whisper large-v3-turbo를 설치하세요.")
        if self.asr is None:
            mt = self.translation()

            def load(device):
                if self.public:
                    from .public_engine import Recognizer

                    return Recognizer(models.model_dir(models.TURBO), device)
                from server.faster_engine import FasterWhisperEngine
                from server.vad import SileroVAD

                return FasterWhisperEngine(
                    models.model_dir(models.TURBO),
                    device,
                    BUNDLE / "app/glossary.json",
                    text_translator=mt,
                    vad=SileroVAD(BUNDLE / "models/silero.onnx"),
                )

            try:
                self.asr = load("cuda" if self.mode else "cpu")
            except Exception:
                if not self.mode:
                    raise
                self.fallback = "GPU 인식 불가 · CPU로 전환했습니다."
                self.asr = load("cpu")
        return self.asr

    def translate(self, source):
        if isinstance(source, str):
            source = source.strip()
            if not 1 <= len(source) <= 400:
                raise ValueError("한글 문장을 1~400자로 입력하세요.")
        elif len(source) < 4800 or not np.isfinite(source).all() or np.max(np.abs(source)) < 0.004:
            raise ValueError("음성이 너무 짧거나 작습니다. 다시 녹음하세요.")
        if not self.full:
            engine = self.standard()
            if not isinstance(source, str):
                source = engine.transcribe(source, "ko")[0]
                if not source:
                    raise ValueError("말소리를 확인하세요.")
            import caption_rules

            item = caption_rules.prepare(source, "ko", "en", squad=True)
            warnings = ["기본 번역 · 무전 표현을 확인한 뒤 수동 재생하세요."]
            if item.direct_translation:
                return source, item.direct_translation, warnings
            (text,) = engine.decode_batch([item.model_text], "ko", "en")
            if not text:
                raise ValueError("번역이 완결되지 않았습니다.")
            output = caption_rules.finish(item.model_text, text, "ko", "en", squad=True)
            return source, output.text, [*warnings, *output.warnings]
        if self.public:
            uncertain = False
            if not isinstance(source, str):
                asr = self.recognizer()
                try:
                    source, uncertain = asr.hear(source)
                except (RuntimeError, OSError):
                    if not asr.device.startswith("cuda/"):
                        raise
                    from .public_engine import Recognizer

                    self.fallback = "GPU 인식 오류 · CPU로 전환했습니다."
                    self.asr = Recognizer(models.model_dir(models.TURBO), "cpu")
                    source, uncertain = self.asr.hear(source)
            heard, text, warnings = self.translation().translate(source)
            if uncertain:
                warnings.append("인식문 확인 필요")
            return heard, text, warnings
        from server import speaking

        with speaking.request():
            if isinstance(source, str):
                return safe_result(source, self.translation().translate(source, "ko", "en"))
            model = self.recognizer()
            try:
                result = model.translate(source, "manual", True, "ko", "en")
            except (RuntimeError, OSError):
                if not model.device.startswith("cuda/"):
                    raise
                self.fallback = "GPU 인식 오류 · CPU로 전환했습니다."
                from server.faster_engine import FasterWhisperEngine

                self.asr = FasterWhisperEngine(
                    models.model_dir(models.TURBO),
                    "cpu",
                    BUNDLE / "app/glossary.json",
                    text_translator=self.mt,
                    vad=model.vad,
                )
                result = self.asr.translate(source, "manual", True, "ko", "en")
            return safe_result(result.get("source_text", ""), result, True)

    def standard(self):
        if self.basic is None:
            from engine import Engine

            if not all(models.installed(k) for k in ("tiny", "nllb")):
                raise ValueError("무전 관리에서 기본 번역 또는 Hy-MT3를 설치하세요.")
            try:
                self.basic = Engine("tiny", ("cpu", "hybrid", "cuda")[self.mode], 2)
            except (RuntimeError, OSError):
                if not self.mode:
                    raise
                self.mode = 0
                self.basic = Engine("tiny", "cpu", 2)
                self.fallback = "기본 번역을 CPU로 전환했습니다."
        return self.basic

    def warm(self, raw, stop):
        if self.full:
            self.translation()
            if stop.is_set():
                return
            if models.installed(models.TURBO):
                self.recognizer()
        elif models.installed("tiny") and models.installed("nllb"):
            self.standard()
        elif not raw:
            raise ValueError("무전 관리에서 번역 모델을 설치하세요.")
        if raw and not stop.is_set():
            self.voice.prepare("p18", raw, stop)

    def speak(self, text, raw, speed, device, stop, started):
        import sounddevice as sd

        ve.sentence(text)
        if not device:
            raise ValueError("설정에서 출력 장치를 선택하세요.")
        vo.resolve(sd, device)
        runner = self.voice if raw else self.windows
        if raw and (not self.voice.child or self.voice.child.poll() is not None):
            self.voice.prepare("p18", raw, stop)
        if not stop.is_set():
            vo.broadcast(sd, runner, raw, text, speed, device, stop, lambda: not stop.is_set(), started)

    def stop_sound(self):
        self.voice.stop()
        self.windows.stop()

    def close(self):
        self.stop_sound()
        if self.mt:
            self.mt.close()


class WindowsSpeech:
    """Synthesize to private memory only, never to the system default output."""

    def __init__(self):
        self.child = None

    def stop(self):
        child = self.child
        if child and child.poll() is None:
            child.kill()

    def stream(self, key, raw, text, stop, receive):
        if stop.is_set():
            raise InterruptedError
        script = ROOT / "speech.ps1"
        exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        p = self.child = subprocess.Popen(
            [str(exe), "-NoProfile", "-NonInteractive", "-Command", script.read_text("utf8")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=ve.FLAGS,
        )
        try:
            data, _ = p.communicate(base64.b64encode(text.encode()) + b"\n", timeout=12)
            if p.returncode or not data.strip():
                raise ValueError("Windows 영어 음성 팩을 확인하세요.")
            if not stop.is_set():
                receive(base64.b64decode(data.strip(), validate=True))
        finally:
            self.stop()
            p.wait()
            self.child = None
