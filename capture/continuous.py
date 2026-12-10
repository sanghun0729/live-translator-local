"""음성 감지로 발화 구간을 나눈다. 장치·네트워크·Tk 호출은 하지 않는다."""
import math
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class ContinuousSettings:
    threshold: float = 0.012
    silence_seconds: float = 0.8
    start_seconds: float = 0.06
    min_speech_seconds: float = 0.25
    pre_roll_seconds: float = 0.2
    tail_seconds: float = 0.12
    max_seconds: float = 20.0
    early_caption_split: bool = False

    def __post_init__(self):
        if not math.isfinite(self.threshold) or not 0.002 <= self.threshold <= 0.2:
            raise ValueError("연속 모드 시작 음량은 0.002~0.2 범위여야 합니다.")
        if not math.isfinite(self.silence_seconds) or not 0.3 <= self.silence_seconds <= 2.5:
            raise ValueError("연속 모드 종료 대기는 0.3~2.5초 범위여야 합니다.")

    @classmethod
    def from_config(cls, config):
        enabled = config.get("continuous_early_captions", True)
        if not isinstance(enabled, bool):
            raise ValueError("긴 영어 발화 먼저 표시는 true/false 값이어야 합니다.")
        return cls(float(config.get("continuous_threshold", 0.012)),
                   float(config.get("continuous_silence_seconds", 0.8)),
                   early_caption_split=enabled and (config.get("source_language"), config.get("target_language")) == ("en", "ko"))


# Live desktop defaults, including the shorter game-caption latency.
LIVE_DEFAULTS = ContinuousSettings(silence_seconds=0.5, max_seconds=8)


def live_settings(threshold, silence):
    return ContinuousSettings(threshold=threshold, silence_seconds=silence, max_seconds=LIVE_DEFAULTS.max_seconds)


def saved_detection(prefs):
    try:
        return live_settings(prefs.get("voice_threshold", LIVE_DEFAULTS.threshold),
                             prefs.get("voice_silence", LIVE_DEFAULTS.silence_seconds))
    except (TypeError, ValueError, OverflowError):
        return LIVE_DEFAULTS


