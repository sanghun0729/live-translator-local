"""Silero 음성 판별로 총성·음악·폭발음처럼 큰 소리만 있는 구간을 발화에서 뺀다.

SpeechSegmenter의 voice_detector로 쓴다. 음량 기준과 함께(AND) 적용하므로 소리를 더 받아들이지는 않고
말소리가 아닌 큰 소리만 걸러 낸다. 모델은 faster-whisper에 포함된 ONNX 파일을 CPU 1스레드로 돌린다.
"""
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
            output = self.model(self.buffer[-usable:])
            self.probability = float(np.asarray(output).reshape(-1)[-1])
            limit = self.release if self.speaking else self.threshold
            self.speaking = self.probability >= limit
        return self.speaking


def detector(rate):
    """Silero를 열 수 없으면 None을 돌려 음량 기준만으로 동작하게 한다."""
    try:
        return SileroVoice(rate)
    except (ImportError, RuntimeError, OSError, ValueError):
        return None
