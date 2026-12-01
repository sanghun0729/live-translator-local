# Live Translator Local

Windows 게임 PC에서 스피커나 마이크 소리를 받아 원문과 번역 자막을 표시한다. CPU와 NVIDIA의 음성 인식은 faster-whisper, Radeon은 whisper.cpp Vulkan, 번역은 NLLB-200 distilled 600M INT8 모델을 사용한다. 모델 설치 후에는 네트워크 연결 없이 실행할 수 있다. 영어·한국어·일본어·중국어(간체)에서 입력과 출력 언어를 각각 선택한다. 기본 방향은 영어 → 한국어다.

## 실행

1. Windows 10/11 x64에 Python 3.12 x64와 Python Launcher를 설치한다. [Python Windows 배포판](https://www.python.org/downloads/windows/)
2. 폴더 안의 **START.cmd**를 실행한다. 첫 실행은 전용 가상환경에 패키지를 설치한다. NVIDIA GPU를 사용할 때는 **INSTALL-GPU.cmd**도 한 번 실행한다. 이 명령은 프로젝트 가상환경에 CUDA 12용 cuBLAS·cuDNN 9 라이브러리를 설치한다. 호환 NVIDIA 드라이버가 필요하다. NVIDIA 모드는 `int8_float16`을 지원하는 장치를 사용한다. [faster-whisper GPU 실행 조건](https://github.com/SYSTRAN/faster-whisper#gpu)

## 화면으로 보는 사용법

### 1. 게임 소리와 번역 방향 선택

![게임용 스피커 소리, CPU, tiny, 영어 입력과 한국어 자막을 선택한 메인 화면](docs/screenshots/setup.png)

**음성 입력**에서 게임 소리가 실제로 나오는 헤드셋이나 스피커의 **스피커 소리** 항목을 고른다. 화면의 `virtual audio(game)`은 이 PC의 게임용 장치 이름이다. 내 목소리를 번역하려면 마이크를 선택한다. 게임과 Discord가 서로 다른 장치로 출력된다면 게임 쪽만 선택할 수 있다.

처음에는 그림처럼 **CPU · tiny · 2스레드**로 시작할 수 있다. 들리는 말은 **말하는 언어**, 읽고 싶은 언어는 **자막 언어**에 지정한다. Radeon으로 음성을 인식하려면 **연산 장치**를 **Radeon Vulkan (번역은 CPU)**로 바꾼 뒤 **모델 관리 · PC 테스트**를 연다.

### 2. 필요한 모델과 다운로드 용량 확인

![Radeon용 tiny와 공통 파일이 설치되어 있고 base와 small은 미설치인 모델 관리 창](docs/screenshots/models.png)

체크박스로 사용할 음성 인식 모델을 고른다. 이 화면에서는 Radeon용 **tiny**, 번역에 필요한 **NLLB**, **Vulkan 런타임**이 이미 설치되어 있어 tiny로 바로 시작할 수 있다. **base**도 써 보려면 base에 체크하고 **선택 다운로드**를 누른다. 바로 성능까지 비교하려면 **선택 모델 테스트**를 누른다.

![Radeon용 base 파일에 필요한 148.0 MB와 예·아니요 버튼을 표시한 다운로드 확인창](docs/screenshots/download.png)

이 예에서 base를 추가하는 데 필요한 전송량은 **148.0 MB**다. 앱이 기존 파일을 검증해 누락되거나 손상된 파일만 합산하므로, 이미 설치된 공통 번역 모델의 용량은 다시 더하지 않는다. **예**를 누르면 다운로드하고 **아니요**를 누르면 취소한다. 선택한 파일이 모두 준비되어 있으면 곧바로 오프라인 테스트를 진행한다.

### 3. 내 PC에서 테스트하고 추천 모델 적용

![CPU 2스레드에서 tiny 1.20초, base 1.53초, small 3.44초가 걸려 base를 추천한 결과](docs/screenshots/benchmark.png)

위 화면은 **연산 장치를 CPU로 선택**하고 세 모델을 비교한 예다. 앱은 4.11초짜리 영어 샘플을 한국어로 번역한다. 각 행은 예열 후 세 번 측정한 처리 시간의 중앙값이다. 예를 들어 base의 **1.53초 · 음성 길이의 37%**는 샘플 길이의 약 3분의 1에 번역을 마쳤다는 뜻이다.

기본 목표는 음성 길이의 절반인 **약 2.05초 이내**다. 이 PC에서는 tiny와 base가 목표를 충족해 둘 중 큰 **base**가 추천됐다. **추천 모델 적용**을 누르면 메인 화면의 모델이 바뀐다. 게임 실행 중 다시 테스트하면 그때의 부하에서 걸리는 시간을 비교할 수 있다. 게임의 FPS는 별도로 측정한다.

모든 후보가 기본 목표를 넘으면 음성 길이보다 빨리 처리한 모델 중 가장 빠른 모델을 제시한다. 모두 음성 길이 이상 걸리면 추천을 보류한다. 실패한 후보는 추천에서 제외되며, 측정 도중 **취소**를 누를 수 있다.

### 4. 게임 위에 자막 띄우기

![실시간 자막 창에 앱의 영어 샘플을 번역한 한국어 한 줄이 표시된 모습](docs/screenshots/caption.png)

메인 화면에서 **자막 시작**을 누른다. 위 문장은 앱에 포함된 영어 샘플을 실제로 번역해 자막 창에 표시한 예다. 게임 중에는 자막 창의 제목 표시줄을 끌어 원하는 위치에 둔다. 게임이 자막을 가리면 게임의 화면 모드를 **테두리 없는 창**으로 바꾼다.

메인 화면에는 원문과 번역문, 발화가 끝난 뒤 자막이 뜨기까지 걸린 시간, 처리가 밀려 건너뛴 발화 수가 표시된다. **중지**를 누르면 음성 캡처와 추론이 끝나고 모델 메모리가 해제된다.

모델은 프로젝트의 `models/`에 저장한다. 선택한 장치·언어·연산 설정은 `%LOCALAPPDATA%\LiveTranslatorLocal\settings.json`에 저장한다. 음성과 자막은 메모리에서 처리한다.

### Radeon에서 사용

**Radeon Vulkan (번역은 CPU)**을 선택한다. whisper.cpp가 Vulkan에서 열 수 있는 AMD 그래픽 장치를 열거해 외장 Radeon을 우선 선택한다. Windows x64, Vulkan을 지원하는 AMD 드라이버, Visual C++ x64 런타임이 필요하다. 음성 인식 모델은 작업 중 한 번 로드하며 NLLB 번역은 설정한 CPU 스레드로 처리한다. GPU 초기화에 실패하면 앱이 원인을 표시한다. [whisper.cpp Vulkan 지원](https://github.com/ggml-org/whisper.cpp#vulkan-gpu-support)

Vulkan용 GGML 모델 파일은 tiny **77.7 MB**, base **148.0 MB**, small **487.6 MB**다. Vulkan 런타임은 첫 다운로드 **36.9 MB**, 실행 시 Windows DLL 압축 해제에 약 **60 MB**가 더 필요하다. NLLB 약 **630 MB**는 CPU·NVIDIA·Radeon 간에 공유한다. 처음부터 Radeon tiny를 선택하면 총 다운로드는 약 **744.6 MB**, NLLB가 설치되어 있으면 약 **114.6 MB**다. [GGML 모델](https://huggingface.co/ggerganov/whisper.cpp) · [Windows Vulkan 런타임 1.9.1](https://www.nuget.org/packages/Whisper.net.Runtime.Vulkan/1.9.1)

Ryzen 7 5800H 노트북에서 공식 GGML tiny 파일을 설치하고 AMD Radeon 내장 GPU를 선택해 확인했다. 4.11초 샘플을 영어에서 한국어로 번역한 중앙값은 **0.71초**였다. 같은 PC에서 CPU 2스레드로 tiny·base·small을 비교했을 때 중앙값은 각각 **1.09초·1.48초·3.25초**로, 앱은 base를 추천했다. Radeon 측정에는 tiny만 포함했다.

## CPU와 NVIDIA 모델별 사양 및 실제 처리 시간

아래는 **음성 인식 모델 하나와 공통 번역 모델을 함께 실행**한 수치다. 디스크는 모델 파일 합계이며 1 MB는 1,000,000바이트다. RAM과 VRAM은 MiB 단위다.

| 음성 모델 + NLLB | 모델 디스크 | CPU 모드 최대 RAM | GPU 모드 최대 RAM | GPU 모드 VRAM 증가 | CPU 처리 | GPU 처리 |
|---|---:|---:|---:|---:|---:|---:|
| tiny + NLLB | 708 MB | 939 MiB | 969 MiB | 858 MiB | 1.03초 | 0.28초 |
| base + NLLB | 778 MB | 1,015 MiB | 970 MiB | 986 MiB | 1.45초 | 0.33초 |
| small + NLLB | 1,116 MB | 1,262 MiB | 970 MiB | 1,210 MiB | 3.16초 | 0.44초 |

- **측정 조건**은 Ryzen 7 5800H(8코어 16스레드), 시스템 RAM 32 GB, RTX 3070 Laptop 8 GiB, Windows다. 동일한 4.11초 영어 합성 음성을 한국어로 번역했다. 단일 작업, CPU 2스레드, beam size 1, GPU 모드에서는 전사와 번역을 모두 GPU에서 실행했다.
- **처리 시간**은 모델을 로드하고 첫 추론을 마친 뒤 같은 음성을 세 번 처리한 중앙값이다. 음성 종료 판정, 자막 표시, 게임과의 자원 경합은 제외했다. RAM은 추론 프로세스 최대 작업 집합, VRAM은 GPU 전체 사용량의 기동 전 대비 최대 관측 증가량이다. 드라이버와 다른 프로세스의 영향이 포함될 수 있다.
- **게임과 함께 쓸 때의 여유량 추정**은 게임 실행 후 가용 RAM 2 GiB(tiny/base) 또는 3 GiB(small)부터다. GPU 모드는 같은 RAM 여유에 더해 가용 전용 VRAM 1.5 GiB(tiny/base) 또는 2 GiB(small)부터 시험하는 편이 좋다. 이는 이 PC의 관측값에 여유를 둔 출발점이다. CPU 모드는 전사·번역에 GPU를 사용하지 않는다. CPU 추론은 x64 SSE 4.1 이상에서 지원되며, 오래된 CPU에서는 발화 길이보다 처리가 오래 걸릴 수 있다. [CTranslate2 하드웨어 지원](https://opennmt.net/CTranslate2/hardware_support.html)
- **설치 공간**에서 공통 NLLB는 약 630 MB, 음성 모델은 tiny 78 MB, base 148 MB, small 486 MB다. Python 환경과 설치 캐시는 별도다. GPU 선택 설치 패키지만 압축 다운로드 약 1.37 GB다. [tiny](https://huggingface.co/Systran/faster-whisper-tiny/tree/main) · [base](https://huggingface.co/Systran/faster-whisper-base/tree/main) · [small](https://huggingface.co/Systran/faster-whisper-small/tree/main) · [NLLB INT8 파일](https://huggingface.co/JustFrederik/nllb-200-distilled-600M-ct2-int8/tree/main)

## 프레임과 자막 사이의 조절

- 게임이 GPU를 거의 다 사용하면 **CPU / tiny / 2스레드**부터 비교한다. CPU 경쟁 때문에 프레임 시간이 불안정하면 1스레드도 시험한다. CPU 프레임 시간이 길고 VRAM 여유가 있으면 **GPU / tiny**로 바꿔 같은 장면을 비교한다.
- tiny에서 무전 인식 오류가 잦으면 같은 장치에서 base, small 순으로 비교한다. 모델 변경은 **중지 → 모델 선택·설치 → 자막 시작** 순서다. GPU 프로세스에도 오디오 처리와 음성 검출용 CPU 부하는 있다. 스레드 설정은 추론 스레드 수이며 시스템 전체 사용률 상한과는 다르다.
- 추론 작업은 Windows 보통 이하 우선순위로 실행한다. 음량으로 발화 후보를 나누고 Silero VAD를 통과한 음성만 인식한다. 약 0.5초 침묵 후 발화를 닫고 긴 구간은 최대 8초씩 나눈다. 한 번에 하나를 번역하고 대기열에는 가장 최근 발화 하나를 둔다. 연속 무전이 처리 속도를 넘으면 오래된 대기 발화가 누락될 수 있다.
- **실제 프레임 비교**는 같은 맵·해상도·그래픽 설정·프레임 제한으로 같은 구간을 재생해 자막 끔, CPU, GPU 순으로 측정한다. 각 조건에서 모델 로딩 후 같은 음성이 나오는 구간의 평균 FPS, 1% low, 자막 지연, 누락 수를 함께 본다. 위 표에는 실제 Squad 플레이의 FPS 측정값이 포함되지 않았다.

## 개발 및 검증

독립 저장소의 `capture/`는 Squad Translator Merged의 WASAPI 루프백 캡처, 장치 복원, 발화 분리 코드를 바탕으로 한다. 로컬 추론과 자막 창은 이 프로젝트에서 실행한다.

```powershell
.\.venv\Scripts\python models.py tiny nllb
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python worker.py --devices
.\.venv\Scripts\python worker.py --benchmark --device vulkan --model tiny --threads 2
.\.venv\Scripts\python worker.py --file "sample.wav" --device cpu --model tiny --threads 2 --source en --target ko
.\.venv\Scripts\python worker.py --file "sample.wav" --device cuda --model tiny --source ko --target en
```

파일 모드는 모델 로드 시간과 해당 파일의 첫 번째 추론 시간을 출력한다. 실시간 모드에서 사용하는 동일한 음성 인식·번역 엔진이다. 모델 리비전과 파일 해시는 `models.json`에 기록했다. NLLB 원본과 사용한 변환본은 CC BY-NC 4.0으로 제공된다. [Meta 모델 카드](https://huggingface.co/facebook/nllb-200-distilled-600M) · [INT8 변환본](https://huggingface.co/JustFrederik/nllb-200-distilled-600M-ct2-int8)
