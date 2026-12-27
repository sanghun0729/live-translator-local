"""Offline speech recognition and translation on one explicitly selected device."""
import os
import re
import sys
from collections import OrderedDict
from pathlib import Path

from models import CUDA_MODES, COHERE, TINYASR, RADEON_EN, installed, model_dir, requirements

PROFILES = {"일반": "general", "밀리터리 게임": "military"}

LANGUAGES = {
    "en": ("영어", "eng_Latn"), "ko": ("한국어", "kor_Hang"),
    "ja": ("일본어", "jpn_Jpan"), "zh": ("중국어(간체)", "zho_Hans"),
}


# Whisper가 무음·잡음에서 자주 지어내는 문장. 인식 결과 전체가 이것뿐일 때만 버린다.
HALLUCINATIONS = {
    "thanks for watching", "thank you for watching", "thank you so much for watching",
    "please subscribe", "subscribe to my channel", "like and subscribe",
    "시청해 주셔서 감사합니다", "시청해주셔서 감사합니다", "구독과 좋아요 부탁드립니다", "구독 좋아요 부탁드립니다",
    "mbc 뉴스 이덕영입니다",
    "ご視聴ありがとうございました", "チャンネル登録お願いします",
    "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目", "字幕由amara.org社区提供", "谢谢观看",
}


def normalized(text):
    return re.sub(r"[\s.,!?。！？、…~\-]+", " ", text.lower()).strip()


_PHRASES = frozenset(map(normalized, HALLUCINATIONS))


def hallucinated(text):
    return normalized(text) in _PHRASES


def reliable(segment):
    """Whisper 원 논문의 무음 판정(무음 확률 높고 신뢰도 낮음)과 반복 출력(압축률) 기준."""
    if getattr(segment, "no_speech_prob", 0.0) > 0.6 and getattr(segment, "avg_logprob", 0.0) < -1.0:
        return False
    return getattr(segment, "compression_ratio", 0.0) <= 2.4


