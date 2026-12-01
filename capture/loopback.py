"""Windows WASAPI 스피커 캡처. 마이크/TTS의 sounddevice 장치 번호와 분리한다."""
import sys
import threading
import time

from .devices import DeviceSelectionError

BACKEND = "wasapi_loopback"
HOSTAPI = "Windows WASAPI loopback"


def is_loopback(selection):
    return isinstance(selection, dict) and selection.get("backend") == BACKEND


def load_backend():
    if sys.platform != "win32":
        raise DeviceSelectionError("스피커 소리 직접 녹음은 Windows에서 사용할 수 있습니다.")
    try:
        import pyaudiowpatch
        return pyaudiowpatch
    except ImportError as exc:
        raise DeviceSelectionError("번역 엔진을 설치한 뒤 장치를 새로고침하세요.") from exc


def reference(info):
    return {"backend": BACKEND, "index": int(info["index"]), "name": info["name"], "hostapi": HOSTAPI}


def device_label(selection):
    name = selection["name"].removesuffix(" [Loopback]")
    return f"스피커 소리 · [{selection['index']}] {name}"


def list_devices():
    backend = load_backend()
    manager = backend.PyAudio()
    try:
        return [reference(info) for info in manager.get_loopback_device_info_generator()
                if info.get("isLoopbackDevice") and info.get("maxInputChannels", 0) > 0]
    finally:
        manager.terminate()


def default_label():
    manager = load_backend().PyAudio()
    try:
        return device_label(reference(manager.get_default_wasapi_loopback()))
    except (OSError, LookupError, ValueError):
        return ""
    finally:
        manager.terminate()


def resolve(selection, devices):
    if not is_loopback(selection) or not isinstance(selection.get("name"), str):
        raise DeviceSelectionError("저장된 스피커 정보가 잘못되었습니다. 녹음 대상에서 다시 선택하세요.")
    matches = [info for info in devices if info["name"] == selection["name"]]
    # 같은 이름의 서로 다른 출력은 임의로 선택하지 않는다.
    if len(matches) != 1:
        message = "같은 이름의 스피커가 여러 개입니다" if matches else "저장한 스피커를 찾을 수 없습니다"
        raise DeviceSelectionError(message + ". 연결을 확인하고, 이름이 겹치면 Windows에서 이름을 구분한 뒤 목록을 새로고침하세요.")
    return matches[0]


class LoopbackStream:
    """Recorder가 사용하는 start/stop/close 인터페이스를 WASAPI 입력에 맞춘다."""
    def __init__(self, selection, capture, *, backend=None, clock=time.monotonic):
        import numpy as np
        self.np = np
        self.backend = backend or load_backend()
        self.capture = capture
        self.clock = clock
        self.manager = self.backend.PyAudio()
        self.stream = None
        self.worker = None
        self.closed = False
        self.error = ""
        self.delivery = threading.Lock()
        self.stopped = threading.Event()
        self.last_native = self.last_emit = self.clock()
        try:
            devices = [info for info in self.manager.get_loopback_device_info_generator()
                       if info.get("isLoopbackDevice") and info.get("maxInputChannels", 0) > 0]
            info = resolve(selection, devices)
            self.rate = int(info["defaultSampleRate"])
            self.channels = int(info["maxInputChannels"])
            if not 8000 <= self.rate <= 192000 or not 1 <= self.channels <= 32:
                raise DeviceSelectionError("스피커의 샘플레이트 또는 채널 수를 지원하지 않습니다.")
            self.blocksize = max(1, round(self.rate * 0.02))
            self.stream = self.manager.open(format=self.backend.paInt16, channels=self.channels,
                                            rate=self.rate, input=True, input_device_index=int(info["index"]),
                                            frames_per_buffer=self.blocksize, stream_callback=self._callback,
                                            start=False)
        except BaseException:
            self.close()
            raise

    def _fail(self, message):
        self.error = f"스피커 캡처 오류: {message}"
        self.capture(self.np.empty((0, 1), dtype=self.np.float32), 0, None, self.error)

    def _callback(self, data, frames, timing, status):
        if self.stopped.is_set() or self.closed:
            return None, self.backend.paComplete
        try:
            samples = self.np.frombuffer(data, dtype="<i2").reshape(frames, self.channels)
            mono = samples.mean(axis=1, dtype=self.np.float32) / 32768.0
            with self.delivery:
                self.last_native = self.last_emit = self.clock()
                self.capture(mono.reshape(-1, 1), frames, timing, f"WASAPI 상태 {status}" if status else "")
            return None, self.backend.paContinue
        except Exception as exc:
            self._fail(str(exc))
            return None, self.backend.paAbort

    def fill_silence(self):
        # 일부 출력은 완전 무음일 때 콜백을 멈춘다. 이때도 발화 종료와 20초 제한이 진행되어야 한다.
        with self.delivery:
            now = self.clock()
            if now - self.last_native < 0.04 or self.closed or self.stopped.is_set():
                return
            frames = min(round(self.rate * 0.1), int((now - self.last_emit) * self.rate))
            if frames >= self.blocksize:
                self.last_emit += frames / self.rate
                self.capture(self.np.zeros((frames, 1), dtype=self.np.float32), frames, None, "")

    def _watch(self):
        while not self.stopped.wait(0.02):
            try:
                if not self.stream.is_active():
                    self._fail("장치가 중지됐습니다. 연결을 확인하고 장치를 다시 적용하세요.")
                    return
                self.fill_silence()
            except Exception as exc:
                self._fail(str(exc))
                return

    def start(self):
        self.last_native = self.last_emit = self.clock()
        self.stream.start_stream()
        self.worker = threading.Thread(target=self._watch, name="speaker-silence", daemon=True)
        self.worker.start()

    def stop(self):
        if self.stopped.is_set():
            return
        self.stopped.set()
        if self.worker is not None:
            self.worker.join(timeout=1)
        if self.stream is not None:
            self.stream.stop_stream()

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.stop()
        finally:
            try:
                if self.stream is not None:
                    self.stream.close()
            finally:
                self.manager.terminate()
