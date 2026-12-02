# 한국어 음성을 영어로 직접 번역하는 경로

## 기존 Whisper를 한 번만 실행하면 얼마나 절약되는가?

### 결론

Windows 10 x64의 Ryzen 7 5800H에서 모델 파일을 추가하지 않고 다국어 Whisper의 영어 직접 번역을 실행했다. 현행 방식과 같은 크기의 Whisper를 쓰면 프로세스 최대 작업 집합을 약 670 MiB 줄였지만, 네 개 합성 문장의 핵심 의미가 더 많이 누락됐다. [실험 코드와 평가 항목](direct_benchmark.py) · [배포 앱의 기존 엔진](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/engine.py)

### 근거

Microsoft Heami Desktop으로 미리 정한 한국어 문장 4개를 음원 4개로 합성했다. 합계 16.455초다. 모델과 경로마다 별도 프로세스에서 CPU INT8, CTranslate2 2스레드, 빔 1, 앱과 같은 VAD·발화 독립 설정으로 실행했다. 표의 경과 시간과 CPU 시간은 네 음원 전체를 한 번 예열하고 세 차례 반복한 중앙값이다. Windows의 `PeakWorkingSetSize`는 로드·예열을 포함해 프로세스가 관찰한 최대 상주 메모리다. [재현 코드](direct_benchmark.py) · [작업 집합 지표 정의](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters)

| 음성 모델 | 한국어→영어 경로 | 4개 경과 시간 | CPU 시간 | 최대 작업 집합 | 의미 보존 |
|---|---|---:|---:|---:|---:|
| tiny | 한국어 전사 후 NLLB | 4.164초 | 7.609초 | 939 MiB | 6/8 |
| tiny | Whisper 영어 직접 번역 | 1.649초 | 2.750초 | 267 MiB | 0/8 |
| base | 한국어 전사 후 NLLB | 5.958초 | 10.609초 | 1,014 MiB | 7/8 |
| base | Whisper 영어 직접 번역 | 3.292초 | 5.703초 | 343 MiB | 3/8 |

사람이 확인한 의미 항목은 도서관 폐관·금요일·오후 5시, 내일 아침 출발·비가 오지 않는 조건, 3분대 미도착, 목소리가 들림·화면이 보이지 않음이다. 실험 전에 9개를 정했으나 한국어 음성 “이 분대”가 지시사와 숫자 2로 모두 해석될 수 있어 “2분대가 먼저 도착함”을 네 경로 모두에서 제외했다. 기계번역 점수나 실제 사용자 정확도의 추정치로 해석할 수 없다. tiny 직접 번역은 날씨 조건과 장소·시간 등을 놓쳤다. base 직접 번역은 금요일·비가 오지 않는 조건·화면을 볼 수 없음을 보존했지만 도서관 폐관은 사건 발생으로, 출발은 추운 날씨로 바꾸었다. base 전사 후 번역은 목소리가 들린다는 내용을 소리가 커진다는 뜻으로 바꿨다. [시험 문장·설정](direct_benchmark.py)

### 해석

2스레드 한국어→영어의 직접 번역은 tiny에서 60%, base에서 45%가량 추론 시간이 줄었다. 영문 자막에 중요한 시간·장소·부정과 조건이 빠진 만큼 이번 설정을 저사양 기본 경로로 채택하기 어렵다. [실험 코드](direct_benchmark.py)

### 남은 확인

실사용 한국어 게임 음성, 여러 화자, CUDA·Radeon, 게임 FPS는 이번 비교에서 측정하지 않았다. small 직접 번역의 품질도 확인이 필요하다. [시험 조건](direct_benchmark.py)

## 현재 앱의 언어·원문 자막과 호환되는가?

### 결론

