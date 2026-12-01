"""Offline speech recognition and translation on one explicitly selected device."""
import os
import sys
from pathlib import Path

from models import installed, model_dir, requirements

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
        raise RuntimeError("CUDA 12/cuDNN 9 로드 실패. INSTALL-GPU.cmd 실행 후 NVIDIA 드라이버를 확인하세요.") from exc
    return handles


class Engine:
    def __init__(self, model, device, threads):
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

    def caption(self, samples, source, target):
        if self.radeon:
            original = self.asr.recognize(samples, source)
        else:
            segments, _ = self.asr.transcribe(samples, language=source, beam_size=1, best_of=1,
                                              temperature=0, condition_on_previous_text=False,
                                              without_timestamps=True, vad_filter=True,
                                              vad_parameters={"min_speech_duration_ms": 160})
            original = " ".join(seg.text.strip() for seg in segments).strip()
        if not original:
            return None
        source_code = LANGUAGES[source][1]
        target_code = LANGUAGES[target][1]
        tokens = [source_code, *self.tokenizer.encode(original, out_type=str), "</s>"]
        translated = self.mt.translate_batch([tokens], target_prefix=[[target_code]], beam_size=1,
                                             max_decoding_length=192, return_end_token=True)
        result = translated[0].hypotheses[0]
        if len(result) < 3 or result[0] != target_code or result[-1] != "</s>":
            return original, "번역이 완결되지 않았습니다."
        return original, self.tokenizer.decode(result[1:-1]).strip()
