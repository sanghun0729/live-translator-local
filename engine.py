"""Offline speech recognition and translation on one explicitly selected device."""
import os
import sys
from pathlib import Path

from models import installed, model_dir, requirements

PROFILES = {"일반": "general", "밀리터리 게임": "military"}

LANGUAGES = {
    "en": ("영어", "eng_Latn"), "ko": ("한국어", "kor_Hang"),
    "ja": ("일본어", "jpn_Jpan"), "zh": ("중국어(간체)", "zho_Hans"),
}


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


class Engine:
    def __init__(self, model, device, threads, profile="general", map_name=None, map_mode=None):
        self.map_name, self.map_mode = map_name, map_mode
        self.profile = profile
        if profile == "military":
            import caption_rules
            self.rules = caption_rules
        configure(threads)
        for key in requirements(device, [model]):
            if not installed(key):
                raise ValueError(f"{key} 모델 파일이 필요합니다. 모델 설치를 실행하세요.")
        self.dll_handles = gpu_libraries() if device == "cuda" and sys.platform == "win32" else []
        import ctranslate2
        import sentencepiece
        from faster_whisper import WhisperModel

        mt_device = "cpu" if device == "vulkan" else device
        precision = "int8" if mt_device == "cpu" else "int8_float16"
        if precision not in ctranslate2.get_supported_compute_types(mt_device):
            raise RuntimeError(f"선택 장치에서 {precision} 연산을 지원하지 않습니다. CPU를 선택하거나 드라이버를 확인하세요.")
        self.radeon = device == "vulkan"
        if self.radeon:
            from vulkan_asr import RadeonWhisper
            self.asr = RadeonWhisper(model, threads)
            self.device_name = self.asr.device_name
        else:
            self.asr = WhisperModel(str(model_dir(model)), device=device, compute_type=precision,
                                    cpu_threads=threads, num_workers=1, local_files_only=True)
            self.device_name = device.upper()
        path = model_dir("nllb")
        self.tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(path / "sentencepiece.bpe.model"))
        self.mt = ctranslate2.Translator(str(path), device=mt_device, compute_type=precision,
                                        inter_threads=1, intra_threads=threads)

    def transcribe(self, samples, source, *, count_tokens=False):
        if self.radeon:
            if count_tokens:
                return self.asr.recognize(samples, source, with_tokens=True)
            return self.asr.recognize(samples, source), 0
        segments, _ = self.asr.transcribe(samples, language=source, beam_size=1, best_of=1,
                                          temperature=0, condition_on_previous_text=False,
                                          without_timestamps=True, vad_filter=True,
                                          vad_parameters={"min_speech_duration_ms": 160})
        segments = list(segments)
        original = " ".join(seg.text.strip() for seg in segments).strip()
        return original, sum(len(seg.tokens) for seg in segments) if count_tokens else 0

    def caption(self, samples, source, target):
        self.warnings = ()
        self.partial = False
        game_enko = self.profile == "military" and (source, target) == ("en", "ko")
        if game_enko and isinstance(samples, (str, os.PathLike)):
            from faster_whisper.audio import decode_audio
            samples = decode_audio(str(samples), sampling_rate=16000)
        original, _ = self.transcribe(samples, source)
        if not original:
            return None
        model_text = original
        if self.profile == "military":
            def verify_first_half():
                try:
                    return self.transcribe(samples[:len(samples)//2], source, count_tokens=True)
                except (ValueError, RuntimeError):
                    return None

            item = self.rules.prepare(original, source, target, squad=True,
                                      map_name=self.map_name, mode=self.map_mode,
                                      audio_seconds=len(samples)/16000 if game_enko and samples is not None else 0,
                                      verify_first_half=verify_first_half)
            if item is None:
                return None
            if item.verified_prefix:
                original = item.verified_prefix
                self.partial = True
            if item.direct_translation is not None:
                return original, item.direct_translation
            model_text = item.model_text
        source_code = LANGUAGES[source][1]
        target_code = LANGUAGES[target][1]
        tokens = [source_code, *self.tokenizer.encode(model_text, out_type=str), "</s>"]
        translated = self.mt.translate_batch([tokens], target_prefix=[[target_code]], beam_size=1,
                                             max_decoding_length=192, return_end_token=True)
        result = translated[0].hypotheses[0]
        if len(result) < 3 or result[0] != target_code or result[-1] != "</s>":
            return original, "번역이 완결되지 않았습니다."
        text = self.tokenizer.decode(result[1:-1]).strip()
        if self.profile == "military":
            output = self.rules.finish(model_text, text, source, target, squad=True)
            text, self.warnings = output.text, output.warnings
        return original, text
