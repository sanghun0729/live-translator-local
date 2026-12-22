"""Optional CPU-only Pocket runtime. IPC is a private pipe, never a network listener."""

import base64
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import threading

MODELS = {
    "p18": (
        "Pocket 18.2M",
        "english_18m_2026-10",
        "0232b521bda3a94068855bc0d8d8b5c93f9058fbdfb2778678f08dda1009ce76",
        None,
        "english_18m_2026-10/tokenizer.model",
        "d461765ae179566678c93091c5fa6f2984c31bbe990bf1aa62d92c64d91bc3f6",
    ),
}
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def verify(path, digest):
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != digest:
            raise ValueError("선택한 모델과 파일이 일치하지 않습니다.")


def files(folder, key):
    return (
        Path(sys.executable) if (folder / ".public").is_file() else folder / "engine/Scripts/python.exe",
        folder / (key + ".safetensors"),
        folder / (key + Path(MODELS[key][4]).suffix),
    )


def sentence(text):
    text = " ".join(text.split())
    if not re.search("[a-zA-Z]", text) or len(text) > 220 or re.search("[가-힣]", text):
        raise ValueError("영어 문장을 220자 이내로 입력하세요.")
    return text


class Engine:
    """One serialized caller. Cancel, timeout and idle shutdown kill only our child."""

    def __init__(self, folder):
        self.folder = folder
        self.child = self.model = self.timer = None
        self.lock = threading.Lock()

    def stop(self, target=None):
        with self.lock:
            if target and self.child is not target:
                return
            if self.timer:
                self.timer.cancel()
            if self.child and self.child.poll() is None:
                self.child.kill()
            self.child = None

    def _timeout(self, target, seconds):
        if self.timer:
            self.timer.cancel()
        self.timer = threading.Timer(seconds, self.stop, (target,))
        self.timer.daemon = True
        self.timer.start()

    def generate(self, key, raw, text, cancelled):
        chunks = []
        self.stream(key, raw, sentence(text), cancelled, chunks.append)
        return b"".join(chunks)

    def prepare(self, key, raw, cancelled):
        self.stream(key, raw, None, cancelled, None)

    def stream(self, key, raw, text, cancelled, receive):
        if text is not None:
            text = sentence(text)
        if not all(path.is_file() for path in files(self.folder, key)):
            raise ValueError("Pocket 음성 파일을 찾을 수 없습니다. 설치 폴더를 확인하세요.")
        if self.model != key:
            self.stop()
        with self.lock:
            if cancelled.is_set():
                raise InterruptedError
            p = self.child
            if p is None or p.poll() is not None:
                env = dict(
                    os.environ,
                    HF_HUB_OFFLINE="1",
                    TRANSFORMERS_OFFLINE="1",
                    CUDA_VISIBLE_DEVICES="-1",
                    HF_HUB_DISABLE_TELEMETRY="1",
                    HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
                    DO_NOT_TRACK="1",
                    OPENBLAS_NUM_THREADS="1",
                    OMP_NUM_THREADS="4",
                    TOKENIZERS_PARALLELISM="false",
                )
                python = files(self.folder, key)[0]
                isolation = ["-S"] if (self.folder / ".public").is_file() else []
                p = subprocess.Popen(
                    [python, "-I", *isolation, "-B", Path(__file__).resolve(), key],
                    env=env,
                    cwd=self.folder,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=FLAGS,
                )
                self.child, self.model = p, key
            self._timeout(p, 90)
        try:
            digest = hashlib.sha256(raw).digest()
            prompt = "" if getattr(p, "reference", None) == digest else base64.b64encode(raw).decode("ascii")
            data = json.dumps([text, prompt]).encode()
            p.stdin.write(data + b"\n")
            p.stdin.flush()
            size = 0
            while True:
                line = p.stdout.readline(2_000_000)
                if not line or cancelled.is_set():
                    raise InterruptedError
                if line.strip() == b".":
                    break
                block = base64.b64decode(line.strip(), validate=True)
                size += len(block)
                if not block or len(block) % 2 or size > 1440000 or receive is None:
                    raise RuntimeError
                receive(block)
            if text is not None and size < 4800:
                raise RuntimeError
            p.reference = digest
            with self.lock:
                if self.child is p:
                    self._timeout(p, 300)
        except Exception:
            self.stop(p)
            raise RuntimeError("합성 실패 · 엔진과 참조 음성을 확인하세요.") from None


def worker(key):
    output = sys.stdout.buffer
    sys.stdout = sys.stderr
    folder = Path.cwd()
    _, weight, tokenizer = files(folder, key)
    _, lang, expected, _, _, token_hash = MODELS[key]
    verify(weight, expected)
    verify(tokenizer, token_hash)
    if (folder / ".public").is_file():
        sys.path.insert(0, str(folder / "lib"))
    import numpy as np
    import torch
    import pocket_tts

    torch.set_num_threads(4)
    torch.set_num_interop_threads(1)
    config = Path(pocket_tts.__file__).parent / "config" / (lang + ".yaml")
    yaml = config.read_text("utf8")
    for name, path in [("weights_path", weight), ("    tokenizer_path", tokenizer)]:
        yaml, changes = re.subn(
            "^" + name + ": .*$", lambda _: name + ": " + json.dumps(path.as_posix()), yaml, flags=re.M
        )
        if changes != 1:
            raise RuntimeError
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / config.name
        local.write_text(yaml, encoding="utf8")
        model = pocket_tts.TTSModel.load_model(config=local)
    if not model.has_voice_cloning or str(model.device) != "cpu" or model.sample_rate != 24000:
        raise RuntimeError
    state = None
    for line in sys.stdin.buffer:
        text, encoded = json.loads(line)
        random.seed(1201)
        np.random.seed(1201)
        torch.manual_seed(1201)
        with torch.no_grad():
            if encoded:
                x = (
                    np.frombuffer(base64.b64decode(encoded, validate=True), dtype="<i2").astype("float32")
                    / 32768
                )
                state = model.get_state_for_audio_prompt(torch.from_numpy(x).reshape(1, -1))
                del x
                # Encoding consumes RNG. Reuse its post-encoding state for identical
                # synthesis whether the reference was encoded here or at warm-up.
                rng = torch.get_rng_state(), np.random.get_state(), random.getstate()
            if state is None:
                raise RuntimeError
            torch.set_rng_state(rng[0])
            np.random.set_state(rng[1])
            random.setstate(rng[2])
            size = peak = 0
            # Warm both synthesis and decoding without sending any sound.
            prompt = sentence(text) if text is not None else "Ready."
            for part in model.generate_audio_stream(state, prompt, copy_state=True):
                size += part.numel()
                if size > 30 * 24000:
                    raise RuntimeError
                y = part.cpu().numpy().reshape(-1)
                if not len(y):
                    continue
                if not np.isfinite(y).all():
                    raise RuntimeError
                peak = max(peak, float(np.max(np.abs(y))))
                if text is not None:
                    result = np.rint(np.clip(y, -1, 1) * 32767).astype("<i2").tobytes()
                    output.write(base64.b64encode(result) + b"\n")
                    output.flush()
                    del result
            if peak < 0.005:
                raise RuntimeError
        output.write(b".\n")
        output.flush()
        del line, text, encoded, prompt, part, y


if __name__ == "__main__":
    worker(sys.argv[1])
