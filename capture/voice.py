"""Silero speech detection for continuous capture."""
import numpy as np

TARGET_RATE = 16000
WINDOW = 512          # Silero 입력 단위(16 kHz에서 32 ms)
HISTORY = 6           # 판별마다 앞 창 5개를 문맥으로 함께 넣는다(상태 없는 호출이므로)


class SileroVoice:
    def __init__(self, rate, threshold=0.5, model=None):
        if model is None:
            from faster_whisper.vad import get_vad_model
            model = get_vad_model()
        self.model, self.rate = model, int(rate)
        self.threshold, self.release = threshold, max(0.05, threshold - 0.15)
        self.reset()

    def reset(self):
        self.buffer = np.zeros(0, dtype=np.float32)
        self.fresh = 0
        self.phase = 0.0
        self.speaking = False
        self.probability = 0.0

    def _resample(self, frame):
        if self.rate == TARGET_RATE:
            return frame
        step = self.rate / TARGET_RATE
        positions = np.arange(self.phase, len(frame), step)
        self.phase = positions[-1] + step - len(frame) if len(positions) else self.phase - len(frame)
        return np.interp(positions, np.arange(len(frame)), frame).astype(np.float32)

    def is_speech(self, frame):
        audio = self._resample(np.asarray(frame, dtype=np.float32))
        self.buffer = np.concatenate((self.buffer, audio))[-WINDOW * HISTORY:]
        self.fresh += len(audio)
        if self.fresh >= WINDOW and len(self.buffer) >= WINDOW:
            self.fresh %= WINDOW
            usable = len(self.buffer) // WINDOW * WINDOW
            # faster-whisper 1.2.1 zeros the last 64 samples of its input in place.
            output = self.model(self.buffer[-usable:].copy())
            self.probability = float(np.asarray(output).reshape(-1)[-1])
            limit = self.release if self.speaking else self.threshold
            self.speaking = self.probability >= limit
        return self.speaking


def detector(rate):
    """Silero를 열 수 없으면 None을 돌려 음량 기준만으로 동작하게 한다."""
    try:
        return SileroVoice(rate)
    except Exception:
        # ONNX Runtime also raises native exceptions outside the standard OSError hierarchy.
        import traceback
        traceback.print_exc()
        return None


class LiveFilter:
    """Load outside the audio callback. A failed model stays disabled for this session."""

    def __init__(self, rate):
        self.rate = rate
        self.model = None
        self.failed = False

    def prepare(self):
        if self.model is None and not self.failed:
            model = detector(self.rate)
            self.failed = model is None
            self.model = model

    def reset(self):
        if self.model is not None:
            self.model.reset()

    def is_speech(self, frame):
        if self.failed or self.model is None:
            return None
        try:
            return self.model.is_speech(frame)
        except Exception:
            self.failed = True
            return None
