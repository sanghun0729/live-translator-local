"""Persistent, offline English TinyASR with an optional verified Windows CPU library."""

import base64
import ctypes as ct
import gzip
import json
import os
import weakref

import models
from bergamot import node_executable
from local_process import LocalProcess
from models import CATALOG, ROOT, TINYASR, model_dir, needed


def checked(key):
    if needed(key, verify=True):
        raise ValueError(f"{key} 파일 검증 실패. 모델 관리에서 다시 다운로드하세요.")
    return model_dir(key) / next(iter(CATALOG[key]["files"]))


def game_hint(map_name, map_mode):
    return ", ".join(
        filter(
            None,
            (
                (
                    "Squad, squad leader, rally point, HAB, FOB, radio, logi, BTR, BMP, APC, "
                    "tank, infantry, medic, enemy, friendlies, objective, capture, capping, respawn"
                ),
                map_name,
                map_mode,
            ),
        )
    )


def pcm_data(samples, source):
    import numpy as np

    if source != "en":
        raise ValueError("TinyASR은 영어 입력만 지원합니다.")
    pcm = np.ascontiguousarray(samples, dtype="<f4")
    if pcm.ndim != 1 or not np.isfinite(pcm).all():
        raise ValueError("16 kHz 모노 음성을 확인하세요.")
    return pcm


def load(model, threads, hint=""):
    if model not in TINYASR:
        raise ValueError("TinyASR 모델을 확인하세요.")
    dll = models.tinyasr_native()
    if dll:
        return Native(dll, model, threads, hint)
    return TinyASR(model, hint)


class TinyASR(LocalProcess):
    backend = "WASM"

    def __init__(self, model, hint=""):
        if model not in TINYASR:
            raise ValueError("TinyASR 모델을 확인하세요.")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("NODE_")}
        self.start(
            [
                node_executable(),
                ROOT / "assets/tinyasr.cjs",
                checked("tinyasr-wasm").parent,
                checked(model),
                checked("tinyasr-vad"),
                hint,
            ],
            env,
            model,
        )

    def recognize(self, samples, source):
        pcm = pcm_data(samples, source)
        if not pcm.size:
            return "", 0
        try:
            self.proc.stdin.write(base64.b64encode(pcm).decode("ascii") + "\n")
            self.proc.stdin.flush()
        except OSError as exc:
            raise RuntimeError("TinyASR 연결이 종료되었습니다. 자막을 다시 시작하세요.") from exc
        text = self._reply(60).get("text")
        if not isinstance(text, str):
            raise RuntimeError("TinyASR 인식 결과를 읽을 수 없습니다.")  # noqa: TRY004 (worker protocol)
        return text.strip(), 0


class Native:
    """Optional C API. One file decoder per clip, the model stays warm."""

    backend = "네이티브"

    def __init__(self, dll, model, threads, hint):
        api = self.api = ct.CDLL(str(dll))
        ptr, size, text, uint = ct.c_void_p, ct.c_size_t, ct.c_char_p, ct.c_uint32

        def bind(func, result, *args):
            func.argtypes = args
            func.restype = result

        bind(api.tinyasr_load, ptr, text, size, text, size, text, size)
        bind(api.tinyasr_free, None, ptr)
        bind(api.tinyasr_set_threads, None, ptr, uint)
        bind(api.tinyasr_file_new, ptr, ptr, text, uint, text, size)
        bind(api.tinyasr_file_set_context, None, ptr, text, text, text, ct.c_float)
        bind(api.tinyasr_file_push, None, ptr, ptr, size)
        bind(api.tinyasr_file_next, text, ptr)
        bind(api.tinyasr_file_finish, None, ptr)
        bind(api.tinyasr_file_free, None, ptr)
        self.hint = hint.encode("utf8")
        weights = gzip.decompress(checked(model).read_bytes())
        vad = gzip.decompress(checked("tinyasr-vad").read_bytes())
        err = ct.create_string_buffer(512)
        self.model = api.tinyasr_load(weights, len(weights), vad, len(vad), err, len(err))
        if not self.model:
            raise ValueError("TinyASR 모델을 열지 못했습니다. " + err.value.decode(errors="replace"))
        self.close = weakref.finalize(self, api.tinyasr_free, self.model)
        api.tinyasr_set_threads(self.model, threads)

    def recognize(self, samples, source):
        pcm = pcm_data(samples, source)
        if not pcm.size:
            return "", 0
        if not self.close.alive:
            raise RuntimeError("TinyASR이 종료되었습니다.")
        api = self.api
        err = ct.create_string_buffer(512)
        clip = api.tinyasr_file_new(self.model, b"en", 4, err, len(err))
        if not clip:
            raise ValueError("TinyASR 인식 시작 실패. " + err.value.decode(errors="replace"))
        parts = []

        def drain():
            while data := api.tinyasr_file_next(clip):
                parts.extend(item["text"] for item in json.loads(data))

        try:
            if self.hint:
                api.tinyasr_file_set_context(clip, None, self.hint, None, 1.5)
            api.tinyasr_file_push(clip, pcm.ctypes.data, pcm.size)
            drain()
            api.tinyasr_file_finish(clip)
            drain()
            return " ".join(parts).strip(), 0
        finally:
            api.tinyasr_file_free(clip)