영어 이외 음성→영어 방향 전용으로 실험할 수 있다. 현재 앱처럼 원어와 영어 자막을 함께 제공하거나 한국어 원문의 분대 번호를 확인하려면 단일 직접 번역의 출력만으로는 부족하다. [OpenAI Whisper 공식 문서](https://github.com/openai/whisper#command-line-usage) · [앱의 한국어→영어 교정](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/caption_rules.py)

### 근거

Whisper 다국어 tiny/base/small은 영어로 번역하는 작업을 지원한다. 영어 전용 `.en` 모델과 번역용 학습을 하지 않은 large-v3-turbo는 이 후보에서 제외한다. Whisper의 직접 번역으로 영어 음성→한국어 자막을 생성할 수 없다. [OpenAI 모델·언어 안내](https://github.com/openai/whisper#available-models-and-languages)

현재 앱은 한국어 전사를 원문으로 표시하고, 밀리터리 모드에서 해당 원문과 영어 결과를 비교하여 분대 번호를 교정하고 수량 경고를 만든다. 모델 설치 계획은 모든 경로에서 NLLB를 공통 모델로 포함한다. 직접 경로를 배포하면서 630,019,737바이트의 NLLB 다운로드를 실제로 생략하려면 모델 관리자·설치 및 시작 조건도 함께 바꿔야 한다. [엔진](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/engine.py) · [교정](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/caption_rules.py) · [설치 계획](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/models.py) · [파일 크기](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/models.json)

### 해석

원문이 필요한 경우에는 한국어 전사와 영어 번역을 따로 디코딩하는 설계가 필요하다. CTranslate2는 Whisper encoder 출력을 입력으로 받는 생성 API를 공개하므로, 동일 음성을 한 번 인코딩한 뒤 두 디코더 프롬프트를 실행하는 방식은 후속 후보이다. 단일 패스에서 얻은 절감 수치를 두 출력 모드에 적용할 수 없다. [CTranslate2 Whisper API](https://opennmt.net/CTranslate2/python/ctranslate2.models.Whisper.html)

### 남은 확인

일본어·중국어 입력과 인코더 공유를 구현한 이중 출력은 별도로 검증해야 한다. [CTranslate2 Whisper API](https://opennmt.net/CTranslate2/python/ctranslate2.models.Whisper.html)

## 방향별 경량 번역 모델을 추가하는 편이 나은가?

### 결론

한국어→영어용 HPLT Bitextor tiny는 별도 검증할 만한 경량 텍스트 번역기다. 2026년 1월의 TranslateGemma는 품질 비교 후보지만 작은 메모리와 최소 다운로드를 목표로 한 현행 NLLB 대체 우선순위는 낮다. [HPLT 한국어 모델](https://github.com/hplt-project/bitextor-mt-models/tree/main/kor-eng) · [Google TranslateGemma 발표](https://blog.google/innovation-and-ai/technology/developers-tools/translategemma/)

### 근거

HPLT의 한국어→영어 학생 모델은 17M 매개변수이며 공식 ZIP이 16,094,837바이트다. 연구진은 FLORES-200 devtest에서 교사 27.7 BLEU, 학생 19.5 BLEU를 보고했다. ZIP 안에서 8비트 Marian 모델·공유 SentencePiece 어휘·단어 후보표·설정·셸 스크립트를 확인했다. [HPLT 모델 카드 및 다운로드](https://github.com/hplt-project/bitextor-mt-models/tree/main/kor-eng) · [HPLT 평가 보고서](https://hplt-project.org/HPLT_D5_2_Report_on_Evaluation_of_trained_model.pdf)

Google TranslateGemma의 최소 공개 크기는 4B다. 공식 4B safetensors 가중치 2개만 합쳐 8,600,277,880바이트이며 토크나이저·런타임은 별도다. 이 수치는 공식 원본 크기이며 양자화 파생 배포본 또는 실행 메모리와 구분한다. [모델 카드](https://huggingface.co/google/translategemma-4b-it) · [파일 목록](https://huggingface.co/google/translategemma-4b-it/tree/main)

### 해석

HPLT는 한국어 원문 표시와 기존 후처리를 유지할 수 있는 선택지다. HPLT가 권하는 실행 환경은 Marian이며 현재 NLLB용 CTranslate2 파일과 형식이 다르다. 지난 실험에서 쓰인 Bergamot WASM 또는 Windows 네이티브 Marian과 호환되는지, 분대 번호·부정·시간을 보존하는지 확인하는 편이 먼저다. [HPLT 실행 방법](https://github.com/hplt-project/bitextor-mt-models/tree/main/kor-eng)

### 남은 확인

HPLT 한국어 모델 카드에는 명시적인 모델 재배포 허가 조건이 적혀 있지 않고, 확인한 ZIP에도 라이선스 파일이 없었다. Windows 통합과 게임 품질은 이번 실험에서 측정하지 않았다. TranslateGemma 양자화본의 실제 CPU 속도도 측정하지 않았다. [HPLT 한국어 모델](https://github.com/hplt-project/bitextor-mt-models/tree/main/kor-eng) · [Google 모델 카드](https://huggingface.co/google/translategemma-4b-it)
