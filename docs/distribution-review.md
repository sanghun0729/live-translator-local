# Windows v0.17.0 배포 고지와 소스

[제3자 고지](../THIRD-PARTY.txt)와 [원문](../notices)은 앱에 포함됩니다. 메인 창의 라이선스 버튼에서 고지와 소스 다운로드 주소를 확인할 수 있습니다. 이 문서는 배포 파일과 원 배포처를 대조한 기록입니다.

## v0.17.0 선택 구성

- TinyASR 영어 팩과 감지 모델, WebAssembly 실행 파일은 사용자가 선택한 경우에만 원 배포처에서 다운로드합니다. [고정 버전과 해시](../models.json), [엔진 소스](https://github.com/dkaraush/tinyasr/tree/39021c5372df3d311c9968583c60331e03ab097b), [모델](https://huggingface.co/TelegramMessenger/TinyASR/tree/7a22af6ecb5b28aab96afb92be6b528b079a4d7d), [라이선스](../notices/TinyASR.txt)를 확인하세요.
- 배포 ZIP에는 연동 코드와 고지문이 들어 있습니다. TinyASR 실행 파일, 모델, 개인 빌드 DLL은 제외합니다. 게임용 번역 규칙은 [기준 커밋](../desktop/squad-sync.json)을 SBOM에 기록합니다.

## v0.16.0의 기본 엔진 변경

- 기존 기본 엔진 배포 파일에는 PyAV 16.0.1이 들어 있었습니다. v0.16.0부터는 기본 엔진 28개를 [파일별로 고정한 목록](../engine-windows.json)에 따라 사용자의 PC에서 PyPI로부터 직접 받습니다. SHA-256과 크기를 대조한 뒤 로컬에서 설치합니다. 기존 설치가 맞으면 다시 받지 않습니다.
- 이전 휠에서 개별 원문 파일을 찾기 어려웠던 CTranslate2, flatbuffers, sentencepiece, tokenizers의 해당 버전 라이선스를 추가했습니다. 전용 Python의 LICENSE.txt와 Tk 고지를 유지하고 Tcl과 OpenSSL 원문도 별도로 제공합니다.
- [SBOM](../sbom.cdx.json)에 배포 파일 해시, 기본 엔진 원본 주소, 선택 무전 구성과 별도 승인 모델이 포함됩니다. SBOM과 고지는 역할이 달라 둘 다 제공합니다.

## FFmpeg와 외부 코덱

[소스 ZIP 받기](https://github.com/sanghun0729/live-translator-local/releases/download/v0.17.0/media-sources.zip) · [소스 목록과 SHA-256](../desktop/media-sources.json) · [실제 빌드 설정](../notices/FFmpeg-configure.txt)

v0.15.0의 avcodec DLL과 검사한 PyAV Windows 휠의 파일이 같았습니다. DLL의 avcodec_license() 결과는 LGPL version 3 or later입니다. [PyAV 16.0.1의 빌드 지정](https://github.com/PyAV-Org/PyAV/blob/v16.0.1/scripts/ffmpeg-latest.json)이 가리키는 [빌드 코드](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0-2/scripts/build-ffmpeg.py)는 x264와 x265를 사용합니다. [상위 프로젝트의 패치](https://github.com/PyAV-Org/pyav-ffmpeg/blob/8.0-2/patches/ffmpeg.patch)도 확인했습니다. 전체 파일에 DLL의 LGPL 표시만 적용하지 마세요. 재배포 시 [FFmpeg 안내](https://ffmpeg.org/legal.html)와 구성별 조건을 검토해야 합니다.

소스 묶음에는 빌드에 지정된 FFmpeg 8.0, x264, x265 등 19개 원본 압축 파일과 PyAV 및 pyav-ffmpeg의 태그별 소스 2개가 있습니다. 후자에 Windows 워크플로, 빌드 명령, 패치가 들어 있습니다. 각 구성의 저작권과 조건은 원본에 보존했습니다. 원본 해시와 빌드 자료를 대조했으며 전체 휠의 바이트 단위 재빌드까지 검증한 것은 아닙니다.

저장소에서 `py -3.12 desktop/media_sources.py`를 실행하면 고정한 원본을 가져와 해시를 확인하고 dist/media-sources.zip을 만듭니다. 앱이 실행 중 이 묶음을 다운로드하지 않습니다.

## 재배포 시 확인할 사항

- 이 고지는 각 제3자 구성에 적용됩니다. 프로젝트 전체에 별도의 오픈소스 라이선스를 부여하지 않습니다. Windows 런타임의 재배포에는 [Microsoft 사용 조건](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files)이 적용됩니다.
- 개인용 폴더와 전용 규칙, 승인 모델, 프로필, 녹음, 토큰, 설정, 로그는 Git과 릴리스에서 제외합니다. 기존 폴더를 가져오는 기능은 사용자 PC에서만 작동합니다.

## 앱에서 직접 받는 선택 구성

- [Hy-MT3 1.8B GGUF](https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/blob/main/LICENSE.txt)는 Apache 2.0, [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/b13598/LICENSE)는 MIT, [Whisper large-v3-turbo 변환본](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo)은 MIT로 표기됩니다. 모델과 [실행 파일](https://github.com/ggml-org/llama.cpp/releases/tag/b13598)은 사용자가 선택하면 원 배포처에서 받습니다. 바이너리 안의 OpenMP 등 부속 라이브러리 조건도 유지해야 합니다.
- NVIDIA는 별도 선택 항목입니다. [CUDA 이용 조건](https://docs.nvidia.com/cuda/eula/index.html)과 cuDNN 조건을 확인하고 별도 검토 없이 NVIDIA 파일을 릴리스에 합치지 마세요.
- [Pocket TTS](https://huggingface.co/kyutai/pocket-tts)는 CC BY 4.0 표기와 별개로 Hugging Face 계정 정보 공유와 접근 조건 동의가 필요합니다. 승인 파일은 사용자가 직접 지정합니다. 실행 환경은 PyPI와 PyTorch에서 받습니다. 앱에서는 본인 음성만 허용하며 사칭과 기만 용도로 사용하지 않습니다. 재배포 시 출처, 변경 사항, 라이선스와 접근 조건을 함께 검토하세요.
- 일반 번역용 [NLLB](https://huggingface.co/facebook/nllb-200-distilled-600M)는 CC BY-NC 4.0이며 모델 카드는 연구용으로 명시합니다. 무료 제공만으로 비상업 조건이 충족된다고 단정할 수 없습니다. 상업적 이용이나 제품 배포에는 별도 검토가 필요합니다. 무전 번역은 NLLB 없이 설치할 수 있습니다.

## 빌드 검수

기본 설치에는 무전 코드와 공개 다운로드 목록만 추가됩니다. 무전 전용 모델과 실행 파일은 포함되지 않습니다. radio/downloads.json은 공식 URL, 버전, 크기, SHA-256을 고정합니다. 패키지 설치에는 검증한 휠만 넘기고 인터넷 인덱스 조회와 추가 의존성 해석을 끕니다. 릴리스 빌드가 생성하는 SBOM에는 무전 다운로드 52개와 별도로 등록하는 Pocket 모델을 선택 구성으로 기재합니다.

업데이트할 때는 원 배포처와 이용 조건을 다시 확인하고 고정 목록, 실제 설치 파일, SBOM을 함께 대조하세요. 설치 테스트는 빈 계정으로 시작해 무전 기능을 켜기 전의 네트워크와 장치 접근 여부, 취소, 복구, 구성 제거 후 공용 모델 및 프로필 보존을 확인합니다.
