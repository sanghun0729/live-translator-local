"""Compare Korean captions through Whisper + NLLB and Whisper's English speech translation.
Run from any directory with the project's Windows 3.12 virtualenv. No downloads.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
import time
import wave

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
CASES = [
    ("도서관은 금요일 오후 다섯 시에 문을 닫습니다.", ["library closes", "Friday", "5 PM"]),
    ("비가 오지 않으면 내일 아침에 출발합니다.", ["departure tomorrow morning", "if it does not rain"]),
    ("이 분대가 먼저 도착했고 삼 분대는 아직 오지 않았습니다.", ["Squad 2 arrived first", "Squad 3 has not arrived yet"]),
    ("목소리는 들리지만 화면은 보이지 않습니다.", ["can hear the voice", "cannot see the screen"]),
]


def synthesize(directory):
    script = """
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$speech = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $speech.SelectVoice('Microsoft Heami Desktop')
    $cases = ConvertFrom-Json $env:LT_ST_CASES
    for ($i = 0; $i -lt $cases.Count; $i++) {
        $speech.SetOutputToWaveFile((Join-Path $env:LT_ST_AUDIO ($i.ToString() + '.wav')))
        $speech.Speak($cases[$i])
        $speech.SetOutputToNull()
    }
} finally { $speech.Dispose() }
"""
    env = dict(os.environ, LT_ST_AUDIO=str(directory), LT_ST_CASES=json.dumps([k for k, _ in CASES]))
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], env=env, check=True)


def peak_mib():
    class Counters(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("faults", ctypes.c_uint32), ("peak", ctypes.c_size_t),
                    ("other", ctypes.c_size_t * 7)]

    usage = Counters()
    usage.size = ctypes.sizeof(usage)
    okay = ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(usage), usage.size)
    if not okay:
        raise ctypes.WinError()
    return usage.peak / 2**20


def bench(args):
    from engine import Engine, configure
    from models import model_dir
    configure(2)
    if args.route == "cascade":
        engine = Engine(args.model, "cpu", 2)

        def translate(path):
            return engine.caption(path, "ko", "en")
    else:
        from faster_whisper import WhisperModel
        model = WhisperModel(str(model_dir(args.model)), device="cpu", compute_type="int8",
                             cpu_threads=2, num_workers=1, local_files_only=True)

        def translate(path):
            segments, _ = model.transcribe(path, language="ko", task="translate", beam_size=1, best_of=1,
                                           temperature=0, condition_on_previous_text=False,
                                           without_timestamps=True, vad_filter=True,
                                           vad_parameters={"min_speech_duration_ms": 160})
            return (None, " ".join(seg.text.strip() for seg in segments).strip())

    clips = sorted(args.audio.glob("*.wav"))
    assert len(clips) == len(CASES)
    durations = []
    for path in clips:
        with wave.open(str(path)) as wave_file:
            durations.append(wave_file.getnframes()/wave_file.getframerate())
    wall, cpu, outputs = [], [], []
    for i in range(4):
        begin = time.perf_counter()
        used = time.process_time()
        outputs = [translate(str(path)) for path in clips]
        elapsed = time.perf_counter() - begin
        cpu_used = time.process_time() - used
        if i:
            wall.append(elapsed)
            cpu.append(cpu_used)
    print(json.dumps(dict(model=args.model, route=args.route, sentences=CASES, durations=durations,
                          wall_s=wall, median_wall_s=median(wall), median_cpu_s=median(cpu),
                          peak_working_set_mib=peak_mib(), outputs=outputs), ensure_ascii=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--route", choices=("cascade", "direct"))
    parser.add_argument("--model", choices=("tiny", "base", "small"))
    args = parser.parse_args()
    if args.prepare:
        args.audio.mkdir(exist_ok=True, parents=True)
        synthesize(args.audio)
    elif args.route and args.model:
        bench(args)
    else:
        parser.error("Choose --prepare or specify both --route and --model.")