class SpeechSegmenter:
    FRAME_SECONDS = 0.02

    def __init__(self, rate, settings=None, voice_detector=None):
        import numpy as np
        self.np, self.rate = np, int(rate)
        self.settings = settings or ContinuousSettings()
        self.voice_detector = voice_detector
        self.frame_size = max(1, round(self.rate * self.FRAME_SECONDS))
        self.frame_seconds = self.frame_size / self.rate
        self.reset()

    def reset(self, require_quiet=False):
        self.pending = self.np.empty(0, dtype=self.np.float32)
        self.pre_roll = deque(maxlen=max(1, math.ceil(self.settings.pre_roll_seconds / self.frame_seconds)))
        self.chunks = []
        self.caption_boundary = None
        self.active, self.waiting_quiet = False, require_quiet
        self.high_frames = self.quiet_frames = self.voice_frames = self.frames = self.below_start_frames = 0
        self.last_voice_frame, self.last_voice_at, self.level = 0, 0.0, 0.0
        if self.voice_detector is not None:
            self.voice_detector.reset()

    def feed(self, samples, captured_at):
        data = self.np.concatenate((self.pending, self.np.asarray(samples, dtype=self.np.float32).reshape(-1)))
        events = []
        count = len(data) // self.frame_size
        for index in range(count):
            frame = data[index * self.frame_size:(index + 1) * self.frame_size]
            ended_at = captured_at - (len(data) - (index + 1) * self.frame_size) / self.rate
            if not self.np.isfinite(frame).all():
                self.reset(require_quiet=True)
                events.append(("reject", "마이크에 잘못된 샘플이 들어와 발화를 폐기했습니다."))
                continue
            self.level = float(self.np.sqrt(self.np.mean(frame * frame)))
            speech_detected = self.voice_detector.is_speech(frame) if self.voice_detector is not None else None
            voice = self.level >= self.settings.threshold
            if speech_detected is not None:
                voice = voice and speech_detected
            quiet = not voice if speech_detected is not None else self.level < self.settings.threshold * 0.5
            if self.waiting_quiet:
                self.quiet_frames = self.quiet_frames + 1 if quiet else 0
                if self.quiet_frames * self.frame_seconds >= self.settings.silence_seconds - 1e-9:
                    self.waiting_quiet, self.quiet_frames = False, 0
                continue
            if not self.active:
                self.pre_roll.append(frame.copy())
                self.high_frames = self.high_frames + 1 if voice else 0
                if self.high_frames * self.frame_seconds < self.settings.start_seconds - 1e-9:
                    continue
                self.active = True
                self.chunks = list(self.pre_roll)
                self.pre_roll.clear()
                self.frames, self.voice_frames = len(self.chunks), self.high_frames
                self.last_voice_frame, self.last_voice_at = self.frames, ended_at
                self.speech_started_at = ended_at - self.high_frames * self.frame_seconds
                events.append(("start", None))
                continue
            duration = self.frames * self.frame_seconds
            pause = self.quiet_frames * self.frame_seconds
            near_limit = duration >= self.settings.max_seconds * 0.8 and pause >= 0.12
            at_limit = (self.frames + 1) * self.frame_seconds > self.settings.max_seconds + 1e-9
            if at_limit and not voice and speech_detected is None:
                # A steady sound between the start and stop levels cannot start a new utterance.
                if self.voice_frames * self.frame_seconds >= self.settings.min_speech_seconds - 1e-9:
                    events.append(("end", self._segment("limit")))
                self.reset()
                continue
            if not quiet and (near_limit or at_limit):
                events.append(("end", self._segment("pause" if near_limit else "limit")))
                self.caption_boundary = None
                self.chunks = []
                self.frames = self.voice_frames = self.quiet_frames = 0
                self.below_start_frames = 0
                self.speech_started_at = ended_at - self.frame_seconds
                events.append(("start", None))
            elif (self.settings.early_caption_split and self.caption_boundary is None and voice
                  and duration >= 6 and pause >= 0.48):
                # Retain the soft onset on the right. Confirm enough following speech before cutting.
                cut = self.frames - min(self.quiet_frames, round(self.settings.pre_roll_seconds / self.frame_seconds))
                self.caption_boundary = cut, self.voice_frames, self.last_voice_at, ended_at - self.frame_seconds
            self.chunks.append(frame.copy())
            self.frames += 1
            if quiet:
                self.quiet_frames += 1
            else:
                self.quiet_frames = 0
            self.below_start_frames = 0 if voice else self.below_start_frames + 1
            if voice:
                self.voice_frames += 1
                self.last_voice_frame, self.last_voice_at = self.frames, ended_at
            if self.caption_boundary is not None:
                cut, previous_voices, released, resumed = self.caption_boundary
                if (self.voice_frames - previous_voices) * self.frame_seconds >= 0.60:
                    events.append(("end", {"samples": self.np.concatenate(self.chunks[:cut]),
                                          "released_at": released, "spoken_at": self.speech_started_at, "split": "pause"}))
                    self.chunks = self.chunks[cut:]
                    self.frames -= cut
                    self.last_voice_frame -= cut
                    self.voice_frames -= previous_voices
                    self.speech_started_at = resumed
                    self.caption_boundary = None
                    events.append(("start", None))
            if self.below_start_frames * self.frame_seconds >= self.settings.silence_seconds - 1e-9:
                if self.voice_frames * self.frame_seconds >= self.settings.min_speech_seconds - 1e-9:
                    events.append(("end", self._segment()))
                else:
                    events.append(("reject", "짧은 소리여서 자동 번역하지 않았습니다. 다시 말하세요."))
                self.reset()
        self.pending = data[count * self.frame_size:].copy()
        return events

    def _segment(self, split=None):
        length = min(round(self.rate * self.settings.max_seconds),
                     self.last_voice_frame * self.frame_size + round(self.rate * self.settings.tail_seconds))
        return {"samples": self.np.concatenate(self.chunks)[:length], "released_at": self.last_voice_at,
                "spoken_at": self.speech_started_at, "split": split}


def filter_key(profile):
    return "military_voice_filter" if profile == "military" else "voice_filter"


def filter_enabled(profile, prefs):
    value = prefs.get(filter_key(profile))
    return value if isinstance(value, bool) else profile != "military"
