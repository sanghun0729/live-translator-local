# Windows 배포

1. Windows x64 빌드 PC에 CPython 3.12 x64(Tk 및 ensurepip 포함), Visual Studio C++ x64 재배포 파일, .NET Framework 4.x C# 컴파일러가 있어야 한다. VERSION에 새 세 자리 버전을 기록한다.
2. 소스의 가상환경에서 `python -m unittest discover -s tests -v`를 실행한다. `py -3.12 desktop/build_windows.py`로 EXE, 프로그램·Python·기본 엔진 ZIP 3개, CycloneDX SBOM을 만든다. 기본 엔진은 engine-lock.txt의 Windows wheel을 사용한다. SBOM은 실제 완성된 파일을 기준으로 계산하므로 빌드가 끝난 후 커밋한다.
3. 해당 커밋을 가리키는 `v<VERSION>` GitHub Release를 초안으로 만들고 dist의 파일 5개를 원래 이름으로 첨부한다. GitHub에서 보고하는 SHA-256과 로컬 해시를 대조한 뒤 변경 내용을 한국어로 적고 정식 최신 릴리스로 공개한다. 기존 공개 버전의 파일 교체 대신 새 버전을 발행한다.
4. 공개 링크에서 EXE를 받아 설치 위치 선택, 패키지 다운로드, 모델 테스트를 확인한다. Discord 자료실에는 배포용 LiveTranslatorLocal.exe, GitHub Release와 SBOM 링크를 함께 올린다.
