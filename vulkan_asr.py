"""whisper.cpp Windows x64 ABI from Whisper.net.Runtime.Vulkan 1.9.1 (f24588a)."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
import zipfile

from cffi import FFI

from models import model_dir

# win-x64 members of the SHA-256-pinned NuGet archive.
DLLS = {
    "ggml-base-whisper.dll": "0faff6ab28a1e10dfc7319dc92608259d1f68aacb897b8dbff60323dce46bcb8",
    "ggml-cpu-whisper.dll": "98120d5ebb99beb37a319d9de624ffdb61bfe528a9829f9a6a1a55af3dab06c5",
    "ggml-vulkan-whisper.dll": "e325725c18b88bed00443a2ca4ac3d6fdb7587fb055b52c623df3b04e87fb039",
    "ggml-whisper.dll": "4566056b3a710ffdf89c7627aa3ab7a73fb0f78374e14f13198628dcbf27cc2d",
    "whisper.dll": "56fe7c2e626fc0c981e87638d3e8c8bec39de8877636ac885929212b81ddb9ed",
}


def valid_dll(path, expected):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def runtime_directory():
    folder = model_dir("vulkan-runtime")
    with zipfile.ZipFile(folder / "runtime.nupkg") as archive:
        for filename, expected in DLLS.items():
            member = archive.getinfo("build/win-x64/" + filename)
            target = folder / filename
            if target.is_file() and target.stat().st_size == member.file_size and valid_dll(target, expected):
                continue
            fd, tmp = tempfile.mkstemp(dir=folder)
            try:
                with os.fdopen(fd, "wb") as output, archive.open(member) as src:
                    shutil.copyfileobj(src, output)
                if not valid_dll(Path(tmp), expected):
                    raise ValueError(f"{filename} 검증 실패. 모델 관리에서 Vulkan 런타임을 다시 설치하세요.")
                try:
                    os.replace(tmp, target)
                except PermissionError:
                    if not target.is_file() or not valid_dll(target, expected):
                        raise
            finally:
                Path(tmp).unlink(missing_ok=True)
    return folder


# Keep the two by-value argument layouts in sync with the pinned whisper.h.
DECLARATIONS = """
typedef struct {
    bool use_gpu, flash_attn; int gpu_device;
    bool dtw_token_timestamps; int dtw_aheads_preset, dtw_n_top;
    struct { size_t n_heads; const void *heads; } dtw_aheads;
    size_t dtw_mem_size;
} context_params;
typedef struct {
    int strategy, n_threads, n_max_text_ctx, offset_ms, duration_ms;
    bool translate, no_context, no_timestamps, single_segment;
    bool print_special, print_progress, print_realtime, print_timestamps, token_timestamps;
    float thold_pt, thold_ptsum; int max_len; bool split_on_word; int max_tokens;
    bool debug_mode; int audio_ctx; bool tdrz_enable;
    const char *suppress_regex, *initial_prompt; bool carry_initial_prompt;
    const int *prompt_tokens; int prompt_n_tokens; const char *language;
    bool detect_language, suppress_blank, suppress_nst;
    float temperature, max_initial_ts, length_penalty, temperature_inc;
    float entropy_thold, logprob_thold, no_speech_thold;
    struct { int best_of; } greedy;
    struct { int beam_size; float patience; } beam_search;
    void *new_segment_callback, *new_segment_callback_user_data;
    void *progress_callback, *progress_callback_user_data;
    void *encoder_begin_callback, *encoder_begin_callback_user_data;
    void *abort_callback, *abort_callback_user_data;
    void *logits_filter_callback, *logits_filter_callback_user_data;
    const void **grammar_rules; size_t n_grammar_rules, i_start_rule;
    float grammar_penalty; bool vad; const char *vad_model_path;
    struct { float threshold; int min_speech_duration_ms, min_silence_duration_ms;
             float max_speech_duration_s; int speech_pad_ms; float samples_overlap; } vad_params;
} full_params;
size_t ggml_backend_dev_count(void);
void *ggml_backend_dev_get(size_t);
int ggml_backend_dev_type(void *);
const char *ggml_backend_dev_description(void *);
const char *ggml_backend_dev_name(void *);
context_params whisper_context_default_params(void);
full_params whisper_full_default_params(int);
void *whisper_init_from_file_with_params(const char *, context_params);
void whisper_free(void *);
int whisper_full(void *, full_params, const float *, int);
int whisper_full_n_segments(void *);
int whisper_full_n_tokens(void *, int);
const char *whisper_full_get_segment_text(void *, int);
void whisper_log_set(void (*)(int, const char *, void *), void *);
"""


class RadeonWhisper:
    def __init__(self, size, threads):
        folder = runtime_directory()
        self.directory = os.add_dll_directory(str(folder))
        self.ffi = ffi = FFI()
        ffi.cdef(DECLARATIONS)
        try:
            registry = ffi.dlopen(str(folder / "ggml-whisper.dll"))
            backend = ffi.dlopen(str(folder / "ggml-base-whisper.dll"))
            self.native = lib = ffi.dlopen(str(folder / "whisper.dll"))
        except OSError as exc:
            raise RuntimeError(f"Vulkan 런타임을 열 수 없습니다. AMD 드라이버와 Visual C++ x64 런타임을 확인하세요. {exc}") from exc
        gpu_index = 0
        candidates = []
        for i in range(registry.ggml_backend_dev_count()):
            dev = registry.ggml_backend_dev_get(i)
            kind = backend.ggml_backend_dev_type(dev)
            if kind not in (1, 2):
                continue
            name = ffi.string(backend.ggml_backend_dev_name(dev)).decode()
            desc = ffi.string(backend.ggml_backend_dev_description(dev)).decode(errors="replace")
            if name.startswith("Vulkan") and any(x in desc.lower() for x in ("amd", "radeon")):
                candidates.append((kind, gpu_index, name, desc))
            gpu_index += 1
        if not candidates:
            raise RuntimeError("Vulkan에서 Radeon GPU를 찾지 못했습니다. AMD 그래픽 드라이버를 확인하세요.")
        _, index, name, self.device_name = min(candidates)
        ctx_options = lib.whisper_context_default_params()
        ctx_options.use_gpu = True
        ctx_options.flash_attn = False
        ctx_options.gpu_device = index
        log = []

        @ffi.callback("void(int, const char *, void *)")
        def observe(level, msg, user):
            line = ffi.string(msg)
            if b"backend" in line and len(log) < 80:
                log.append(line)

        lib.whisper_log_set(observe, ffi.NULL)
        path = model_dir("ggml-" + size) / f"ggml-{size}.bin"
        try:
            ctx = lib.whisper_init_from_file_with_params(str(path).encode(), ctx_options)
        finally:
            lib.whisper_log_set(ffi.NULL, ffi.NULL)
        if ctx == ffi.NULL:
            raise RuntimeError("whisper.cpp 모델 로드 실패. 드라이버와 사용 가능한 그래픽 메모리를 확인하세요.")
        self.ctx = ffi.gc(ctx, lib.whisper_free)
        if not any(f"using {name} backend".encode() in line for line in log) or any(b"failed to initialize" in line for line in log):
            raise RuntimeError(f"{self.device_name}에서 GPU 연산을 시작하지 못했습니다.")
        self.params = lib.whisper_full_default_params(0)
        self.params.n_threads = threads
        self.params.no_context = self.params.no_timestamps = True
        self.params.print_progress = self.params.print_timestamps = False
        self.params.temperature_inc = 0
        self.params.greedy.best_of = 1

    def recognize(self, samples, language, *, with_tokens=False, prompt=None):
        import numpy as np
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        if isinstance(samples, (str, os.PathLike)):
            samples = decode_audio(str(samples))
        samples = np.ascontiguousarray(samples, dtype="float32")
        spans = get_speech_timestamps(samples, VadOptions(min_speech_duration_ms=160))
        if not spans:
            return ("", 0) if with_tokens else ""
        data = np.concatenate([samples[s["start"]:s["end"]] for s in spans])
        lang = self.ffi.new("char[]", language.encode())
        params = self.ffi.new("full_params *", self.params)
        params.language = lang
        prompt_text = self.ffi.new("char[]", prompt.encode()) if prompt else self.ffi.NULL
        params.initial_prompt = prompt_text
        code = self.native.whisper_full(self.ctx, params[0], self.ffi.from_buffer("float[]", data), len(data))
        if code:
            raise RuntimeError(f"Radeon 음성 인식 실패 (whisper.cpp {code})")
        segments = range(self.native.whisper_full_n_segments(self.ctx))
        text = " ".join(self.ffi.string(self.native.whisper_full_get_segment_text(self.ctx, i)).decode().strip()
                        for i in segments).strip()
        if with_tokens:
            return text, sum(self.native.whisper_full_n_tokens(self.ctx, i) for i in segments)
        return text