def configure(threads):
    # Set these before native libraries initialize their thread pools.
    for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
        os.environ[name] = str(threads)
    os.environ.update(OMP_WAIT_POLICY="PASSIVE", TOKENIZERS_PARALLELISM="false",
                      HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")


def gpu_libraries():
    import ctypes
    from sysconfig import get_path

    folders = sorted((Path(get_path("purelib")) / "nvidia").glob("*/bin"))
    handles = [os.add_dll_directory(str(folder)) for folder in folders]
    os.environ["PATH"] = os.pathsep.join([*(str(folder) for folder in folders), os.environ["PATH"]])
    try:
        for name in ("cublas64_12.dll", "cudnn64_9.dll"):
            ctypes.WinDLL(name)
    except OSError as exc:
        raise RuntimeError("CUDA 라이브러리를 열 수 없습니다. NVIDIA 구성 요소와 그래픽 드라이버를 확인하세요.") from exc
    return handles


def compute_type(device, supported):
    if device == "cpu":
        if "int8" in supported:
            return "int8"
        raise RuntimeError("현재 CPU에서 번역 엔진의 INT8 연산을 사용할 수 없습니다.")
    # CTranslate2 disables INT8 on SM 12.0 (e.g. RTX 5070).
    for precision in ("int8_float16", "float16"):
        if precision in supported:
            return precision
    raise RuntimeError("NVIDIA GPU에서 INT8/FP16 또는 FP16 연산을 사용할 수 없습니다. "
                       "NVIDIA 드라이버를 확인하거나 CPU를 선택하세요.")


class Engine:
    def __init__(self, model, device, threads, profile="general", map_name=None, map_mode=None, translator="nllb"):
        self.map_name, self.map_mode = map_name, map_mode
        self.profile = profile
        self.model = model
        if profile == "military":
            import caption_rules
            self.rules = caption_rules
        configure(threads)
        for key in requirements(device, [model], translator):
            if not installed(key):
                raise ValueError(f"{key} 모델 파일이 필요합니다. 모델 설치를 실행하세요.")
        asr_device = "cuda" if device in CUDA_MODES else device
        self.dll_handles = gpu_libraries() if asr_device == "cuda" and sys.platform == "win32" else []
        import ctranslate2
        import sentencepiece
        from faster_whisper import WhisperModel

        mt_device = "cuda" if device == "cuda" else "cpu"
        if asr_device == "cuda" and ctranslate2.get_cuda_device_count() == 0:
            raise RuntimeError("CUDA에서 NVIDIA GPU를 찾을 수 없습니다. NVIDIA 드라이버를 확인하세요.")
        precision = compute_type(mt_device, ctranslate2.get_supported_compute_types(mt_device))
        speech_precision = (compute_type("cuda", ctranslate2.get_supported_compute_types("cuda"))
                            if device == "hybrid" and model not in COHERE else precision)
        self.radeon = device == "vulkan"
        if model in TINYASR:
            from tinyasr import load, game_hint
            hint = game_hint(map_name, map_mode) if profile == "military" else ""
            self.asr = load(model, threads, hint)
            self.device_name = f"CPU · {model} {self.asr.backend}"
        elif model in COHERE:
            from cohere_asr import Cohere
            self.asr = Cohere(model, asr_device, threads)
            self.device_name = asr_device.upper() + " · Cohere"
        elif self.radeon:
            from vulkan_asr import RadeonWhisper
            self.asr = RadeonWhisper(model, threads)
            self.device_name = self.asr.device_name
        else:
            self.asr = WhisperModel(str(model_dir(model)), device=asr_device, compute_type=speech_precision,
                                    cpu_threads=threads, num_workers=1, local_files_only=True)
            self.device_name = "CUDA (FP16)" if speech_precision == "float16" else asr_device.upper()
        self.translations = OrderedDict()
        self.bergamot = None
        if translator == "bergamot":
            from bergamot import Bergamot
            self.bergamot = Bergamot()
            self.device_name += " → CPU · Bergamot"
            return
        if device in ("hybrid", "vulkan"):
            self.device_name += " → CPU · NLLB"
        path = model_dir("nllb")
        self.tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(path / "sentencepiece.bpe.model"))
        self.mt = ctranslate2.Translator(str(path), device=mt_device, compute_type=precision,
                                        inter_threads=1, intra_threads=threads)

    def transcribe(self, samples, source, *, count_tokens=False, beam=1, prompt=None):
        if self.model in COHERE + TINYASR:
            original, tokens = self.asr.recognize(samples, source)
            return ("" if hallucinated(original) else original), tokens
        if self.radeon:
            result = self.asr.recognize(samples, source, with_tokens=count_tokens, prompt=prompt)
            original, tokens = result if count_tokens else (result, 0)
            return ("" if hallucinated(original) else original), tokens
        segments, _ = self.asr.transcribe(samples, language=source, beam_size=beam, best_of=1,
                                          initial_prompt=prompt,
                                          temperature=0, condition_on_previous_text=False,
                                          without_timestamps=True, vad_filter=True,
                                          vad_parameters={"min_speech_duration_ms": 160})
        segments = [seg for seg in segments if reliable(seg)]
        original = " ".join(seg.text.strip() for seg in segments).strip()
        if hallucinated(original):
            original = ""
        return original, sum(len(seg.tokens) for seg in segments) if count_tokens else 0

    def caption(self, samples, source, target):
        if self.model == RADEON_EN and source != "en":
            raise ValueError("base.en-q5_1은 영어 음성만 인식합니다.")
        self.warnings = ()
        self.partial = False
        game_enko = self.profile == "military" and (source, target) == ("en", "ko")
        if (game_enko or self.model in COHERE + TINYASR) and isinstance(samples, (str, os.PathLike)):
            from faster_whisper.audio import decode_audio
            samples = decode_audio(str(samples), sampling_rate=16000)
        beam = 3 if game_enko and self.model == "tiny" and not self.radeon else 1
        original, _ = self.transcribe(samples, source, beam=beam)
        if not original:
            return None
        retry_available = self.model not in TINYASR
        model_text = original
        if game_enko:
            import game_phrases
            can_retry = retry_available and self.model not in COHERE and samples is not None
            if can_retry and game_phrases.HEARD_CUT.search(original):
                retry_available = False
                try:
                    retry, _ = self.transcribe(samples, source, beam=beam, prompt=game_phrases.ASR_CONTEXT)
                except (RuntimeError, ValueError):
                    retry = ""
                model_text = game_phrases.confirmed_capture(original, retry)
            elif can_retry and not self.radeon:
                # Only faster-whisper exposes a selectable beam. Share the one
                # retry with the capture prompt and repeated-tail verification.
                check_beam = self.rules.radio_recheck(original, self.map_name, self.map_mode)
                if check_beam and check_beam != beam:
                    retry_available = False
                    try:
                        retry, tokens = self.transcribe(samples, source, beam=check_beam, count_tokens=True)
                    except (RuntimeError, ValueError):
                        retry, tokens = "", 0
                    if retry and 0 < tokens < 128:
                        model_text = self.rules.confirmed_radio(original, retry)
        if self.profile == "military":
            def verify_first_half():
                try:
                    return self.transcribe(samples[:len(samples)//2], source, count_tokens=True, beam=beam)
                except (ValueError, RuntimeError):
                    return None

            item = self.rules.prepare(model_text, source, target, squad=True,
                                      map_name=self.map_name, mode=self.map_mode,
                                      audio_seconds=len(samples)/16000 if game_enko and samples is not None else 0,
                                      verify_first_half=verify_first_half if retry_available else None)
            if item is None:
                return None
            if item.verified_prefix:
                original = item.verified_prefix
                self.partial = True
            if item.direct_translation is not None:
                return original, item.direct_translation
            model_text = item.model_text
        if game_enko:
            parts = game_phrases.parts(model_text)
            lines = [game_phrases.direct_idiom(part, model_text) for part in parts]
            pending = [i for i, line in enumerate(lines) if line is None]
            inputs = [game_phrases.model_english(parts[i]) for i in pending]
            for i, decoded in zip(pending, self.decode_batch(inputs, source, target), strict=True):
                if decoded is None and len(parts) == 1:
                    return original, "번역이 완결되지 않았습니다."
                if decoded is None or game_phrases.unreadable(decoded):
                    self.warnings = ("번역 불명확 · 원문 확인",)
                    lines[i] = "[원문] " + parts[i]
                else:
                    lines[i] = game_phrases.korean_terms(parts[i], decoded)
            text = " ".join(line + "." if i < len(lines)-1 and line[-1] not in ".!?。！？" else line
                            for i, line in enumerate(lines))
            if game_phrases.missing_capture_purpose(model_text, text):
                self.warnings += ("거점 점령을 막는다는 의미 확인",)
        else:
            text, = self.decode_batch([model_text], source, target)
            if text is None:
                return original, "번역이 완결되지 않았습니다."
        if self.profile == "military":
            output = self.rules.finish(model_text, text, source, target, squad=True)
            text = output.text
            self.warnings += output.warnings
        return original, text

    CACHE_SIZE = 512

    def decode_batch(self, texts, source, target):
        """같은 대사가 반복되면 번역 결과를 다시 쓴다(빔 1 디코딩이라 결과가 같다)."""
        if not texts:
            return []
        cache = getattr(self, "translations", None)
        if cache is None:
            return self.translate_batch(texts, source, target)
        keys = [(source, target, text) for text in texts]
        missing = list(dict.fromkeys(key for key in keys if key not in cache))
        resolved = {key: cache[key] for key in keys if key in cache}
        if missing:
            values = self.translate_batch([key[2] for key in missing], source, target)
            resolved.update(zip(missing, values, strict=True))
        for key in keys:
            if resolved[key] is not None:
                cache[key] = resolved[key]
                cache.move_to_end(key)
        while len(cache) > self.CACHE_SIZE:
            cache.popitem(last=False)
        return [resolved[key] for key in keys]

    def translate_batch(self, texts, source, target):
        if getattr(self, "bergamot", None) is not None:
            if (source, target) != ("en", "ko"):
                raise ValueError("Bergamot은 영어→한국어 번역을 지원합니다.")
            return self.bergamot.translate(texts)
        src, tgt = LANGUAGES[source][1], LANGUAGES[target][1]
        inputs = [[src, *self.tokenizer.encode(text, out_type=str), "</s>"] for text in texts]
        outputs = self.mt.translate_batch(inputs, target_prefix=[[tgt] for _ in inputs], beam_size=1,
                                          max_decoding_length=192, return_end_token=True)
        result = []
        for output in outputs:
            tokens = output.hypotheses[0]
            if len(tokens) < 3 or tokens[0] != tgt or tokens[-1] != "</s>":
                result.append(None)
            else:
                result.append(self.tokenizer.decode(tokens[1:-1]).strip())
        return result
