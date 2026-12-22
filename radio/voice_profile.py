"""Local, per-Windows-user voice library. Audio never enters game history."""

import base64
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile
import wave

import numpy as np

RATE = 24000
LIMIT = 30
MAX_BYTES = 12_000_000
SPEEDS = (80, 90, 95, 100, 105, 110, 120)


def home():
    from .components import DATA

    return DATA / "voice"


def resample(x, src, dst):
    if src == dst:
        return x
    from scipy.signal import resample_poly

    d = math.gcd(src, dst)
    return resample_poly(x, dst // d, src // d).astype("float32")


def pcm(x):
    return np.rint(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def samples(raw):
    return np.frombuffer(raw, dtype="<i2").astype("float32") / 32768


def read_wav(path):
    with open(path, "rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("파일이 너무 큽니다.")
    with wave.open(io.BytesIO(data)) as w:
        rate, channels, width, count = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        if (
            rate not in (16000, 22050, 24000, 32000, 44100, 48000, 96000)
            or channels not in (1, 2)
            or width != 2
            or not 5 * rate <= count <= LIMIT * rate
        ):
            raise ValueError("5~30초 길이의 16비트 PCM WAV를 선택하세요.")
        raw = w.readframes(count)
        if len(raw) != count * channels * width:
            raise ValueError("불완전한 WAV 파일입니다.")
    x = samples(raw).reshape(-1, channels).mean(axis=1)
    return prepare(x, rate)


def prepare(x, rate):
    if not 5 * rate <= len(x) <= LIMIT * rate or not np.isfinite(x).all():
        raise ValueError("5~30초 길이로 다시 녹음하세요.")
    if np.mean(np.abs(x) >= 0.995) > 0.001:
        raise ValueError("소리가 찌그러집니다. 마이크 음량을 낮춰 다시 녹음하세요.")
    return pcm(resample(x, rate, RATE))


def quality(raw):
    if not 10 * RATE <= len(raw) <= LIMIT * RATE * 2 or len(raw) % 2:
        raise ValueError("5~30초의 참조 음성이 필요합니다.")
    x = samples(raw)
    frames = x[: len(x) // 600 * 600].reshape(-1, 600)
    db = 10 * np.log10(np.mean(frames**2, axis=1) + 1e-10)
    floor, peak = np.percentile(db, (10, 95))
    if peak < -40 or np.count_nonzero(db >= max(-45, peak - 18)) < 80:
        raise ValueError("목소리가 작거나 너무 짧습니다. 2초 이상 또렷하게 말하세요.")
    if np.mean(np.abs(x) >= 0.995) > 0.001:
        raise ValueError("음량이 너무 큽니다. 마이크를 멀리 두세요.")
    if peak - floor < 9:
        raise ValueError("배경음과 발화를 구분하기 어렵습니다. 앞뒤로 1초씩 쉬어 주세요.")
    note = "잡음 주의 · 조용한 곳에서 재녹음 권장" if floor > -40 or peak - floor < 20 else "검사 통과"
    return f"{len(x) / RATE:.1f}초 · 낮은 구간 {floor:.0f} dBFS · 음량 차 {peak - floor:.0f} dB · {note}"


def stretch(x, percent):
    """Waveform similarity overlap-add, fixed sample rate and pitch."""
    if percent not in SPEEDS:
        raise ValueError("지원하지 않는 속도입니다.")
    hop, search = 480, 168
    if percent == 100 or len(x) < hop * 2:
        return x
    length = round(len(x) * 100 / percent)
    src = np.pad(x, (0, hop * 3))
    y = np.zeros(length + 2 * hop, dtype="float32")
    y[: 2 * hop] = x[: 2 * hop]
    fade = np.arange(hop, dtype="float32") / hop
    for i in range(hop, length, hop):
        pos = round(i * percent / 100)
        start = pos - search
        region = src[start : pos + search + hop]
        tail = y[i : i + hop]
        dot = np.correlate(region, tail, "valid")
        sums = np.cumsum(np.r_[0.0, region * region], dtype="float64")
        score = dot / np.sqrt(sums[hop:] - sums[:-hop] + 1e-9)
        offset = start + int(np.argmax(score))
        tail += fade * (src[offset : offset + hop] - tail)
        y[i + hop : i + 2 * hop] = src[offset + hop : offset + 2 * hop]
    return y[:length]


def microphones(sd):
    devices = {}
    for i, d in enumerate(sd.query_devices()):
        name = d["name"]
        if (
            sd.query_hostapis(d["hostapi"])["name"] == "Windows WASAPI"
            and d["max_input_channels"]
            and not d["max_output_channels"]
            and re.search(r"마이크|mic\b|microphone", name, re.I)
            and not re.search(
                "virtual|cable|voicemeeter|stereo mix|스테레오|stream|obs|discord|capture|loopback|sonar|가상|voicemod",
                name,
                re.I,
            )
        ):
            devices.setdefault(name, []).append(i)
    return {k: v[0] for k, v in devices.items() if len(v) == 1}


def protect(data, decrypt=False):
    """Current-user DPAPI, compatible with desktop profiles; no pywin32 dependency."""
    import ctypes as ct
    from ctypes import wintypes as wt

    class Blob(ct.Structure):
        _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]

    buffer = ct.create_string_buffer(data)
    src, dst = Blob(len(data), ct.cast(buffer, ct.c_void_p)), Blob()
    crypt = ct.WinDLL("crypt32", use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [
        ct.POINTER(Blob),
        ct.c_void_p,
        ct.c_void_p,
        ct.c_void_p,
        ct.c_void_p,
        wt.DWORD,
        ct.POINTER(Blob),
    ]
    fn.restype = wt.BOOL
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise ct.WinError(ct.get_last_error())
    try:
        return ct.string_at(dst.data, dst.size)
    finally:
        ct.memset(dst.data, 0, dst.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.data))


class Library:
    """One encrypted atomic snapshot. Failed writes never change the live selection."""

    def __init__(self, directory=None, *, empty=False):
        self.path = (directory or home()) / "profiles.bin"
        self.items, self.selected, self.speed, self.model = {}, "", 100, "p18"
        self.readonly = empty
        if not empty and self.path.exists():
            with self.path.open("rb") as f:
                data = f.read(14_000_000)
            doc = json.loads(protect(data, True))
            if doc["v"] != 1 or doc["speed"] not in SPEEDS or doc["model"] not in ("p18", "p100"):
                raise ValueError("지원하지 않는 설정입니다.")
            self.items = {k: base64.b64decode(v, validate=True) for k, v in doc["items"].items()}
            self.selected, self.speed, self.model = doc["selected"], doc["speed"], doc["model"]
            if self.selected and self.selected not in self.items:
                raise ValueError("저장된 선택이 올바르지 않습니다.")

    def _save(self, items, selected, speed, model):
        if self.readonly:
            raise ValueError("기존 개인 음성이 손상되어 덮어쓸 수 없습니다.")
        doc = dict(
            v=1,
            selected=selected,
            speed=speed,
            model=model,
            items={k: base64.b64encode(v).decode("ascii") for k, v in items.items()},
        )
        data = protect(json.dumps(doc).encode())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.NamedTemporaryFile(delete=False, dir=self.path.parent)
        try:
            with tmp:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp.name, self.path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        self.items, self.selected, self.speed, self.model = items, selected, speed, model

    def add(self, language, label, raw):
        label = " ".join(label.split())
        if not label or len(label) > 24 or language not in ("한국어", "영어"):
            raise ValueError("이름을 1~24자로 입력하세요.")
        key = language + " · " + label
        if len(self.items) >= 6 or key in self.items:
            raise ValueError("다른 이름을 사용하세요. 최대 6개까지 등록할 수 있습니다.")
        quality(raw)
        self._save({**self.items, key: raw}, self.selected, self.speed, self.model)
        return key

    def choose(self, key, speed, model):
        if (key and key not in self.items) or speed not in SPEEDS or model not in ("p18", "p100"):
            raise ValueError("목소리와 속도를 다시 확인하세요.")
        self._save(self.items, key, speed, model)

    def delete(self, key):
        items = self.items.copy()
        del items[key]
        self._save(items, "" if self.selected == key else self.selected, self.speed, self.model)
