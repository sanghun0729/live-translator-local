"""Private game replay. Only aggregate metrics are printed. Run from the repository."""
import argparse
import collections
from dataclasses import replace
import json
from pathlib import Path
import random
import sys
import threading
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from engine import Engine, configure
from capture.continuous import LIVE_DEFAULTS, SpeechSegmenter
from capture.voice import SileroVoice
import worker

configure(2)
from faster_whisper.audio import decode_audio


def sample(root, days=("2026-12-08", "2026-12-09", "2026-12-10")):
    rng = random.Random(1211)
    rows = []
    for date in days:
        groups = [[], []]
        for p in sorted((root/date).glob("*/record.json")):
            a = json.loads(p.read_bytes())
            wav = p.with_name("audio.wav")
            if (a.get("source_language"), a.get("target_language"), a.get("input_mode")) == ("en", "ko", "continuous") and wav.exists():
                groups[bool((a.get("result") or {}).get("text"))].append(wav)
        for positive, n in [(1, 32), (0, 8)]:
            if len(groups[positive]) < n:
                raise ValueError(f"{date} 표본이 부족합니다. --days로 날짜 3개를 지정하세요.")
            rows.extend((positive, decode_audio(str(p), sampling_rate=16000)) for p in rng.sample(groups[positive], n))
    return rows


def segments(audio, vad):
    seg = SpeechSegmenter(16000, LIVE_DEFAULTS, voice_detector=vad)
    if vad is not None:
        vad.reset()
    return [clip["samples"] for kind, clip in seg.feed(np.pad(audio, (0, 16000)), 0) if kind == "end"]


def scan(rows, engine):
    detectors = [None, SileroVoice(16000), SileroVoice(16000, .35)]
    counts = collections.Counter()
    for positive, audio in rows:
        clips = [segments(audio, v) for v in detectors]
        baseline = None
        for label, group in zip(("off", "50", "35"), clips):
            k = str(positive) + "_" + label
            captions = sum(bool(engine.caption(clip, "en", "ko")) for clip in group)
            if baseline is None:
                baseline = captions
            counts[k+"_captions"] += captions
            counts[k+"_covered"] += bool(captions)
            counts[k+"_lost_caption"] += bool(baseline and not captions)
            counts[k+"_gained"] += bool(captions and not baseline)
            counts[k+"_clips"] += len(group)
            counts[k+"_empty"] += not group
            counts[k+"_lost"] += bool(clips[0]) and not group
    print("segmentation", dict(counts), flush=True)


def audit(rows, engine):
    counts = collections.Counter()
    real = engine.transcribe
    calls = []

    def counted(*args, **kwargs):
        start = time.perf_counter()
        value = real(*args, **kwargs)
        calls.append(value)
        if len(calls) > 1:
            counts["prefix" if kwargs.get("count_tokens") else "prompt"] += 1
            counts["retry_ms"] += round(1000*(time.perf_counter()-start))
        return value

    def once(*args, **kwargs):
        return calls[0] if not kwargs.get("prompt") and not kwargs.get("count_tokens") else ("", 0)

    for i, (_, audio) in enumerate(rows):
        calls.clear()
        with patch.object(engine, "transcribe", counted):
            result = engine.caption(audio, "en", "ko")
        counts["inputs"] += 1
        counts["captions"] += bool(result)
        counts["calls_"+str(len(calls))] += 1
        if len(calls) > 1:
            with patch.object(engine, "transcribe", once):
                counts["changed"] += result != engine.caption(audio, "en", "ko")
        if (i+1) % 40 == 0:
            print("retry audit", dict(counts), flush=True)


