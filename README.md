# Live Translator Local

게임에서 들리는 외국어 음성을 Windows PC에서 바로 번역해 자막으로 띄웁니다. 게임 하나의 소리, 스피커로 듣는 전체 소리, 마이크 중 하나를 선택할 수 있습니다. 영어, 한국어, 일본어, 중국어(간체)를 지원합니다. 모델 설치를 마치면 인터넷 연결 없이 번역할 수 있습니다.

[Windows 10·11 x64용 EXE 받기](https://github.com/sanghun0729/live-translator-local/releases/latest/download/LiveTranslatorLocal.exe) · [릴리스와 변경 내용](https://github.com/sanghun0729/live-translator-local/releases/latest) · [공개 SBOM](sbom.cdx.json)

## 처음 설치할 때

1. `LiveTranslatorLocal.exe`를 실행하고 프로그램과 모델을 저장할 폴더를 고릅니다. 설치 EXE는 약 33 KiB입니다.
2. `설치하고 시작`을 누르면 선택한 폴더에 전용 Python과 번역 프로그램, 기본 엔진을 GitHub에서 받습니다. v0.2.0 기준 합계 약 143 MB입니다.
3. 메인 화면에서 연산 장치를 선택합니다. NVIDIA를 고르면 `NVIDIA 구성 요소 설치` 버튼으로 CUDA 라이브러리를 설치할 수 있습니다. 이때 PyPI에서 약 1.37 GB를 추가로 받습니다. Radeon은 모델 관리 화면에서 Vulkan 런타임을 함께 받습니다.

![설치 화면에서 D 드라이브의 설치 폴더를 선택한 모습](docs/screenshots/first-run.png)

다음부터 설치한 폴더의 EXE를 실행하면 됩니다. 시작할 때 GitHub의 최신 정식 릴리스를 확인합니다. 새 버전이 있으면 변경 내용을 읽고 `업데이트하고 다시 시작` 또는 `나중에`를 선택하세요. 승인하면 릴리스 파일의 크기와 SHA-256을 확인하고 기존 폴더에 설치합니다. 모델과 설정은 이어서 사용합니다.

필수 프로그램 파일이나 Python 시작 파일이 누락되면 EXE에 설치 화면이 다시 열립니다. 기존 설치 위치에서 `설치하고 시작`을 누르면 해당 패키지를 복구합니다. 앱에서 번역 엔진 파일을 불러올 수 없다는 안내가 나오면 `번역 엔진 설치`를 눌러 복구하세요.

## 게임 소리를 자막으로 보기

![NVIDIA 하이브리드와 경량 번역기를 선택한 메인 화면](docs/screenshots/setup.png)

### 게임이나 프로그램 하나만 번역하기

1. 자막이 실행 중이라면 먼저 중지하고 `프로그램 지정`을 누릅니다.
2. 실행 중인 프로그램의 이름을 검색하고 위치를 확인한 뒤 `이 프로그램 선택`을 누릅니다. 아직 실행하지 않았다면 `실행 파일 찾기`로 EXE를 지정할 수 있습니다.
3. `음성 감지 설정`에서 입력 레벨을 확인하고 `자막 시작`을 누릅니다. 게임과 Discord가 같은 헤드셋으로 출력돼도 선택한 프로그램과 하위 프로세스의 소리만 받습니다.

![프로그램 이름과 실행 경로를 확인하는 선택 창](docs/screenshots/program.png)

게임 런처와 실제 게임이 별도 프로세스라면 소리를 내는 게임 EXE를 선택하세요. 브라우저는 여러 탭이 한 프로세스를 공유할 수 있어 탭 하나만 분리할 수 없습니다. 같은 경로의 독립 실행 인스턴스가 여러 개면 하나만 남겨 주세요.

선택한 경로는 이 PC에 저장됩니다. 프로그램을 종료하면 연결을 기다리고 같은 경로에서 다시 실행하면 자동으로 연결합니다. 업데이트로 EXE 경로가 바뀌면 다시 지정하세요. 연결이 실패해도 다른 프로그램의 소리나 마이크로 자동 전환하지 않습니다. 전체 소리를 다시 받으려면 `음성 입력`에서 스피커를 고르세요.

[Microsoft의 프로그램별 오디오 캡처 예제](https://learn.microsoft.com/en-us/samples/microsoft/windows-classic-samples/applicationloopbackaudio-sample/)는 Windows 빌드 20348 이상을 명시합니다. 개발 PC의 Windows 10 빌드 19045에서도 두 프로그램의 소리 분리와 재연결을 확인했습니다. Windows 환경이나 프로그램 권한에 따라 연결되지 않을 수 있습니다.

### 내 PC에 맞는 연산 방식 고르기

게임에서 그래픽카드를 많이 쓴다면 CPU부터, CPU가 바쁘다면 NVIDIA GPU부터 시험하세요. 두 장치에 일을 나누려면 하이브리드를 선택하세요. 메인 화면에서 연산 장치를 바꾸면 해당 방식의 장단점이 표시됩니다.

| 방식 | 음성 인식 | 번역 | 선택할 때 고려할 점 |
|---|---|---|---|
| CPU | CPU | CPU | 게임에 GPU를 남길 수 있지만 큰 모델은 CPU와 RAM을 많이 씁니다. |
| NVIDIA GPU | NVIDIA | NVIDIA | CPU 부담이 작지만 게임과 VRAM을 나눠 씁니다. |
| 하이브리드 · NVIDIA | NVIDIA | CPU | 번역용 VRAM을 아낍니다. CPU가 바쁘면 번역이 늦어질 수 있습니다. |
| 하이브리드 · Radeon | Radeon Vulkan | CPU | Whisper를 지원합니다. 내장 그래픽은 시스템 RAM을 공유합니다. |

1. 메인 화면에서 음성 모델을 고르고 `CPU · GPU · 하이브리드 비교 및 추천`을 누릅니다. NVIDIA 항목이 잠겨 있으면 메인 화면에서 NVIDIA를 선택하고 구성 요소를 설치하세요.
2. 시험할 방식만 체크하고 `선택 방식 비교`를 누릅니다. 추가 파일이 있으면 중복을 제외한 다운로드 용량을 확인한 뒤 승인하세요. 이미 받은 NVIDIA 모델과 실행 파일은 하이브리드에서도 사용합니다.
3. 결과에서 방식별 추천과 전체 추천을 확인합니다. `게임 GPU 여유`, `자막 속도`, `CPU 여유`, `부하 분산`을 바꾸면 다시 시험하지 않고 추천을 갱신합니다. `추천 방식 적용`을 누르면 연산 장치와 번역기가 함께 저장됩니다.

![Cohere Nano를 다섯 가지 방식으로 비교하고 부하 분산을 선택한 화면](docs/screenshots/modes.png)

비교는 현재 선택한 음성 모델로 영어 4.11초를 한국어로 번역합니다. 음성 길이의 절반 안에 끝난 방식 중 영어 단어 오류가 가장 적은 후보를 남깁니다. 자막 속도는 가장 빠른 후보를, 나머지 기준은 각각 CPU 전용·GPU 전용·하이브리드 배치를 우선하고 동률이면 빠른 후보를 추천합니다. 시간 목표를 충족한 후보가 없으면 실시간 처리가 가능한 가장 빠른 후보를 제시합니다. 모두 느리면 추천을 보류합니다.

아래는 Ryzen 7 5800H, CPU 2스레드, RTX 3070 Laptop에서 Cohere Nano로 한 번 예열하고 세 번 측정한 중앙값입니다. 다섯 조합 모두 영어 11단어를 맞혔습니다.

| 연산 방식 | 번역기 | 처리 시간 | VRAM 증가 |
|---|---|---:|---:|
| CPU | NLLB | 2.41초 | GPU 미사용 |
| CPU | Bergamot | 0.79초 | GPU 미사용 |
| NVIDIA GPU | NLLB | 0.40초 | 1,914 MiB |
| 하이브리드 · NVIDIA | NLLB | 0.81초 | 1,136 MiB |
| 하이브리드 · NVIDIA | Bergamot | 0.24초 | 1,136 MiB |

위 처리 시간에는 발화가 끝나기를 기다리는 시간이 빠져 있습니다. 별도로 19초 게임 음성을 세 구간으로 나눠 실시간 속도로 재생했습니다. NVIDIA 하이브리드의 Nano + Bergamot에서 자막 세 개가 모두 처리됐고 대기열 누락은 없었습니다. 마지막 음성부터 번역 결과가 나오기까지 기본 말끝 대기를 포함해 중앙값 1.45초가 걸렸습니다. 화면 표시 시간은 제외했습니다.

VRAM은 nvidia-smi로 첫 NVIDIA 장치의 전체 사용량을 약 200ms 간격으로 읽어 실행 전보다 얼마나 늘었는지 표시합니다. 다른 앱의 영향이 포함되며 측정할 수 없으면 빈칸 기호가 표시됩니다. 추천은 실제 게임 FPS나 CPU 점유율을 예측하지 않습니다. 한국어 입력 등 다른 방향의 번역 품질은 직접 확인하세요.

### 게임 중 CPU로 영어 음성을 한국어로 번역하기

`연산 장치`를 CPU, `말하는 언어`를 영어, `자막 언어`를 한국어로 고르고 `번역기`에서 `경량 · Bergamot`을 선택하세요. `모델 관리 · PC 테스트`에서 음성 모델을 체크한 뒤 `선택 다운로드` 또는 `선택 모델 테스트`를 누릅니다. 일반·밀리터리 게임 모드와 오버레이를 모두 사용할 수 있습니다. 영어→한국어에서는 하이브리드도 Bergamot을 지원합니다. 다른 언어 조합이나 NVIDIA GPU 전용 모드에서는 NLLB가 적용됩니다.

![경량 모드의 음성 모델, 영한 번역 모델과 실행 환경](docs/screenshots/light-models.png)

tiny로 처음 설치할 때 모델과 경량 실행 환경을 합해 157.6 MB를 받고, 실행 파일 압축 해제를 포함해 약 248.6 MB를 사용합니다. 기본 앱과 Python·음성 엔진은 별도입니다. tiny가 이미 설치돼 있으면 추가 다운로드는 79.4 MB입니다. 설치 후에는 오프라인에서 실행합니다.

Ryzen 7 5800H에서 게임 음성 19초를 세 구간으로 나눠 예열 후 세 차례 측정했습니다. v0.8.0에서 tiny + NLLB와 tiny + Bergamot의 전체 구간 처리 시간 중앙값은 각각 4.61초와 2.14초, CPU 사용시간은 8.13 CPU초와 3.45 CPU초였습니다. 영어 전사 오류는 모두 8/59였습니다. 게임을 함께 실행한 FPS는 미측정입니다. [이전 비교와 번역 품질 사례](reports/게임%20자막%20저자원%20추론.md)

`음성 입력`에서 게임 소리가 나오는 헤드셋이나 스피커를 고릅니다. 내 목소리를 번역하려면 마이크를 고릅니다. `말하는 언어`는 들리는 말의 언어, `자막 언어`는 화면에서 읽을 언어입니다.

번역 모드는 처음에 `일반`으로 설정됩니다. Squad에서는 `밀리터리 게임`을 선택하세요. 영어 → 한국어에서는 짧은 무전 응답인 “Copy that.”을 “확인.”으로 표시하고, 게임 문맥에 맞는 지명·역할명·분대 번호를 처리합니다. 한국어 → 영어에서도 분대 번호를 교정합니다. 일본어·중국어가 포함된 조합은 기본 번역을 사용합니다.

`게임 지도 설정`의 기본값은 자동입니다. 이름을 자주 잘못 옮기면 플레이 중인 지도와 게임 모드를 선택한 뒤 자막을 시작하세요. 예를 들어 Al Basrah의 AAS에서는 소문자로 인식된 “airport terminal”도 지도 표기인 “Airport Terminal”로 복원할 수 있습니다. 이번 규칙에는 지도 25개와 지명 1,201개가 포함됩니다. [적용한 개선 규칙](https://github.com/sanghun0729/improvement-translator/tree/f75eb88d6672c10c04210e6a461a2174b9eea2ed)

![밀리터리 게임용 지도와 게임 모드를 선택하는 창](docs/screenshots/game-map.png)

자막에 `번역 확인 필요`가 뜨면 메인 창의 원문과 경고 사유를 함께 확인하세요. 예를 들어 원문의 추측을 단정으로 옮기거나 부정을 빠뜨렸을 때 표시합니다. 긴 반복 전사가 생기면 같은 음성의 앞 절반을 한 번 더 인식합니다. 두 결과에서 앞 문장이 일치하면 확인한 부분만 `일부 인식`으로 표시합니다.

| 연산 장치 | 음성 인식 | 번역 | 실행 조건 |
|---|---|---|---|
| CPU | faster-whisper 또는 Cohere | CPU | SSE 4.1 이상 x64 CPU |
| NVIDIA CUDA | faster-whisper 또는 Cohere | NVIDIA GPU 또는 CPU | CUDA 12 호환 드라이버와 FP16 지원 GPU |
| Radeon Vulkan | whisper.cpp | CPU | Vulkan을 지원하는 AMD GPU 및 드라이버 |

NVIDIA 모드는 엔진이 지원하면 `int8_float16`을 사용합니다. RTX 5070처럼 엔진에서 INT8을 비활성화한 GPU에서는 GPU에서 실행하는 CTranslate2 연산에 FP16을 사용합니다. 하이브리드의 CPU NLLB는 INT8을 사용합니다. 같은 모델도 FP16에서는 그래픽 메모리를 더 사용할 수 있습니다. [CTranslate2의 RTX 50 시리즈 연산 처리](https://github.com/OpenNMT/CTranslate2/pull/1937)

Radeon 내장 그래픽도 사용할 수 있습니다. Ryzen 7 5800H의 Radeon 내장 GPU에서 tiny 모델로 4.11초짜리 영어 음성을 인식하고 CPU에서 한국어로 번역하는 데 예열 후 0.71초가 걸렸습니다. [whisper.cpp Vulkan 지원](https://github.com/ggml-org/whisper.cpp#vulkan-gpu-support) · [faster-whisper GPU 실행 조건](https://github.com/SYSTRAN/faster-whisper#gpu)

밀리터리 게임 모드의 영어 → 한국어 번역에서는 `capping the objective`를 거점 점령 문맥으로, `splash damage`를 범위 피해로 처리합니다. 여러 문장이 한 자막에 들어오면 문장별로 번역하고 원래 순서로 합칩니다. 번역기에 읽을 수 없는 기호가 생기면 해당 문장의 영어 원문과 경고를 표시합니다.

CPU와 NVIDIA에서 tiny는 이 모드의 음성 인식 후보를 3개 비교합니다. Radeon은 기존 단일 후보 방식을 사용합니다. 세 장치 모두 거점 문맥에서 `cut`으로 들린 경우 원음을 한 번 더 확인하며, 주변 단어와 대상이 일치할 때만 번역 입력을 교정합니다. 화면의 영어 원문에는 첫 전사가 표시됩니다. 재인식은 클립당 한 번만 추가합니다. 거점 표현을 다시 확인한 경우 앞 절반 검사는 생략합니다. 이 과정은 일부 발화의 자막 지연을 늘릴 수 있습니다.

### 음성 감지 설정

프로그램, 스피커 또는 마이크를 고르고 `음성 감지 설정`을 엽니다. 말을 하거나 게임 소리를 재생하면 현재 입력 레벨이 움직입니다. 흰색 세로선은 발화 감지를 시작하는 기준입니다. 자막을 시작하기 전에도 레벨을 확인할 수 있습니다.

![현재 입력 레벨과 감지 기준선, 말끝 대기 시간, 기본값 복원 버튼](docs/screenshots/detection.png)

- 작은 목소리를 자주 놓치면 `작은 소리 무시 기준`을 왼쪽으로 낮추세요. 배경 소음에 자주 반응하면 오른쪽으로 올리세요. 기본값은 약 −38.4 dBFS입니다.
- 한 문장이 중간에 잘리면 `말끝 대기 시간`을 늘리세요. 짧은 무전의 자막을 빨리 보고 싶으면 줄이세요. 기본값은 0.50초이고, 길게 이어지는 음성은 최대 8초씩 처리합니다.
- `말소리 판별 사용`을 켜면 음량 기준을 넘은 소리 중 Silero가 말소리로 판단한 구간을 인식합니다. 엔진에 포함되어 추가 다운로드가 없습니다. 판별에 실패하면 안내를 띄우고 음량 기준으로 계속 처리합니다.
- 일반은 켜짐, 밀리터리 게임은 꺼짐이 기본입니다. 짧은 무전이 빠지면 꺼 보세요. 이 선택은 모드별로 저장합니다. 음량과 말끝 대기 시간은 두 모드가 공유합니다. [실제 게임 녹음 비교 결과](reports/stability.md)를 참고하세요.
- 자주 생기는 오인식 문구와 전체 결과가 일치하면 자막을 생략합니다. 실제로 같은 말을 해도 빠질 수 있습니다. CPU·NVIDIA Whisper는 신뢰도가 낮거나 반복이 심한 구간도 걸러냅니다. 같은 언어 조합의 번역은 작업이 끝날 때까지 최대 512개를 메모리에 보관합니다.
- 오류 기록은 `%LOCALAPPDATA%\LiveTranslatorLocal\logs\worker.log`에서 확인하세요. 다음 작업 시작 시 1 MB를 넘으면 이전 파일 하나를 남깁니다. 공유 전 개인 경로 등을 확인하세요.
- `적용`을 누르면 진행 중인 번역에도 반영되고 다음 실행까지 저장됩니다. `기본값으로 되돌리기`를 누른 후 `적용`하면 감지 설정만 초기화됩니다. `취소`로 닫으면 기존 값이 유지됩니다.

### Cohere로 음성 인식하기

연산 장치에서 CPU, NVIDIA GPU, 하이브리드 · NVIDIA 중 하나를 고른 뒤 음성 인식 모델에서 `Cohere-Nano`나 `Cohere-2B`를 선택하세요. `모델 관리 · PC 테스트`에서 비교할 모델을 체크하고 `선택 모델 테스트`를 누르면 필요한 파일과 용량을 먼저 보여 줍니다. 설치만 하려면 `선택 다운로드`를 누르세요. 처음 실행할 때는 모델을 준비하는 데 시간이 걸립니다.

[Cohere Transcribe 2.0 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano)와 [2B](https://huggingface.co/CohereLabs/cohere-transcribe-2.0)는 Apache 2.0으로 공개된 음성 인식 모델입니다. 영어·한국어·일본어·중국어를 받아 적고 기존 NLLB가 번역합니다. CPU 및 하이브리드 영어→한국어에서는 Bergamot도 선택할 수 있습니다. 일반·밀리터리 게임 모드 모두 지원합니다. Radeon Vulkan에서는 기존 Whisper 모델을 사용하세요.

| 추가 파일 | 다운로드 |
|---|---:|
| Nano 음성 모델 | 914 MB |
| 2B 음성 모델 | 4.30 GB |
| 공통 Transformers 실행 파일 | 36.6 MB |
| CPU용 PyTorch | 114.5 MB |
| NVIDIA용 PyTorch | 2.75 GB |

같은 장치에서 두 모델을 설치하면 실행 파일을 공유합니다. 장치를 바꿔도 음성 모델은 다시 받지 않습니다. 번역 모델과 기본 엔진은 별도이며 NVIDIA는 기존 NVIDIA 구성 요소와 CUDA 12.8 호환 드라이버도 필요합니다. Windows 사용자 폴더의 `%LOCALAPPDATA%\LiveTranslatorLocal\asr`에 실행 파일을 풀어 보관합니다. 첫 압축 해제에 CPU는 약 560 MB, NVIDIA는 약 4.51 GB가 필요합니다. 설치 확인 창에서 추가 공간을 확인하세요. 설치 후 음성과 번역은 PC 안에서 처리합니다.

Ryzen 7 5800H의 CPU 2스레드와 NLLB로 4.11초 영어 예문을 시험했습니다. 예열 후 세 번의 중앙값은 Nano 1.47초, 2B 3.88초였고 두 모델 모두 11단어를 맞혔습니다. 자식 프로세스를 포함해 50ms 간격으로 관측한 최대 작업 집합은 각각 2.84 GiB, 8.73 GiB였습니다. 같은 예문을 배포본에서 Nano와 Bergamot으로 처리하면 0.77초가 걸렸습니다. 게임을 켠 상태에서 여유 RAM을 확인하고 Nano부터 비교하세요.

RTX 3070 Laptop 8 GiB에서 같은 예문을 NLLB와 함께 처리한 시간은 Nano 0.43초, 2B 0.68초였습니다. 두 모델 모두 영어 오류는 0/11이었습니다. 실행 전과 비교한 GPU 전체 메모리의 최대 증가량은 각각 1,917 MiB와 5,366 MiB였습니다. 게임 실행 후 전용 VRAM이 Nano는 3 GiB, 2B는 6 GiB 이상 남을 때부터 시험해 보세요. RTX 5070은 직접 측정하지 않았습니다.

19초 게임 음성을 세 구간으로 나눴을 때 두 모델 모두 첫 문장의 거점 점령을 인식했습니다. 마지막 구간은 말이 중간에서 잘려 영어가 자막에 남았습니다. 짧은 예문의 점수만으로 실제 게임 자막 품질이나 프레임 영향을 판단하기는 어렵습니다.

### 모델 설치와 내 PC 테스트

![Radeon용 음성 모델과 공통 파일의 설치 상태 및 필요한 용량](docs/screenshots/models.png)

`모델 관리 · PC 테스트`에서 쓸 모델에 체크합니다. tiny, base, small은 모든 장치에 표시됩니다. NVIDIA에는 `large-v3-turbo`가 추가되고, Radeon에서 말하는 언어가 영어일 때는 `base.en-q5_1`도 고를 수 있습니다. 장치나 입력 언어를 바꾸면 사용할 수 있는 모델만 표시됩니다. `선택 다운로드`는 파일을 설치하고, `선택 모델 테스트`는 설치 후 성능까지 측정합니다. 예전에 받은 모델은 `기존 모델 폴더 연결`에서 해당 폴더를 선택하세요.

![Radeon base 추가 다운로드 148.0 MB를 확인하는 창](docs/screenshots/download.png)

모델을 받다가 연결이 끊기거나 취소하면 같은 모델의 설치를 다시 누르세요. 서버가 이어받기를 지원하면 받은 부분 다음부터 계속합니다. 확인 창의 용량은 해당 파일을 처음부터 받아야 할 때의 최대 다운로드량입니다. 파일 크기와 해시가 일치해야 설치가 완료됩니다.

앱은 기존 파일을 확인한 뒤 추가로 받을 용량을 보여 줍니다. 예를 들어 Radeon tiny를 이미 쓰고 있다면 base를 시험할 때는 148.0 MB만 더 받습니다. `예`를 눌러야 다운로드가 시작됩니다. Whisper와 NLLB는 Hugging Face에서, Vulkan 런타임은 NuGet에서 받습니다. 경량 영한 구성은 Mozilla와 Node.js의 배포 파일을 사용합니다. [모델별 파일과 해시](models.json) · [Vulkan 런타임](https://www.nuget.org/packages/Whisper.net.Runtime.Vulkan/1.9.1)

![NVIDIA에서 Turbo를 포함한 모델별 처리 시간과 영어 전사 오류를 비교한 결과](docs/screenshots/benchmark.png)

테스트는 4.11초짜리 영어 음성을 한국어로 번역합니다. 한 번 예열한 뒤 세 번 잰 처리 시간과 영어 전사 오류 수의 중앙값을 표시합니다. 앱은 음성 길이의 절반 안에 끝난 후보 중 단어 오류가 가장 적은 모델을 추천하고, 동률이면 처리 시간이 짧은 모델을 추천합니다. 이 시간 기준을 충족한 모델이 없으면 실시간 처리 가능한 가장 빠른 후보를 제시합니다. 모두 음성 길이보다 느리면 추천을 보류합니다. `추천 모델 적용`을 누르면 메인 화면의 모델 선택이 바뀝니다. 짧은 예문에서는 긴 게임 발화의 누락을 발견하지 못할 수 있습니다.

### 자막 띄우기

1. `자막 시작`을 누르면 게임이나 다른 앱 위에 번역 자막이 뜹니다. 게임을 켜기 전에도 메인 화면의 `오버레이 열기`로 배치를 확인할 수 있습니다.
2. `위치·크기 편집`을 누른 뒤 자막 안쪽을 끌어 이동하고, 오른쪽 아래 빗금 손잡이를 끌어 크기를 조절하세요. 놓은 위치와 크기는 다음 실행에도 유지됩니다.
3. 메인 화면에서 `오버레이 잠금`을 누르면 편집 테두리와 배경이 사라지고 글자만 보입니다. 이때 자막 위를 클릭하면 아래의 게임이나 앱이 입력을 받습니다. 다시 옮기려면 `위치·크기 편집`을 누르세요.

오버레이는 열릴 때마다 잠겨 있습니다. 독점 전체 화면 게임에서 자막이 보이지 않으면 테두리 없는 창 모드를 사용하세요. 메인 화면에서는 원문, 번역문, 자막 지연, 건너뛴 발화 수를 볼 수 있습니다.

![이동과 크기 조절이 가능한 편집 상태의 자막 오버레이](docs/screenshots/caption.png)

## 모델을 고를 때 참고할 수치

![모델별 파일 용량과 메모리 실측값](docs/screenshots/specs.png)

Ryzen 7 5800H, RAM 32 GB, RTX 3070 Laptop 8 GiB에서 측정했습니다. CPU는 2스레드를 사용했고 NVIDIA 모드에서는 음성 인식과 번역을 모두 GPU에서 실행했습니다. 디스크 용량에는 공통 번역 모델 NLLB 약 630 MB가 포함됩니다.

| 음성 모델 + NLLB | 모델 디스크 | CPU 최대 RAM | NVIDIA 최대 RAM | NVIDIA VRAM 증가 | CPU 처리 시간 | NVIDIA 처리 시간 |
|---|---:|---:|---:|---:|---:|---:|
| tiny | 708 MB | 939 MiB | 969 MiB | 858 MiB | 1.03초 | 0.28초 |
| base | 778 MB | 1,015 MiB | 970 MiB | 986 MiB | 1.45초 | 0.33초 |
| small | 1,116 MB | 1,262 MiB | 970 MiB | 1,210 MiB | 3.16초 | 0.44초 |

처리 시간은 모델 로딩을 마친 뒤 같은 4.11초 음성을 세 번 번역한 중앙값입니다. RAM은 추론 프로세스의 최대 사용량, VRAM은 GPU 전체 사용량의 최대 증가분입니다. 게임을 켠 후 가용 RAM이 tiny·base는 2 GiB, small은 3 GiB 정도 남을 때부터 시험해 보세요. NVIDIA 모드는 여기에 가용 전용 VRAM 약 1.5 GiB(tiny·base) 또는 2 GiB(small)를 더 잡은 추정치입니다.

Radeon에서는 별도의 GGML 음성 모델을 받습니다. tiny 77.7 MB, base 148.0 MB, small 487.6 MB이며 Vulkan 런타임은 36.9 MB입니다. 처음 Radeon tiny와 번역 모델, 런타임을 함께 받으면 약 744.6 MB입니다. 공통 번역 모델은 장치를 바꿔도 다시 쓸 수 있습니다.

NVIDIA Turbo의 음성 모델은 1,621.7 MB입니다. NLLB가 설치된 PC에서는 음성 모델만 추가로 받습니다. RTX 3070 Laptop에서 19초 게임 음성을 자막 3개로 처리하는 동안 Turbo와 NLLB의 VRAM 사용 증가분은 약 1,976 MiB였습니다. Radeon의 영어 전용 base.en-q5_1은 59.7 MB입니다. 같은 게임 음원에서는 장문의 일부를 놓쳤으므로 tiny와 비교해 고르세요. [모델 비교 및 시험 조건](reports/게임%20자막%20모델%20비교.md)

게임이 GPU를 많이 쓰면 CPU · tiny · 2스레드로 시작해 보세요. 게임에서 CPU 사용량이 높고 VRAM에 여유가 있다면 GPU로 바꿔 같은 장면에서 비교하세요. 모델 테스트는 게임 FPS를 측정하지 않습니다. 실제 프레임 영향을 보려면 같은 구간에서 자막을 켜고 끈 뒤 평균 FPS와 1% low, 자막 지연을 함께 비교하세요. 처리가 밀릴 때는 가장 최근 발화를 우선합니다.

## 파일과 라이선스

화면은 [VoltAgent의 Linear 디자인 분석](https://github.com/VoltAgent/awesome-design-md/blob/main/design-md/linear.app/DESIGN.md)을 참고했습니다. 어두운 배경에 밝은 자막을 배치하고 시작 버튼과 선택 항목에 보라색을 사용합니다.

- 선택 설치하는 영한 모델은 Mozilla Bergamot base-memory 3.1, WebAssembly는 3.0입니다. 모델은 압축된 상태로 보관하고 시작할 때 메모리에 풉니다. 모델·엔진·JavaScript의 MPL 2.0 전문은 설치 폴더의 `assets/Mozilla-MPL-2.0.txt`에, Node.js와 포함 라이브러리의 고지는 모델 폴더의 `bergamot-node/24.23.0/node.zip` 안 `LICENSE`에 있습니다. [Mozilla 모델](https://firefox.settings.services.mozilla.com/v1/buckets/main/collections/translations-models-v2/records?sourceLanguage=en&targetLanguage=ko) · [엔진 소스](https://github.com/mozilla/translations/tree/eea6e5a80aa4ddd86d9cc35ce9a65b79aa3ab96d) · [JavaScript 원본](https://github.com/mozilla-firefox/firefox/blob/48d55cf7ec80093903e2ef7f58b61a84a22ef716/toolkit/components/translations/bergamot-translator/bergamot-translator.js) · [Node 배포 고지](https://github.com/nodejs/node/blob/v24.23.0/LICENSE)

- 설치 폴더의 `models`에 모델을 저장하고, 장치와 언어 설정은 `%LOCALAPPDATA%\LiveTranslatorLocal\settings.json`에 보관합니다. 음성과 자막은 메모리에서 처리합니다.
- 각 릴리스의 `sbom.cdx.json`에서 배포 파일의 SHA-256, 포함된 라이브러리와 버전, 선택 설치 구성 요소를 확인할 수 있습니다. [CycloneDX SBOM](sbom.cdx.json) · [릴리스별 파일](https://github.com/sanghun0729/live-translator-local/releases)
- 번역 모델 NLLB-200 distilled 600M과 INT8 변환본의 라이선스는 CC BY-NC 4.0입니다. [Meta 모델 카드](https://huggingface.co/facebook/nllb-200-distilled-600M) · [INT8 변환본](https://huggingface.co/JustFrederik/nllb-200-distilled-600M-ct2-int8)
- WASAPI 캡처와 발화 분리는 Squad Translator Merged의 코드를 바탕으로 합니다. 개발용 빌드와 릴리스 절차는 배포 문서에 정리했습니다. [Windows 배포 절차](desktop/RELEASE.md)
