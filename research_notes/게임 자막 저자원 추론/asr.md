# 다국어 CPU 음성 인식

## 어떤 후보를 실제로 연결할 수 있나

### 결론
Windows x64의 전용 CPython 3.12 프로세스에서 sherpa-onnx 2.0.3과 SenseVoice Small INT8 다국어 원본을 오프라인으로 실행했다. 비자기회귀식 인코더와 CTC 탐욕 디코딩으로 영어·한국어를 하나의 모델에서 인식한다. 2024년 7월 공개된 모델이며 이번 프로젝트에서 처음 시험했다. [원 모델 카드](https://huggingface.co/FunAudioLLM/SenseVoiceSmall) · [sherpa-onnx 공식 문서](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html)

### 확인한 사실
- 원본 변환 리비전 `2365baeacb507f821a0c8120fcee3d484dba7a07`의 ONNX와 토큰 파일 합계 239,549,735바이트. 현재 다국어 Whisper tiny 패키지 78,205,610바이트의 약 3.06배다. 실험 다운로드에서 원본 ONNX SHA-256 `c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51`와 토큰 SHA-256 `f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc`를 확인했다. CPU용 Python 바인딩 2,474,655바이트와 코어 wheel 17,216,593바이트를 별도 설치했다. [변환 파일](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/tree/2365baeacb507f821a0c8120fcee3d484dba7a07) · [현재 카탈로그](../../models.json) · [Windows 바인딩](https://pypi.org/project/sherpa-onnx/2.0.3/#files) · [Windows 코어](https://pypi.org/project/sherpa-onnx-core/2.0.3/#files)
- 원본 변환물의 LICENSE는 FunASR로 안내한다. 모델 카드가 지정한 FunASR Model Open Source License Agreement v1.1은 사용·복사·수정·공유 시 출처와 저자 표시, 관련 모델 이름 유지를 요구한다. 앱에 추가하면 원 모델 및 변환자 표기, 라이선스 전문 링크와 고정 리비전, 선택적 구성요소 SBOM을 갖출 수 있다. NLLB 번역 모델에는 별도의 CC BY-NC 4.0 조건이 적용된다. [변환물 LICENSE](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/blob/2365baeacb507f821a0c8120fcee3d484dba7a07/LICENSE) · [모델 약관](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE) · [sherpa-onnx 소프트웨어](https://github.com/k2-fsa/sherpa-onnx/blob/master/LICENSE) · [NLLB](https://huggingface.co/facebook/nllb-200-distilled-600M)
- 2025년 9월판 ONNX는 광둥어 WSYue-ASR 파인튜닝 모델에서 변환했다. 파일명에는 영어·한국어가 남아 있지만 일반 다국어 후속판으로 취급하기 어렵다. [변환자 설명](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09/blob/355f4d4884d8afd08aef04b9007a8556d7b463b2/README.md) · [파인튜닝 원본](https://huggingface.co/ASLP-lab/WSYue-ASR)

### 추론과 미확인 사항
언어가 같은 동안 인식기 한 개만 유지하는 CPU 옵션으로 연결할 수 있다. 이 시험은 공개 wheel을 격리 경로에서 사용한 것이다. 설치기의 다운로드 동의·손상 복구, 서로 다른 PC, GPU 백엔드는 별도 검증이 필요하다.

## 같은 음원을 쓰면 시간과 정확도가 얼마나 달라지는가

### 결론
원본 SenseVoice는 게임 구간에서 tiny와 영어 단어 오류 수가 같았고, ASR 벽시계 시간과 프로세스 CPU 시간을 각각 49%, 47% 줄였다. 영어 프로세스 최대 working set은 95.9 MiB 늘었다. 수치는 ASR 시간이며, 조용한 합성 발화의 한국어 CER는 띄어쓰기를 제외한다. [시험 음원과 이전 평가](../../reports/게임%20자막%20모델%20비교.md) · [실측 원시 수치](asr-results.json)

### 확인한 사실

| 조건 | 게임 59단어 | 면접 71단어 | 일반 합성 영어 13단어 | 합성 한국어 16글자 | 영어 프로세스 최대 working set |
|---|---|---|---|---|---|
| Whisper tiny INT8 | 1.429초 · 8개 | 1.360초 · 8개 | 0.422초 · 0개 | 0.386초 · 0개 | 267.7 MiB |
| SenseVoice 다국어 INT8 | 0.731초 · 8개 | 0.784초 · 6개 | 0.211초 · 0개 | 0.177초 · 0개 | 363.6 MiB |
| SenseVoice 광둥어 파생 INT8 | 0.756초 · 22개 | 0.845초 · 17개 | 0.276초 · 0개 | 0.180초 · 14개 | 360.8 MiB |

- Ryzen 7 5800H, Windows x64, Python 3.12, CPU 2스레드. 각 프로세스는 affinity mask 5로 고정했다. 16 kHz mono float32의 동일한 전처리 구간을 그대로 사용했다. 게임 19.02초와 면접 20.62초는 각각 3구간, 합성 영어 5.614초와 한국어 4.474초는 각각 1구간이다. 각 사례 1회 예열 후 3회의 구간 합계 중앙값이다. 영어/한국어와 모델마다 별도 프로세스에서 최초 로드 포함 최대 working set을 Windows GetProcessMemoryInfo로 얻었다. 게임 구간 프로세스 CPU 시간은 tiny 2.766 CPU초, 원본 1.453 CPU초였다. 영어 인식기 생성은 tiny 0.218초, 원본 1.531초였다. [실측 원시 수치](asr-results.json)
- tiny는 앱과 같은 CPU INT8, 게임 beam 3, 나머지 beam 1, 기존 VAD를 사용했다. SenseVoice는 CPU greedy, 언어 명시, ITN 켬. 벤치마크는 첫 ASR 통과를 비교하며 군사용 문맥 재인식·번역·화면 표시·오디오 수집을 제외했다. 영어는 소문자·구두점 정리, 축약어 유지, 숫자 3을 three로 통일한 단어 편집 거리다. 기존 규칙대로 4와 four는 다르게 센다. 면접 참조는 자동 자막으로, 음성은 끝 문장 중간에서 잘린다. 한국어는 한글 음절·영숫자만 남긴 문자 편집 거리다. [기존 자료](../../reports/게임%20자막%20모델%20비교.md) · [실측 원시 수치](asr-results.json)

### 추론과 미확인 사항
짧은 두 영어 음원과 합성 한국어 한 문장 결과로 일반 한국어 정확도, 여럿이 겹쳐 말하는 무전, 게임 FPS·1% low 또는 종단 번역 지연을 추정할 수 없다. 게임 구간은 기존 시스템 개선에도 썼다. 이어지는 검증은 신규 화자·거점명·분대 번호·부정문과 실제 게임 부하로 하는 편이 좋다.

## 게임 자막에 넣을 때 무엇이 달라지나

### 결론
원본 SenseVoice의 같은 WER 안에도 점령 동사와 발화 화자 오류가 포함됐다. 발화가 끝난 후 한 번 확정하는 인식기 교체 후보이며, 현재 자막 품질을 보존하는지는 문장별로 따로 검증해야 한다. [실측 결과](asr-results.json) · [현재 자막 처리](../../engine.py)

### 확인한 사실
- 사용자가 준 게임 대본과 대조하면 원본 SenseVoice는 첫 거점 점령 동사를 유지·보유를 뜻하는 동사로 인식했다. 현재의 `cut` 계열 오류 재확인 조건이 작동하지 않는다. 플랜 B가 없다는 부정은 남았으나 작전 계획의 명사와 전부를 거는 관용구가 훼손됐다. 벽·거점에 도달하지 못한다는 대목은 대체로 남았고, 점령을 저지한다는 목적은 빠졌다. 마지막 범위 피해 표현은 남았지만 1인칭 도입은 손상됐다. [기준 게임 구간](https://www.youtube.com/watch?v=TCOkQw0CEDI&t=15s) · [문맥 재인식 조건](../../game_phrases.py)
- 한국어 합성 음성에서 원본은 음절은 모두 맞혔지만 어절을 잘못 나눴다. 공백·문장부호를 지우면 이 문제가 CER에 나타나지 않는다. 영어 의미, 숫자 띄어쓰기와 분대·목표 명칭을 한국어→영어 자막에서 재검증할 필요가 있다. [실측 원시 수치](asr-results.json) · [현재 언어별 번역](../../engine.py)

### 추론과 미확인 사항
16 kHz 음원과 기존 발화 자르기를 재사용할 수 있다. SenseVoice는 whisper식 초기 프롬프트 재인식에 직접 대응하지 않으므로 이 후크를 모델별로 나누고, 반복 구간 재인식용 토큰 수·빈 전사·잡음 처리도 실제 반환값으로 확인해야 한다. 모델 목록에는 CPU 선택형, 다운로드 용량과 약관을 명시하고 당분간 tiny를 기본값으로 유지하는 판단이 타당하다. [sherpa-onnx 구현](https://github.com/k2-fsa/sherpa-onnx/blob/master/sherpa-onnx/python/sherpa_onnx/offline_recognizer.py) · [앱 엔진](../../engine.py)

### 기존 번역기까지 연결한 결과
원본 SenseVoice 전사기를 v0.7.3의 전사 인터페이스에 연결해 게임 세 구간은 밀리터리 모드, 면접 세 구간과 한국어 한 문장은 일반 모드로 실제 자막을 생성했다. 이 확인에서는 시간을 재지 않았다. 게임 첫 자막은 적이 거점을 점령할 시점을 목표를 지킬 시점으로 바꿨다. 두 번째에서는 플랜 B·배수진·거점 점령 저지 목적을 보존하지 못했다. 마지막 자막에는 범위 피해가 들어갔지만 1인칭을 동전으로 잘못 옮겼다. 면접은 새 직장·4부·매주 팁을 표현했으나 초급을 초등급으로 옮겼고, 음원이 잘린 마지막 발화에 목적어를 임의로 채웠다. 한국어 합성 자막은 영어 인사를 중복하고 날씨 명사를 누락했다. 이 결과는 WER와 종단 자막 의미가 달라질 수 있는 구체적인 사례다. [v0.7.3 엔진](https://github.com/sanghun0729/live-translator-local/blob/v0.7.3/engine.py) · [게임·면접 시험 범위](../../reports/게임%20자막%20모델%20비교.md)
