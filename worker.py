"""Capture and inference run outside Tk so Stop releases model memory immediately."""
import argparse
import json
import math
import queue
import sys
import threading
import time

from engine import Engine, LANGUAGES, PROFILES, configure
from models import SIZES, available_models
from capture import program_input
from capture.continuous import LIVE_DEFAULTS, SpeechSegmenter, live_settings

_OUTPUT = threading.Lock()


def emit(kind, **values):
    with _OUTPUT:
        print(json.dumps(dict(kind=kind, **values)), flush=True)


class CaptureControl:
    def __init__(self, settings, meter=False, voice_filter=True):
        self.settings = settings
        self.meter = meter
        self.voice_filter = voice_filter
        self.dropped = 0
        self.level = None

    def receive(self, line):
        message = json.loads(line)
        if "threshold" in message:
            self.settings = live_settings(message["threshold"], message["silence"],
                                          message.get("early_inference", self.settings.early_inference),
                                          message.get("edge_recovery", self.settings.edge_recovery))
        if "voice_filter" in message:
            self.voice_filter = message["voice_filter"] is True
        if "meter" in message:
            self.meter = message["meter"] is True
            if not self.meter:
                self.level = None


def watch_gui(handle, control=None):
    # Keep stdin available to native DLL initialization. GUI closure breaks the pipe.
    import ctypes
    import os
    from ctypes import wintypes

    peek = ctypes.windll.kernel32.PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                     wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID]
    import sys
    available = wintypes.DWORD()
    pending = b""
    while peek(handle, None, 0, None, ctypes.byref(available), None):
        if control is not None:
            if available.value:
                pending += os.read(sys.stdin.fileno(), min(available.value, 4096))
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    try:
                        control.receive(line)
                    except (KeyError, TypeError, ValueError):
                        emit("status", message="음성 감지 설정을 읽을 수 없습니다.")
            if control.meter and control.level is not None:
                emit("level", rms=control.level)
        time.sleep(.12 if control and control.meter else .25)
    os._exit(0)


def devices():
    import sounddevice as sd
    from capture import loopback
    from capture.devices import DeviceCatalog

    options = {}
    errors = []
    default = ""
    try:
        for entry in loopback.list_devices():
            options[loopback.device_label(entry)] = entry
        if options:
            default = loopback.default_label()
    except (OSError, RuntimeError, ValueError, LookupError) as exc:
        errors.append("스피커 입력 · " + str(exc))
    try:
        catalog = DeviceCatalog(sd.query_devices(), sd.query_hostapis())
        if catalog.available("input"):
            options.update(catalog.options("input"))
    except (sd.PortAudioError, OSError, RuntimeError, ValueError) as exc:
        errors.append("마이크 입력 · " + str(exc))
    if not options:
        errors.insert(0, "사용 가능한 음성 입력이 없습니다. 장치를 연결하고 새로고침하세요.")
    return dict(options=options, default=default if default in options else "", message=" / ".join(errors))


def open_input(selection, callback):
    from capture.loopback import LoopbackStream, is_loopback
    if program_input.selected(selection):
        stream = program_input.ProgramStream(selection, callback)
        return stream, stream.rate
    if is_loopback(selection):
        stream = LoopbackStream(selection, callback)
        return stream, stream.rate
    import sounddevice as sd
    from capture.devices import resolve_device_index
    index = resolve_device_index(sd, selection, "input")
    rate = int(sd.query_devices(index, "input")["default_samplerate"])
    stream = sd.InputStream(device=index, samplerate=rate, channels=1, dtype="float32",
                            blocksize=round(rate * .02), callback=callback)
    return stream, rate


def report_program(stream, previous):
    status = getattr(stream, "status", None)
    if isinstance(stream, program_input.ProgramStream) and status != previous:
        emit("program", message=status, connected=stream.connected.is_set())
        return status
    return previous


def preview(selection, control):
    import numpy as np
    from capture.loopback import is_loopback
    errors = queue.SimpleQueue()

    def measure(data, frames, timing, status):
        if status == program_input.DISCONNECTED:
            control.level = 0.0
            return
        if not frames:
            if status:
                errors.put(str(status))
            return
        samples = data[:, 0]
        value = float(np.sqrt(np.mean(samples * samples)))
        control.level = value if math.isfinite(value) else 0.0

    stream, _ = open_input(selection, measure)
    try:
        stream.start()
        previous = None
        while True:
            previous = report_program(stream, previous)
            try:
                error = errors.get(timeout=.25)
            except queue.Empty:
                if not is_loopback(selection) and not stream.active:
                    raise RuntimeError("입력 장치가 중지되었습니다.")
                continue
            raise RuntimeError(error)
    finally:
        stream.close()


