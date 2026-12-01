"""Measure the complete offline English-to-Korean pipeline with a fixed speech clip."""
from statistics import median
from time import perf_counter
import re

from models import ROOT, SIZES

REFERENCE = "Can you hear me? We are ready to start the game."
GAME_BUDGET = 0.50


def word_errors(expected, heard):
    row = list(range(len(heard) + 1))
    for word in expected:
        next_row = [row[0] + 1]
        for column, actual in enumerate(heard, start=1):
            next_row.append(min(row[column] + 1, next_row[-1] + 1,
                                row[column-1] + (word != actual)))
        row = next_row
    return row[-1]


def measure(engine):
    from faster_whisper.audio import decode_audio

    samples = decode_audio(str(ROOT / "assets" / "sample-en.flac"))
    duration = len(samples) / 16000
    times, errors = [], []
    expected = re.findall("[a-z]+", REFERENCE.lower())
    for run in range(4):
        start = perf_counter()
        caption = engine.caption(samples, "en", "ko")
        seconds = perf_counter() - start
        if not caption or not caption[1] or caption[1] == "번역이 완결되지 않았습니다.":
            raise ValueError("테스트 문장의 번역을 완성하지 못했습니다.")
        words = re.findall("[a-z]+", caption[0].lower())
        edits = word_errors(expected, words)
        if (edits > len(expected) / 2 or not re.search("[가-힣]", caption[1])
                or "[원문]" in caption[1] or engine.partial):
            raise ValueError("테스트 문장의 영어 원문 또는 한국어 자막을 확인하지 못했습니다.")
        if run:
            times.append(seconds)
            errors.append(edits)
    elapsed = median(times)
    return dict(seconds=elapsed, duration=duration, ratio=elapsed / duration, device=engine.device_name,
                errors=median(errors), words=len(expected))


def recommend(results):
    eligible = [size for size in SIZES if size in results and results[size]["ratio"] <= GAME_BUDGET]
    if eligible:
        measured = [size for size in eligible if "errors" in results[size]]
        if not measured:
            return eligible[-1], "전사 오류 측정값 없음 · 시간 기준을 충족한 가장 큰 모델"
        choice = min(measured, key=lambda size: (results[size]["errors"], results[size]["ratio"]))
        return choice, "음성 길이의 절반 이내에서 영어 오류 최소 · 동률이면 빠른 모델 우선"
    if results:
        fastest = min(results, key=lambda s: results[s]["ratio"])
        if results[fastest]["ratio"] < 1:
            return fastest, "절반 시간 목표를 넘었습니다. 실시간 처리 가능한 가장 빠른 후보"
        return None, f"모든 후보가 음성 길이보다 느립니다. 가장 빠른 후보는 {fastest}입니다."
    return None, "성공한 테스트가 없습니다."