def edges(rows, engine):
    added = collections.Counter()
    changed = 0
    for _, audio in rows:
        padded = np.pad(audio, (0, 16000))

        def clips(settings):
            events = SpeechSegmenter(16000, settings).feed(padded, 0)
            return [value for kind, value in events if kind == "end"]

        baseline = clips(LIVE_DEFAULTS)
        trial = clips(replace(LIVE_DEFAULTS, early_inference=True, edge_recovery=True))
        for original, extended in zip(baseline, trial, strict=True):
            assert original["released_at"] == extended["released_at"]
            assert original["spoken_at"] == extended["spoken_at"]
            a, b = original["samples"], extended["samples"]
            assert a.tobytes() in b.tobytes()
            added[(len(b) - len(a)) // 16] += 1
            if len(a) != len(b):
                changed += engine.caption(a, "en", "ko") != engine.caption(b, "en", "ko")
    print("recordings", len(rows), "added ms", dict(added), "caption changes", changed)


def replay(rows, engine, enabled, settings=LIVE_DEFAULTS):
    # A short fixed pause keeps independent files separate. The worker still runs in real time.
    audio = np.concatenate([np.pad(x, (0, 12800 + (-len(x)) % 320)) for _, x in rows])
    boundaries = np.cumsum([len(x)+12800+(-len(x))%320 for _, x in rows])/16000
    events, errors, covered = [], [], set()
    emitted = []
    processed = 0
    drafts = 0
    recognize = engine.caption

    def counted(*args, **kwargs):
        nonlocal processed
        processed += 1
        return recognize(*args, **kwargs)

    class Seg(SpeechSegmenter):
        def feed(self, samples, captured_at):
            nonlocal drafts
            result = super().feed(samples, captured_at)
            for kind, clip in result:
                if kind == "draft":
                    drafts += 1
                if kind == "end":
                    emitted.append(clip["released_at"])
            return result

    class Replay:
        active = True

        def __init__(self, cb):
            self.cb = cb

        def start(self):
            def play():
                self.start_time = time.monotonic()
                try:
                    for i in range(0, len(audio), 320):
                        time.sleep(max(0, self.start_time+(i+320)/16000-time.monotonic()))
                        self.cb(audio[i:i+320,None], 320, None, "")
                finally:
                    self.active = False
            self.thread = threading.Thread(target=play)
            self.thread.start()

        def close(self):
            self.thread.join()

    stream = Replay(None)
    def open_input(_, cb):
        stream.cb = cb
        return stream, 16000

    def event(kind, **data):
        if kind == "caption":
            events.append(data)
            end = time.monotonic()-data["delay"]-stream.start_time
            covered.add(int(np.searchsorted(boundaries, end)))
        elif kind in ("status", "error") or (kind == "filter_warning" and data["failed"]):
            errors.append(kind)

    engine.translations.clear()
    control = worker.CaptureControl(settings, voice_filter=enabled)
    try:
        with (patch.object(worker, "open_input", open_input),
              patch.object(worker, "emit", event),
              patch.object(worker, "SpeechSegmenter", Seg),
              patch.object(engine, "caption", counted)):
            worker.listen(engine, None, "en", "ko", control)
    except RuntimeError as exc:
        if "입력 장치가 중지" not in str(exc):
            raise
    # The worker drains the queue before reporting the end of this uninterrupted stream.
    assert not errors and events
    dropped = control.dropped
    assert dropped >= events[-1]["dropped"]
    if not settings.early_inference:
        assert dropped == len(emitted) - processed
    print("filter", enabled, "early", settings.early_inference, len(rows), len(audio)/16000, "clips", len(emitted), "captions", len(events),
          "missing", sorted(set(range(len(rows)))-covered), "delay p50/p95", np.percentile([e["delay"] for e in events], [50,95]),
          "dropped", dropped, "inference calls", processed, "drafts", drafts,
          "reused", sum(bool(e.get("early")) for e in events), flush=True)
    return [(e["original"], e["translation"]) for e in events]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("task", choices=["scan", "audit", "live", "early", "edges"])
    parser.add_argument("--days", nargs=3, help="Three recording dates (YYYY-MM-DD)")
    args = parser.parse_args()
    rows = sample(args.folder, args.days) if args.days else sample(args.folder)
    if args.task == "scan":
        scan(rows, Engine("tiny", "cpu", 2, "military", translator="bergamot"))
    else:
        engine = Engine("tiny", "cpu", 2, "military", translator="bergamot")
        engine.caption("assets/sample-en.flac", "en", "ko")
        if args.task == "audit":
            audit(rows, engine)
        elif args.task == "edges":
            edges(rows, engine)
        else:
            subset = [rows[i+j] for i in (0,40,80) for j in range(6)]
            if args.task == "early":
                baseline = replay(subset, engine, False)
                trial = replay(subset, engine, False, replace(LIVE_DEFAULTS, early_inference=True))
                print("identical captions", baseline == trial)
            else:
                for enabled in (False, True):
                    replay(subset, engine, enabled)
