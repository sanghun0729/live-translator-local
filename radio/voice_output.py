"""Local radio output. No default device, PTT automation, file or network output."""

import queue
import threading
import time

import numpy as np

from .voice_profile import RATE, SPEEDS, resample, samples


def endpoint(device):
    if not isinstance(device, dict) or not device.get("name") or not device.get("hostapi"):
        raise ValueError("설정에서 음성 출력 장치를 선택하세요.")
    return device["name"], device["hostapi"]


def resolve(sd, device):
    identity = endpoint(device)
    if identity[1] != "Windows WASAPI":
        raise ValueError("WASAPI 출력 장치를 선택하세요.")
    matches = [
        i
        for i, d in enumerate(sd.query_devices())
        if d["max_output_channels"] and (d["name"], sd.query_hostapis(d["hostapi"])["name"]) == identity
    ]
    if len(matches) != 1:
        raise ValueError("TTS 출력 연결 또는 중복 장치를 확인하세요.")
    return matches[0]


def tempo(blocks, speed):
    """WSOLA with lookahead across packet boundaries; never reset the pitch per packet."""
    if speed not in SPEEDS:
        raise ValueError("잘못된 재생 속도")
    if speed == 100:
        yield from blocks
        return
    hop, search = 480, 168
    fade = np.arange(hop, dtype="float32") / hop
    x = np.zeros(30 * RATE + hop * 3, dtype="float32")
    total = i = 0
    tail = None
    from itertools import chain

    for block in chain(blocks, (None,)):
        if block is not None:
            x[total : total + len(block)] = block
            total += len(block)
        length = round(total * 100 / speed)
        while i < length and (block is None or round(i * speed / 100) + 2 * hop + search <= total):
            if not i:
                yield x[:hop]
                tail = x[hop : 2 * hop].copy()
            else:
                start = round(i * speed / 100) - search
                region = x[start : start + 2 * search + hop]
                dot = np.correlate(region, tail, "valid")
                sums = np.cumsum(np.r_[0.0, region * region], dtype="float64")
                shift = np.argmax(dot / np.sqrt(sums[hop:] - sums[:-hop] + 1e-9))
                pos = start + shift
                yield (tail + fade * (x[pos : pos + hop] - tail))[: length - i]
                tail = x[pos + hop : pos + 2 * hop]
            i += hop


def packets(blocks, rate):
    """Resample with 10 ms of context on each side, including for 44.1 kHz."""
    before = np.zeros(240, dtype="float32")
    pending = np.empty(0, dtype="float32")
    for x in blocks:
        pending = np.concatenate((pending, x))
        count = (len(pending) - 240) // 480 * 480
        if count >= 960:
            y = resample(np.concatenate((before, pending[: count + 240])), RATE, rate)
            yield y[rate // 100 : rate // 100 + count * rate // RATE]
            before = pending[count - 240 : count]
            pending = pending[count:]
    if len(pending):
        yield resample(np.concatenate((before, pending)), RATE, rate)[rate // 100 :]


def broadcast(sd, runner, raw, text, speed, device, stop, current, started, *, clock=time.monotonic):
    """Separate producer from blocking PortAudio writes. Fail closed on stale requests."""
    index = resolve(sd, device)
    info = sd.query_devices(index, "output")
    rate, channels = int(info["default_samplerate"]), min(2, int(info["max_output_channels"]))
    options = dict(device=index, channels=channels, samplerate=rate, dtype="float32", latency="low")
    if device["hostapi"] == "Windows WASAPI":
        options["extra_settings"] = sd.WasapiSettings(exclusive=False, auto_convert=True)
    incoming = queue.SimpleQueue()
    deadline = clock() + 15
    playing = False

    def check():
        if stop.is_set() or not current() or (not playing and clock() > deadline):
            raise InterruptedError

    def produce():
        try:
            runner.stream("p18", raw, text, stop, incoming.put)
        except Exception:
            incoming.put(False)
        finally:
            incoming.put(None)

    def blocks():
        while True:
            check()
            try:
                chunk = incoming.get(timeout=0.05)
            except queue.Empty:
                continue
            if chunk is None:
                return
            if chunk is False:
                raise RuntimeError("합성 중단")
            yield samples(chunk)

    check()
    thread = threading.Thread(target=produce, daemon=True)
    thread.start()
    stream = None
    try:
        buffer = []
        count = 0
        converted = packets(tempo(blocks(), speed), rate)
        for block in converted:
            buffer.append(block)
            count += len(block)
            if count >= rate * 0.24:
                break
        if not buffer:
            raise RuntimeError("빈 합성")
        check()
        if resolve(sd, device) != index:
            raise InterruptedError
        stream = sd.OutputStream(**options)
        check()
        stream.start()
        from itertools import chain

        for block in chain(buffer, converted):
            check()
            for i in range(0, len(block), rate // 25):
                check()
                if resolve(sd, device) != index:
                    raise InterruptedError
                data = np.repeat(block[i : i + rate // 25, None], channels, axis=1)
                underflow = stream.write(data)
                if not playing:
                    playing = True
                    started()
                elif underflow:
                    raise RuntimeError("송출 버퍼 부족")
        check()
        stream.stop()
        check()
    except Exception:
        stop.set()
        if stream is not None:
            stream.abort()
        raise
    finally:
        if stream is not None:
            stream.close()
        if thread.is_alive():
            if stop.is_set():
                runner.stop()
            thread.join(timeout=1)
