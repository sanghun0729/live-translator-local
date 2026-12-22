# Windows 공개 배포 전 점검

검토 범위는 v0.15.0의 로컬 배포 파일과 한→영 무전 기능을 포함한 시험 빌드입니다. 소스와 패키지에 대한 기술 점검이며 법률 의견이나 배포 승인을 대신하지 않습니다.

## 공개 전에 해결할 항목

| 대상 | 확인한 내용 | 공개 전 조치 |
| --- | --- | --- |
| 기본 엔진의 FFmpeg | 두 engine-win-x64.zip 모두 PyAV 16.0.1 휠의 avcodec DLL이 검사한 DLL과 바이트 단위로 일치합니다. avcodec_license()의 결과는 LGPL version 3 or later입니다. PyAV의 BSD 표기만으로는 포함된 DLL의 조건을 알 수 없습니다. | [FFmpeg 배포 안내](https://ffmpeg.org/legal.html)에 따라 바이너리와 일치하는 소스, 적용한 변경과 빌드 설정, 라이선스와 사용자 고지를 확인하고 소스 제공 경로를 마련하세요. 외부 코덱도 별도로 확인하세요. 현재 배포 자료에서 이 경로를 확인하지 못했습니다. |
| 기본 엔진의 제3자 고지 | 휠 28개 중 CTranslate2 4.6.3, flatbuffers 25.12.19, sentencepiece 0.2.1, tokenizers 0.23.3에는 파일명에 LICENSE, COPYING 또는 NOTICE가 붙은 파일이 없습니다. 메타데이터 안의 문구까지 빠졌다는 의미는 아닙니다. | 버전별 원문과 포함된 네이티브 라이브러리의 저작권·고지를 확인하고 부족한 내용을 배포 파일에 보충하세요. SBOM은 구성 목록입니다. |
| 소스와 Windows 런타임 | 저장소 최상위의 프로젝트 라이선스가 없습니다. 이전에 이식한 코드, 용어 자료, 아이콘 등의 공개 권한은 코드 검사만으로 확정할 수 없습니다. 빌드는 Visual Studio의 CRT DLL을 포함합니다. | 권리자가 공개 범위와 사용 조건을 정하고 [Microsoft 재배포 목록과 사용 자격](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files)을 확인하세요. 기존 Python LICENSE.txt와 제3자 고지를 유지하세요. |
| 비공개 구성 | 기존 폴더 가져오기는 해시로 검증한 사용자 보유 자료를 로컬에서 읽습니다. 기존 개인용 서버 코드와 용어집은 공개용 번역 경로에 필요하지 않습니다. | 설치 폴더 전체, 원본 ZIP, Pocket 승인 파일, 프로필, 녹음, 설정, 토큰, 로그는 게시하지 마세요. 실제 배포 ZIP과 증분 ZIP을 각각 열어 구성 목록을 대조하세요. |

## 앱에서 직접 받는 선택 구성

- [Hy-MT3 1.8B GGUF](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/blob/main/LICENSE.txt)는 Apache 2.0, [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/b13598/LICENSE)는 MIT, [Whisper large-v3-turbo 변환본](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo)은 MIT로 표기됩니다. 모델과 [실행 파일](https://github.com/ggml-org/llama.cpp/releases/tag/b13598)은 사용자가 선택하면 원 배포처에서 받습니다. 바이너리 안의 OpenMP 등 부속 라이브러리 조건도 유지해야 합니다.
- NVIDIA는 별도 선택 항목입니다. [CUDA 이용 조건](https://docs.nvidia.com/cuda/eula/index.html)과 cuDNN 조건을 확인하고 별도 검토 없이 NVIDIA 파일을 릴리스에 합치지 마세요.
- [Pocket TTS](https://huggingface.co/kyutai/pocket-tts)는 CC BY 4.0 표기와 별개로 Hugging Face 계정 정보 공유와 접근 조건 동의가 필요합니다. 승인 파일은 사용자가 직접 지정합니다. 실행 환경은 PyPI와 PyTorch에서 받습니다. 서비스에서는 본인 음성만 허용하며 사칭과 기만 용도로 사용하지 않습니다. 재배포 시 출처, 변경 사항, 라이선스와 접근 조건을 함께 검토하세요.
- 일반 번역용 [NLLB](https://huggingface.co/facebook/nllb-200-distilled-600M)는 CC BY-NC 4.0이며 모델 카드는 연구용으로 명시합니다. 무료 제공만으로 비상업 조건이 충족된다고 단정할 수 없습니다. 상업적 이용이나 제품 배포에는 별도 검토가 필요합니다. 무전 번역은 NLLB 없이 설치할 수 있습니다.

## 빌드 검수

기본 설치에는 무전 코드와 공개 다운로드 목록만 추가됩니다. 무전 전용 모델과 실행 파일은 포함되지 않습니다. radio/downloads.json은 공식 URL, 버전, 크기, SHA-256을 고정합니다. 패키지 설치에는 검증한 휠만 넘기고 인터넷 인덱스 조회와 추가 의존성 해석을 끕니다. 릴리스 빌드가 생성하는 SBOM에는 무전 다운로드 52개와 별도로 등록하는 Pocket 모델을 선택 구성으로 기재합니다.

업데이트할 때는 원 배포처와 이용 조건을 다시 확인하고 고정 목록, 실제 설치 파일, SBOM을 함께 대조하세요. 설치 테스트는 빈 계정으로 시작해 무전 기능을 켜기 전의 네트워크와 장치 접근 여부, 취소, 복구, 구성 제거 후 공용 모델 및 프로필 보존을 확인합니다.
