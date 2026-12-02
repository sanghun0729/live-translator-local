# Whisper tiny와 Bergamot 영한 번역

## 추가 설치 비용은 얼마인가

### Takeaway

Whisper tiny를 유지한 채 영→한 번역 모델만 바꾸는 실험이다. NLLB를 생략하는 신규 영→한 전용 설치에서 효과가 가장 크다. 다른 언어로도 번역해 이미 NLLB를 설치한 경우에는 Bergamot이 추가 다운로드다.

### Cited Findings

- 현재 tiny 파일은 78,205,610바이트, NLLB-200 distilled 600M INT8은 630,019,737바이트다. 두 모델 합계는 708.23 MB이다. [v0.7.3 모델 카탈로그](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/models.json)
- Mozilla 영→한 base-memory 3.1의 다운로드는 36,506,707바이트, 압축 해제 합계는 51,906,032바이트이다. 공식 Remote Settings에서 네 파일을 직접 받았다. 배포 SHA-256을 대조하고 Node의 zstd로 해제해 이전 실험의 2.1 파일과 SHA-256이 모두 일치함을 확인했다. 3.1에서는 전송 크기가 줄었고 모델 가중치는 동일하다. Firefox는 해당 변형을 Android에 배정한다. 데스크톱 기본 변형인 base 3.0은 48,213,972바이트이며 별도 가중치다. [원격 레지스트리](https://firefox.settings.services.mozilla.com/v1/buckets/main/collections/translations-models-v2/records?sourceLanguage=en&targetLanguage=ko) · [3.1 모델 레코드](https://firefox.settings.services.mozilla.com/v1/buckets/main/collections/translations-models-v2/records/2c8fabf8-7724-45d3-a590-f58ca8b0cb14) · [2.1 원본](https://firefox.settings.services.mozilla.com/v1/buckets/main/collections/translations-models/records?fromLang=en&toLang=ko)
- 검증된 신규 조합의 모델 다운로드 합계는 114.71 MB이다. Windows x64용 Node 24.16.0 전체 ZIP 36,946,639바이트와 실험에 쓴 WASM 4,960,506바이트, JS 약 0.13 MB까지 별도로 제공하면 약 156.75 MB다. 두 조합에 공통인 앱·Python·기본 음성 엔진 패키지는 제외했다. 모델 가중치와 시험한 WASM은 각각 MPL 2.0이다. Node를 재배포할 때는 배포본의 서드파티 고지도 포함한다. [Node Windows x64 ZIP](https://nodejs.org/dist/v24.16.0/) · [Node 고지](https://github.com/nodejs/node/blob/v24.16.0/LICENSE) · [WASM 라이선스·버전](https://firefox.settings.services.mozilla.com/v1/buckets/main/collections/translations-wasm/records/4fd32605-9889-4dd9-9fc7-577ad1136746) · [Mozilla의 가중치 라이선스 확인](https://github.com/mozilla/translations/issues/1434#issuecomment-4734030816)

### Inferences

- 앱의 모델 다운로드 승인 창에 압축 전송량과 해제 공간을 각각 표시하고, 실제 실행에 필요한 모델·WASM·JS를 같은 버전으로 고정할 수 있다. 현재 앱의 모델 카탈로그는 다운로드 바이트와 설치 파일 크기가 같다고 가정하므로, 압축 자산용 검증·복구 단계가 추가로 필요하다. [모델 설치 코드](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/models.py)

### Gaps

- 실험용 Node 서비스는 Firefox JS 어댑터를 읽어 초기화한다. 정식 독립 Windows 런타임 패키지에서 종료·재시작, 장시간 메모리, 설치 복구까지 검증해야 한다. [Mozilla의 WASM 통합 자료](https://firefox-source-docs.mozilla.org/toolkit/components/translations/resources/03_bergamot.html)

## 같은 Whisper 음성을 사용할 때의 차이

### Takeaway

Windows 10 x64, Ryzen 7 5800H에서 영어 Whisper tiny를 그대로 유지하고 CPU 번역기만 교체했다. 동일 음원 7개 구간에서 두 방식의 영어 전사는 문자까지 일치했다. 게임 19초를 처리한 벽시계 시간은 4.713초에서 2.138초로, CPU 사용시간은 8.234 CPU초에서 3.516 CPU초로 줄었다.

### Cited Findings

| 같은 음원과 모드 | 모델 | 인식과 번역 합계(초) | 번역 호출만(초) | CPU초 | 영어 단어 오류 |
|---|---|---:|---:|---:|---:|
| 게임 3구간·밀리터리 | tiny + NLLB | 4.713 | 2.751 | 8.234 | 8/59 |
| 위와 같음 | tiny + Bergamot | 2.138 | 0.135 | 3.516 | 8/59 |
| 면접 3구간·일반 | tiny + NLLB | 3.318 | 1.987 | 5.984 | 7/71 |
| 위와 같음 | tiny + Bergamot | 1.505 | 0.139 | 2.438 | 7/71 |
| 도서관 1구간·일반 | tiny + NLLB | 1.074 | 0.667 | 1.906 | 0/13 |
| 위와 같음 | tiny + Bergamot | 0.463 | 0.028 | 0.719 | 0/13 |

- 각 번역기별 새 Python 프로세스에서 같은 두 논리 CPU로 실행 범위를 제한하고, Whisper와 NLLB는 2스레드, Bergamot은 상주 Node 프로세스로 실행했다. v0.7.3 `Engine.caption`을 사용해 ASR 빔, 조건부 재인식, 모드 규칙을 유지했다. 이전 보고서의 고정된 16kHz 구간을 사용해 각 음원 그룹 1회 예열 후 3회 측정 중앙값을 집계했다. 총시간은 사전 녹음 구간을 받아 최종 한국어를 반환할 때까지로 마이크 무음 대기와 UI 갱신은 제외한다. CPU초는 Python과 Node의 사용자·커널 시간 합계다. [시험 코드의 앱 경로](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/engine.py) · [이전 음원·구간 정의](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/reports/게임%20자막%20모델%20비교.md)
- Windows 작업 집합을 25ms 간격으로 동시에 샘플링한 최대 합계는 NLLB 구성 942.5 MiB, Bergamot 구성 671.7 MiB였다. 메모리 정산은 해당 Python 및 자식 Node 전체를 포함하며 공유 페이지 중복 가능성이 있다. [조건별 측정값](hybrid-results.json)
- 개별 영어 발화의 전사를 동일하게 유지했지만 한국어가 같지는 않았다. 새 고정 영어 6문장에 대해 핵심 대상·수량/시각·부정·관계·순서를 수동 판독하니 두 번역기가 모두 5/6을 보존했다. 두 모델 모두 4시 15분을 틀렸다. 게임에서는 두 방식 모두 ASR이 잘못 인식한 마지막 1인칭 주어를 복구하지 못했다. Bergamot의 마지막 조사와 첫 자막 표현도 부자연스러웠다. 면접 첫 자막에서 NLLB는 초급이라는 문장 전체를 생략했고 Bergamot은 이를 초등학교 수준으로 치우치게 옮겼다. 이 판독은 블라인드 전문 번역 평가가 아니다.
- 실제 Bergamot 출력에 앱 후처리를 적용해 Al Basrah의 Airport Terminal 이름과 다음 문장의 관용구가 모두 복원됨을 확인했다. 별도 금지 문장과 불확실성 문장도 의미를 유지했다. 인위적으로 부정을 누락한 모델 출력을 후처리에 넣으면 기존 누락 경고가 발생했다. [앱 용어 복원·경고 코드](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/caption_rules.py)

### Inferences

- 영어→한국어 CPU용으로 선택 설치하는 베타 후보로 가장 직접적이다. 한국어 발화나 다른 자막 언어에는 기존 경로가 필요하다. 최초 모델 선택, 용량 표시 및 SBOM에는 Node·WASM·가중치 각각을 등록해야 한다. [현재 카탈로그](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/models.json)

### Gaps

- 파일 재생 고정 구간 기준으로 검증했다. 실게임 FPS·1% low, 화자 중첩·배경음, 장시간 운용, 여러 보이스채팅 장치에서의 유실 확률 및 NVIDIA·Radeon의 같은 조합은 미측정이다. CPU 단계만 바뀐 측정으로 RTX 5070 게임 FPS 개선량을 계산할 수 없다.

## NPU를 같이 지원할 수 있는가

### Takeaway

Windows NPU에는 공급자와 CPU 모델별 런타임·그래프 호환 검증이 필요하다. 이번 Windows 시험에서 바로 확인한 것은 CPU 경로다.

### Cited Findings

- AMD Ryzen AI의 Windows Vitis AI 실행 제공자는 NPU를 내장한 Ryzen AI와 해당 소프트웨어를 요구하며 ONNX 그래프 및 양자화 조건이 있다. Qualcomm QNN Windows 온디바이스 경로는 ARM64용이다. [AMD 실행 제공자](https://onnxruntime.ai/docs/execution-providers/Vitis-AI-ExecutionProvider.html) · [Qualcomm 실행 제공자](https://onnxruntime.ai/docs/execution-providers/QNN-ExecutionProvider.html)

### Inferences

- NPU는 사용자가 RTX 5070을 장착했다는 정보만으로 활성화할 수 없다. NPU 탑재 CPU 실기에서 ASR 인코더·디코더 지원, CPU에 남은 연산 및 전체 자막 지연을 확인한 뒤 선택지에 포함하는 것이 타당하다.

### Gaps

- 본 시험기의 NPU 가속, 이 모델들의 NPU용 패키지, Radeon 내장 GPU와 NPU의 속도 차이를 확인하지 않았다.