def listen(engine, selection, source, target, control):
    from scipy.signal import resample_poly
    from capture.loopback import is_loopback

    clips = queue.Queue(maxsize=1)
    errors = queue.SimpleQueue()
    generation = 0
    control.dropped = 0
    applied_settings = None

    def capture(data, frames, timing, status):
        nonlocal generation, applied_settings
        if status == program_input.DISCONNECTED:
            generation += 1
            segmenter.reset()
            control.level = 0.0
            return
        if status:
            if not frames:
                errors.put(str(status))
                return
            segmenter.reset()
        settings = control.settings
        if settings is not applied_settings:
            applied_settings = settings
            if settings.edge_recovery and (source, target) != ("en", "ko"):
                settings = live_settings(settings.threshold, settings.silence_seconds, settings.early_inference)
            if settings != segmenter.settings:
                segmenter.draft = None
                segmenter.settings = settings
        wanted = speech_filter if control.voice_filter and speech_filter.model is not None and not speech_filter.failed else None
        if not segmenter.active and segmenter.voice_detector is not wanted:
            segmenter.voice_detector = wanted
            if wanted is not None:
                wanted.reset()
        for kind, clip in segmenter.feed(data[:, 0], time.monotonic()):
            if kind == "draft":
                # A draft can only occupy a free slot. Never evict a confirmed utterance.
                try:
                    clips.put_nowait((generation, clip, True))
                except queue.Full:
                    pass
            elif kind == "end":
                try:
                    previous_epoch, _, was_draft = clips.get_nowait()
                    if not was_draft and previous_epoch == generation:
                        control.dropped += 1
                except queue.Empty:
                    pass
                clips.put_nowait((generation, clip, False))
        if control.meter:
            control.level = segmenter.level

    def guarded_capture(data, frames, timing, status):
        try:
            capture(data, frames, timing, status)
        except Exception as exc:
            errors.put(str(exc))

    stream, rate = open_input(selection, guarded_capture)
    try:
        from capture.voice import LiveFilter
        speech_filter = LiveFilter(rate)
        if control.voice_filter:
            speech_filter.prepare()
        segmenter = SpeechSegmenter(rate, control.settings)
        warned = ""
        divisor = math.gcd(rate, 16000)
        stream.start()
        emit("ready", device=engine.device_name)
        previous = None
        prepared = None
        while True:
            if control.voice_filter:
                speech_filter.prepare()
            warning = ""
            if control.voice_filter and speech_filter.failed:
                warning = "말소리 판별 실패 · 음량 기준만 사용 중입니다. 자막을 다시 시작하세요."
            elif control.voice_filter and time.monotonic() < segmenter.low_level_until:
                warning = "말소리가 작습니다. 음성 감지 설정에서 ‘작은 소리 무시 기준’을 낮춰 보세요."
            if warning != warned:
                emit("filter_warning", message=warning, failed=bool(control.voice_filter and speech_filter.failed))
                warned = warning
            previous = report_program(stream, previous)
            if not errors.empty():
                raise RuntimeError(errors.get())
            try:
                epoch, clip, draft = clips.get(timeout=.25)
                if epoch != generation or (draft and segmenter.draft is not clip):
                    continue
            except queue.Empty:
                if not is_loopback(selection) and not stream.active:
                    raise RuntimeError("입력 장치가 중지되었습니다. 다시 선택하세요.")
                continue
            # Identity is preserved only if the exact same audio reached the normal end.
            reused = prepared is not None and prepared[0] is clip
            if reused:
                _, caption, warnings, partial = prepared
            else:
                samples = clip["samples"]
                if rate != 16000:
                    samples = resample_poly(samples, 16000 // divisor, rate // divisor)
                try:
                    caption = engine.caption(samples, source, target)
                except (RuntimeError, ValueError):
                    # An optional attempt may fail. Retry only on a confirmed clip.
                    if not draft:
                        raise
                    prepared = None
                    continue
                warnings, partial = engine.warnings, engine.partial
            prepared = None
            if draft:
                prepared = (clip, caption, warnings, partial)
                continue
            if caption and epoch == generation:
                emit("caption", original=caption[0], translation=caption[1], dropped=control.dropped,
                     delay=round(time.monotonic() - clip["released_at"], 2),
                     warnings=warnings, partial=partial, early=reused)
    finally:
        stream.close()


def failure_message(error, device):
    reason = str(error)
    detail = reason.lower()
    if device in ("cuda", "hybrid") and any(s in detail for s in ("out of memory", "cublas_status_alloc_failed",
                                                       "cudnn_status_alloc_failed")):
        return "GPU 메모리가 부족합니다. 게임의 그래픽 메모리 사용량을 줄이거나 더 작은 모델 또는 CPU를 선택하세요."
    if device in ("cuda", "hybrid") and ("driver version is insufficient" in detail or "no kernel image" in detail):
        return "이 CUDA 엔진을 실행할 수 없습니다. NVIDIA 드라이버를 업데이트한 뒤 다시 시도하세요. 원인 · " + reason
    return reason


def log_failure(error):
    # Keep exception messages (which may include input text) out of the persistent log.
    import traceback
    if sys.stderr is not None:
        traceback.print_tb(error.__traceback__)
        print(type(error).__name__, file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--devices", action="store_true")
    parser.add_argument("--gui-session", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--model", choices=SIZES, default="tiny")
    parser.add_argument("--device", choices=["cpu", "cuda", "hybrid", "vulkan"], default="cpu")
    parser.add_argument("--benchmark", action="store_true", help="Measure full captions on bundled speech")
    parser.add_argument("--translator", choices=("nllb", "bergamot"), default="nllb")
    parser.add_argument("--threads", type=int, choices=[1, 2, 3, 4], default=2)
    parser.add_argument("--profile", choices=PROFILES.values(), default="general")
    parser.add_argument("--game-map")
    parser.add_argument("--game-mode")
    parser.add_argument("--source", choices=LANGUAGES, default="en")
    parser.add_argument("--target", choices=LANGUAGES, default="ko")
    parser.add_argument("--input", default="null", help="JSON device reference")
    parser.add_argument("--meter-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--threshold", type=float, default=LIVE_DEFAULTS.threshold)
    parser.add_argument("--silence-seconds", type=float, default=LIVE_DEFAULTS.silence_seconds)
    parser.add_argument("--early-inference", action="store_true")
    parser.add_argument("--edge-recovery", action="store_true")
    parser.add_argument("--voice-filter", choices=("silero", "off"), default=None,
                        help="Ignore loud non-speech sound (gunfire, music) before recognition")
    parser.add_argument("--file", help="Process a local test clip once")
    args = parser.parse_args()
    try:
        run(args)
    except ImportError as error:
        log_failure(error)
        emit("error", repair_base=True, message="번역 엔진 파일을 불러올 수 없습니다. ‘번역 엔진 설치’로 복구하세요. 원인 · " + str(error))
        raise SystemExit(1)
    except Exception as error:
        log_failure(error)
        emit("error", message=failure_message(error, args.device))
        raise SystemExit(1)


def run(args):
    configure(args.threads)
    if args.devices:
        emit("devices", **devices())
        return
    if args.source == args.target:
        raise ValueError("서로 다른 입력 언어와 자막 언어를 선택하세요.")
    from capture.continuous import filter_enabled
    enabled = filter_enabled(args.profile, {}) if args.voice_filter is None else args.voice_filter == "silero"
    settings = live_settings(args.threshold, args.silence_seconds, args.early_inference, args.edge_recovery)
    control = CaptureControl(settings, meter=args.meter_only, voice_filter=enabled)
    if args.gui_session:
        import msvcrt
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
        threading.Thread(target=watch_gui, args=(handle, control), daemon=True).start()
    if args.meter_only:
        if not args.gui_session:
            raise ValueError("--meter-only requires --gui-session")
        preview(json.loads(args.input), control)
        return
    if args.model not in available_models(args.device, args.source):
        raise ValueError("선택한 장치와 입력 언어에서 이 음성 모델을 사용할 수 없습니다.")
    from models import supports_bergamot
    if args.translator == "bergamot" and not supports_bergamot(args.device, args.source, args.target):
        raise ValueError("경량 번역기는 CPU 또는 하이브리드 영어→한국어를 선택하세요.")
    start = time.monotonic()
    engine = Engine(args.model, args.device, args.threads, profile=args.profile,
                    map_name=args.game_map, map_mode=args.game_mode, translator=args.translator)
    if args.benchmark:
        from benchmark import measure
        emit("benchmark", model=args.model, **measure(engine))
    elif args.file:
        ready = time.monotonic()
        caption = engine.caption(args.file, args.source, args.target)
        emit("file", caption=caption, load=round(ready-start, 2), seconds=round(time.monotonic()-ready, 2),
             warnings=engine.warnings, partial=engine.partial)
    else:
        listen(engine, json.loads(args.input), args.source, args.target, control)


if __name__ == "__main__":
    main()
