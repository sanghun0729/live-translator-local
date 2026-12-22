"""Local device selection, hotkeys and preferences. No keyboard hook."""

import ctypes as ct
from ctypes import wintypes
import json, queue, threading, time
import numpy as np
from .components import DATA
from . import voice_profile as vp

DEFAULT = dict(
    mic=None, output=None, voice="", speed=100, auto=False, mode=0, keys=["F8", "F9", "F10"], overlay=True
)
KEYS = ["없음"] + [
    m + "F" + str(i)
    for m in ("", "Ctrl+", "Alt+", "Shift+")
    for i in range(1, 12)
    if m + "F" + str(i) not in ("Alt+F4", "Alt+F10")
]


def load():
    try:
        raw = json.loads((DATA / "options.json").read_text("utf8"))
        values = {k: raw.get(k, v) for k, v in DEFAULT.items()}
        validate(values)
        return values
    except (OSError, ValueError, TypeError, AttributeError):
        return dict(DEFAULT, keys=DEFAULT["keys"].copy())


def validate(values):
    if (
        type(values["mode"]) != int
        or type(values["speed"]) != int
        or values["mode"] not in (0, 1, 2)
        or values["speed"] not in vp.SPEEDS
    ):
        raise ValueError("연산 방식과 속도를 확인하세요.")
    if not isinstance(values["keys"], list):
        raise ValueError("단축키를 확인하세요.")
    active = [k for k in values["keys"] if k != "없음"]
    if len(active) != len(set(active)) or len(values["keys"]) != 3 or not all(k in KEYS for k in active):
        raise ValueError("서로 다른 단축키를 지정하세요.")
    if not isinstance(values["voice"], str) or any(type(values[k]) is not bool for k in ("auto", "overlay")):
        raise ValueError("설정을 확인하세요.")
    for key in ("mic", "output"):
        if values[key] is not None and not isinstance(values[key], str):
            raise ValueError("장치 선택을 확인하세요.")
    if values["auto"] and not values["output"]:
        raise ValueError("자동 TTS를 쓰려면 먼저 출력 장치를 지정하세요.")


def save(values):
    validate(values)
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = DATA / "options.tmp"
    tmp.write_text(json.dumps({k: values[k] for k in DEFAULT}, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(DATA / "options.json")


def endpoints(kind, sd=None):
    if sd is None:
        import sounddevice as sd
    out = {}
    for i, d in enumerate(sd.query_devices()):
        if sd.query_hostapis(d["hostapi"])["name"] != "Windows WASAPI" or not d["max_" + kind + "_channels"]:
            continue
        out.setdefault(d["name"], []).append(i)
    return {name: indices[0] for name, indices in out.items() if len(indices) == 1}


def reference(name):
    ix = endpoints("output").get(name)
    if ix is None:
        raise ValueError("오른쪽 위 설정에서 연결된 출력 장치를 선택하세요.")
    return dict(index=ix, name=name, hostapi="Windows WASAPI")


def capture(name, release, cancel, level, enroll=False):
    import sounddevice as sd

    i = endpoints("input").get(name)
    if i is None:
        raise ValueError("설정에서 사용할 마이크를 선택하세요.")
    if enroll and vp.microphones(sd).get(name) != i:
        raise ValueError("개인 목소리 등록에는 실제 마이크를 선택하세요. 가상 입력은 사용할 수 없습니다.")
    hz = int(sd.query_devices(i)["default_samplerate"])
    chunks = []
    with sd.InputStream(device=i, channels=1, samplerate=hz, dtype="float32") as s:
        if endpoints("input").get(name) != i:
            raise ValueError("마이크가 변경되었습니다.")
        while not release.is_set() and not cancel.is_set() and len(chunks) < 750:
            a, over = s.read(hz // 25)
            if over:
                raise ValueError("녹음이 끊겼습니다. 다시 시도하세요.")
            level((len(chunks) + 1) / 25, float(np.max(np.abs(a))))
            chunks.append(a[:, 0].copy())
    if cancel.is_set():
        raise InterruptedError
    if not chunks:
        raise ValueError("조금 더 길게 말하세요.")
    if len(chunks) >= 750 and not enroll:
        raise ValueError("30초 제한에 도달했습니다. 짧게 나눠 말하세요.")
    if endpoints("input").get(name) != i:
        raise ValueError("마이크 연결이 변경되었습니다.")
    data = np.concatenate(chunks)
    if enroll:
        return vp.prepare(data, hz)
    return vp.resample(data, hz, 16000)


class Keys(threading.Thread):
    """Register only the selected combinations on an independent message queue."""

    def __init__(self, send):
        super().__init__(daemon=True)
        self.send = send
        self.updates = queue.SimpleQueue()
        self.start()

    def run(self):
        u = ct.windll.user32
        m = wintypes.MSG()
        registered = {}
        held = None
        while True:
            if not self.updates.empty():
                keys = self.updates.get()
                for i in registered:
                    u.UnregisterHotKey(None, i)
                registered.clear()
                if held:
                    self.send("abort", None)
                held = None
                if keys is None:
                    return
                bad = []
                for i, k in enumerate(keys, 1):
                    if k == "없음":
                        continue
                    mod, num = k.split("F")
                    vk = 111 + int(num)
                    if u.RegisterHotKey(
                        None, i, 0x4000 | {"": 0, "Ctrl+": 2, "Alt+": 1, "Shift+": 4}[mod], vk
                    ):
                        registered[i] = vk
                    else:
                        bad.append(k)
                self.send("keys", bad)
            while u.PeekMessageW(ct.byref(m), None, 0x312, 0x312, 1):
                if m.wParam not in registered:
                    continue
                if m.wParam == 1:
                    held = registered[1]
                self.send("key", m.wParam)
            if held and not u.GetAsyncKeyState(held) & 0x8000:
                held = None
                self.send("release", None)
            time.sleep(0.015)
