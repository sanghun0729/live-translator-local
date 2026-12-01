"""Capture and inference run outside Tk so Stop releases model memory immediately."""
import argparse
import json
import math
import queue
import threading
import time

from engine import Engine, LANGUAGES, PROFILES, configure


def emit(kind, **values):
    print(json.dumps(dict(kind=kind, **values)), flush=True)


def watch_gui(handle):
    # Keep stdin available to native DLL initialization. GUI closure breaks the pipe.
    import ctypes
    import os
    from ctypes import wintypes

    peek = ctypes.windll.kernel32.PeekNamedPipe
    peek.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                     wintypes.LPVOID, wintypes.LPVOID, wintypes.LPVOID]
    while peek(handle, None, 0, None, None, None):
        time.sleep(.25)
    os._exit(0)


def devices():
    import sounddevice as sd
    from capture import loopback
    from capture.devices import DeviceCatalog

    options = {}
    for entry in loopback.list_devices():
        options[loopback.device_label(entry)] = entry
    catalog = DeviceCatalog(sd.query_devices(), sd.query_hostapis())
    options.update(catalog.options("input"))
    return options


def listen(engine, selection, source, target):
    import sounddevice as sd
    from scipy.signal import resample_poly
    from capture.continuous import ContinuousSettings, SpeechSegmenter
    from capture.devices import resolve_device_index
    from capture.loopback import LoopbackStream, is_loopback

    clips = queue.Queue(maxsize=1)
    errors = queue.SimpleQueue()
    dropped = 0

    def capture(data, frames, timing, status):
        nonlocal dropped
        if status:
            if not frames:
                errors.put(str(status))
                return
            segmenter.reset()
        for kind, clip in segmenter.feed(data[:, 0], time.monotonic()):
            if kind == "end":
                try:
                    clips.get_nowait()
                    dropped += 1
                except queue.Empty:
                    pass
                clips.put_nowait(clip)

    def guarded_capture(data, frames, timing, status):
        try:
            capture(data, frames, timing, status)
        except Exception as exc:
            errors.put(str(exc))

    if is_loopback(selection):
        stream = LoopbackStream(selection, guarded_capture)
        rate = stream.rate
    else:
        index = resolve_device_index(sd, selection, "input")
        rate = int(sd.query_devices(index, "input")["default_samplerate"])
        stream = sd.InputStream(device=index, samplerate=rate, channels=1, dtype="float32",
                                blocksize=round(rate * .02), callback=guarded_capture)
    try:
        segmenter = SpeechSegmenter(rate, ContinuousSettings(silence_seconds=.5, max_seconds=8))
        divisor = math.gcd(rate, 16000)
        stream.start()
        emit("ready", device=engine.device_name)
        while True:
            if not errors.empty():
                raise RuntimeError(errors.get())
            try:
                clip = clips.get(timeout=.25)
            except queue.Empty:
                if not is_loopback(selection) and not stream.active:
                    raise RuntimeError("입력 장치가 중지되었습니다. 다시 선택하세요.")
                continue
            samples = clip["samples"]
            if rate != 16000:
                samples = resample_poly(samples, 16000 // divisor, rate // divisor)
            caption = engine.caption(samples, source, target)
            if caption:
                emit("caption", original=caption[0], translation=caption[1], dropped=dropped,
                     delay=round(time.monotonic() - clip["released_at"], 2))
    finally:
        stream.close()


def main():
    import sys
    parser = argparse.ArgumentParser()
    parser.add_argument("--devices", action="store_true")
    parser.add_argument("--gui-session", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--model", choices=["tiny", "base", "small"], default="tiny")
    parser.add_argument("--device", choices=["cpu", "cuda", "vulkan"], default="cpu")
    parser.add_argument("--benchmark", action="store_true", help="Measure full captions on bundled speech")
    parser.add_argument("--threads", type=int, choices=[1, 2, 3, 4], default=2)
    parser.add_argument("--profile", choices=PROFILES.values(), default="general")
    parser.add_argument("--source", choices=LANGUAGES, default="en")
    parser.add_argument("--target", choices=LANGUAGES, default="ko")
    parser.add_argument("--input", default="null", help="JSON device reference")
    parser.add_argument("--file", help="Process a local test clip once")
    args = parser.parse_args()
    configure(args.threads)
    if args.devices:
        options = devices()
        from capture.loopback import default_label
        label = default_label()
        emit("devices", options=options, default=label if label in options else "")
        return
    if args.source == args.target:
        parser.error("서로 다른 입력 언어와 자막 언어를 선택하세요.")
    if args.gui_session:
        import msvcrt
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
        threading.Thread(target=watch_gui, args=(handle,), daemon=True).start()
    start = time.monotonic()
    engine = Engine(args.model, args.device, args.threads, profile=args.profile)
    if args.benchmark:
        from benchmark import measure
        emit("benchmark", model=args.model, **measure(engine))
    elif args.file:
        ready = time.monotonic()
        caption = engine.caption(args.file, args.source, args.target)
        emit("file", caption=caption, load=round(ready-start, 2), seconds=round(time.monotonic()-ready, 2))
    else:
        listen(engine, json.loads(args.input), args.source, args.target)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        emit("error", message=str(error))
        raise SystemExit(1)
