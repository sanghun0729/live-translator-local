"""Local Korean radio translation using the upstream llama.cpp and Whisper packages."""

import http.client
import json
import os
import re
import secrets
import subprocess
import sys
import time
from collections import Counter

import caption_rules
from .voice_engine import FLAGS, sentence

TERMS = {
    "분대장": "squad leader",
    "분대": "squad",
    "분대원": "squad member",
    "집결지": "rally point",
    "거점": "objective",
    "장갑차": "APC",
    "전차": "tank",
    "보급차": "logi truck",
    "엄호": "cover",
    "의무병": "medic",
    "아군": "friendlies",
    "교전": "engage",
    "측면": "flank",
    "정면": "front",
    "철수": "withdraw",
}


def prompt(source):
    terms = [f"{k} translates to {v}" for k, v in TERMS.items() if k in source]
    if hint := caption_rules.rules.speaking_terms.hints(source):
        terms.append(hint)
    for n in re.findall(r"(\d+)\s*분대(?!장|원)", source):
        terms.append(f"{n}분대 translates to Squad {n}")
    prefix = "Reference the following translations:\n" + "\n".join(terms) + "\n" if terms else ""
    return (
        prefix
        + "Translate the following text into English. Note that you should only output the translated result without any additional explanation:\n\n"
        + source
    )


def review(source, text):
    warnings = []
    try:
        sentence(text)
    except ValueError:
        warnings.append("영문과 길이 확인 필요")
    if Counter(re.findall(r"\d+", source)) != Counter(re.findall(r"\d+", text)):
        warnings.append("숫자 확인 필요")
    negative = re.search(r"않|없|말아|말고|마세|마라|하지\s*마|금지|아니|(?:^|\s)(?:안|못)\s", source)
    if bool(negative) != bool(
        re.search(r"\b(no|not|never|without|cannot|negative|avoid)\b|n['’]t\b", text, re.IGNORECASE)
    ):
        warnings.append("부정 표현 확인 필요")
    for ko, en in (
        ("좌측|왼쪽", "left"),
        ("우측|오른쪽", "right"),
        ("정면", "front|head.on"),
        ("분대", "squad"),
    ):
        if re.search(ko, source) and not re.search(en, text, re.IGNORECASE):
            warnings.append("방향 또는 분대 확인 필요")
            break
    return warnings


class Translator:
    def __init__(self, model, exe, port, gpu):
        self.key = secrets.token_hex(32)
        self.port = port
        self.child = subprocess.Popen(
            [
                exe,
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--no-webui",
                "-m",
                model,
                "-t",
                "3",
                "-ngl",
                "999" if gpu else "0",
                "-c",
                "1536",
                "-np",
                "1",
                "--jinja",
            ],
            cwd=exe.parent,
            creationflags=FLAGS,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={
                **{k: v for k, v in os.environ.items() if not k.startswith(("LLAMA_ARG_", "LLAMA_API_"))},
                "PATH": sys.base_prefix + os.pathsep + os.environ.get("PATH", ""),
                "LLAMA_API_KEY": self.key,
            },
        )
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and self.child.poll() is None:
                try:
                    if self.request("/health", timeout=2).get("status") == "ok":
                        return
                except (OSError, http.client.HTTPException, ValueError):
                    pass
                time.sleep(0.2)
            raise RuntimeError("Hy-MT3 시작 실패 · 무전 번역을 복구하고 메모리를 확인하세요.")
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait()

    def request(self, path, data=None, timeout=90):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(
                "GET" if data is None else "POST",
                path,
                None if data is None else json.dumps(data).encode(),
                {"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
            )
            reply = conn.getresponse()
            if reply.status != 200:
                raise ValueError("로컬 번역 응답 오류 · 입력 길이와 실행 상태를 확인하세요.")
            return json.loads(reply.read(256 * 1024))
        finally:
            conn.close()

    def translate(self, source):
        item = caption_rules.prepare(source, "ko", "en", squad=True)
        if item.direct_translation:
            text = item.direct_translation
            return source, text, review(source, text)
        # Hy-MT expects Korean with a glossary. Only NLLB needs model_text.
        data = {
            "messages": [{"role": "user", "content": prompt(source)}],
            "temperature": 0,
            "max_tokens": 224,
        }
        item = self.request("/v1/chat/completions", data)["choices"][0]
        text = item["message"]["content"].strip()
        if not text or item.get("finish_reason") != "stop":
            raise ValueError("번역이 완결되지 않았습니다. 문장을 나눠 주세요.")
        output = caption_rules.finish(source, text, "ko", "en", squad=True)
        warnings = dict.fromkeys([*review(source, output.text), *output.warnings])
        return source, output.text, list(warnings)


class Recognizer:
    def __init__(self, folder, device):
        import ctranslate2
        from faster_whisper import WhisperModel

        from engine import compute_type

        precision = compute_type(device, ctranslate2.get_supported_compute_types(device))
        self.device = device + "/" + precision
        self.model = WhisperModel(
            str(folder), device=device, compute_type=precision, cpu_threads=2, local_files_only=True
        )

    def hear(self, audio):
        segments, _ = self.model.transcribe(
            audio, language="ko", beam_size=1, vad_filter=True, condition_on_previous_text=False
        )
        parts = list(segments)
        text = " ".join(s.text.strip() for s in parts).strip()
        if not text or len(text) > 400:
            raise ValueError("한국어 말소리와 녹음 길이를 확인하세요.")
        uncertain = any(
            s.no_speech_prob > 0.6 or s.avg_logprob < -1 or s.compression_ratio > 2.4 for s in parts
        )
        return text, uncertain
