"""Optional Cohere Transcribe 2.0. Keep Transformers and its Hub client out of Whisper."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import zipfile

from local_process import LocalProcess
from models import CATALOG, model_dir


def cache_dir(key):
    return Path(os.environ["LOCALAPPDATA"]) / "LiveTranslatorLocal" / "asr" / CATALOG[key]["revision"]


def runtime(key):
    """Publish only complete, hash-checked wheel sets in the user's private cache."""
    spec = CATALOG[key]
    dest = cache_dir(key)
    root = dest.parent
    root.mkdir(parents=True, exist_ok=True)
    if (dest / ".ready").is_file():
        return dest
    if shutil.disk_usage(root).free < spec["unpacked"]:
        raise OSError("Windows 사용자 폴더에 Cohere 실행 파일을 풀 공간이 부족합니다.")
    temp = Path(tempfile.mkdtemp(dir=root))
    try:
        for name, entry in spec["files"].items():
            with (model_dir(key) / name).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != entry["digest"]:
                    raise ValueError("Cohere 실행 파일 검증 실패. 모델 관리에서 다시 다운로드하세요.")
                f.seek(0)
                with zipfile.ZipFile(f) as archive:
                    archive.extractall(temp)
        (temp / ".ready").touch()
        try:
            temp.rename(dest)
        except FileExistsError:
            if not (dest / ".ready").is_file():
                raise
        return dest
    finally:
        if temp.exists():
            shutil.rmtree(temp)


class Cohere(LocalProcess):
    def __init__(self, model, device, threads):
        env = dict(os.environ, HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                   HF_HUB_DISABLE_PROGRESS_BARS="1", TRANSFORMERS_VERBOSITY="error")
        self.start([sys.executable, "-u", str(Path(__file__).resolve()),
                    str(runtime("cohere-" + device)), str(runtime("cohere-lib")),
                    str(model_dir(model).resolve()), device, str(threads), str(os.getpid())], env, "Cohere", 240)

    def recognize(self, samples, source):
        import numpy as np
        audio = np.asarray(samples, dtype="<f4")
        if not audio.size:
            return "", 0
        payload = base64.b64encode(audio.tobytes()).decode("ascii")
        try:
            self.proc.stdin.write(json.dumps([source, payload]) + "\n")
            self.proc.stdin.flush()
        except OSError as exc:
            raise RuntimeError("Cohere 연결 종료. 메모리 여유를 확인하고 자막을 다시 시작하세요.") from exc
        reply = self._reply(180)
        return reply["text"], reply["tokens"]


def emit(**data):
    print(json.dumps(data), flush=True)


def follow_parent(pid):
    # A stopped benchmark or closed overlay can terminate the worker during model loading.
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    parent = kernel.OpenProcess(0x00100000, False, pid)
    if not parent:
        raise ctypes.WinError(ctypes.get_last_error())

    def wait():
        kernel.WaitForSingleObject(parent, 0xFFFFFFFF)
        os._exit(0)

    threading.Thread(target=wait, daemon=True).start()


def serve(torch_dir, libraries, path, device, threads):
    sys.path[:0] = [torch_dir, libraries]
    import numpy as np
    import torch
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq

    torch.set_num_threads(int(threads))
    weights = (Path(path) / "model.safetensors").stat().st_size
    if device == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA 12.8 호환 NVIDIA 드라이버를 확인하세요.")
        if torch.cuda.mem_get_info()[0] < weights + 512 * 2**20:
            raise RuntimeError("Cohere용 VRAM이 부족합니다. 더 작은 모델이나 CPU를 선택하세요.")
    else:
        # Windows commit headroom includes the page file. FP32 needs twice the BF16 weights.
        import ctypes
        from ctypes import wintypes

        class Memory(ctypes.Structure):
            _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
                (name, ctypes.c_ulonglong) for name in
                ("physical", "free", "commit", "available", "virtual", "unused", "extended")]

        memory = Memory(ctypes.sizeof(Memory))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)) and memory.available < 2 * weights:
            raise RuntimeError("Cohere CPU 메모리가 부족합니다. 다른 앱을 닫거나 더 작은 모델을 선택하세요.")
    processor = AutoProcessor.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    dtype = torch.float16 if device == "cuda" else torch.float32
    net = AutoModelForSpeechSeq2Seq.from_pretrained(
        path, local_files_only=True, trust_remote_code=False, use_safetensors=True,
        dtype=dtype).to(device).eval()
    emit(ready=True)
    with torch.inference_mode():
        for line in sys.stdin:
            source, data = json.loads(line)
            audio = np.frombuffer(base64.b64decode(data), dtype="<f4").copy()
            inputs = processor.apply_transcription_request(audio, language=source, transcript_mode="verbatim")
            chunks = inputs.pop("audio_chunk_index", None)
            inputs = {k: v.to(device=device, dtype=dtype if v.is_floating_point() else v.dtype)
                      if torch.is_tensor(v) else v for k, v in inputs.items()}
            ids = net.generate(**inputs, max_new_tokens=256, num_beams=1, do_sample=False).cpu()
            text = processor.decode(ids, skip_special_tokens=True, audio_chunk_index=chunks)[0].strip()
            emit(text=text, tokens=len(processor.tokenizer.encode(text, add_special_tokens=False)))


if __name__ == "__main__":
    try:
        follow_parent(int(sys.argv[-1]))
        serve(*sys.argv[1:-1])
    except Exception as exc:
        emit(error=str(exc)[:500])
        raise SystemExit(1)
