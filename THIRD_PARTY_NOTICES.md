# 제3자 구성요소 고지

ALTools Ad Blocker v2.0.1.15의 자체 코드 이용 조건은 루트 `LICENSE`에 있습니다. 아래 제3자 구성요소에는 각각의 원래 라이선스가 적용됩니다. 제3자 명칭은 구성 설명을 위한 것이며 이 유틸리티의 승인·후원을 뜻하지 않습니다. 원문은 `licenses/`에 함께 제공합니다.

## 포함 구성과 확인 근거

이전 v2.0.1.14 EXE를 기준으로 확인한 고지이며, 후보 v2.0.1.15의 내장 바이너리 목록을 대조했습니다. pywin32 네이티브 모듈 세 개와 psutil 네이티브 모듈은 로컬 설치 배포본과 바이트가 일치합니다.

| 구성 | 확인된 버전/범위 | 조건 및 동봉 원문 |
| --- | --- | --- |
| CPython 및 표준 라이브러리 | Python 3.14.7, python314.dll 및 확장 모듈 | PSF 및 포함 구성별 조건. `PYTHON-WINDOWS-LICENSE.txt`, `PYTHON-THIRD-PARTY-LICENSES.rst.txt` |
| pywin32 | 312, win32api·win32evtlog·pywintypes 및 관련 Python 모듈 | Win32 원문, `PYWIN32-LICENSE.txt` |
| psutil | 내장 코드 7.2.2, 네이티브 모듈 해시 일치 | BSD-3-Clause, `PSUTIL-LICENSE.txt` |
| PyInstaller 부트로더·로더 | 6.22.3 설치 환경/빌드 자료와 대응, 정확한 빌드 버전 자체 기록은 없음 | GPL-2.0-or-later 및 Bootloader Exception, `PYINSTALLER-COPYING.txt` |
| PyInstaller 런타임 훅·보조 런타임 | inspect, tkinter 등의 포함 훅 | Apache-2.0. 위 COPYING의 설명 및 CPython 원문에 동봉된 Apache-2.0 전문 |
| Tcl / Tk | DLL 버전 9.0.4 | Tcl/Tk 허용적 조건, `TCL-LICENSE.txt`, `TK-LICENSE.txt` |
| OpenSSL | DLL 버전 3.5.7 | Apache-2.0, `OPENSSL-LICENSE.txt`. Copyright 1998–2026 The OpenSSL Authors. All rights reserved. |
| LibTomMath | 포함 libtommath.dll, 별도 DLL 버전 메타데이터 없음 | Tcl 9.0.4 소스 의존성의 LibTom 조건, `LIBTOMMATH-LICENSE.txt` |
| libffi | CPython 3.14.7 빌드 명세 3.4.4 | MIT 형태 조건, `PYTHON-WINDOWS-LICENSE.txt`에 전문 포함 |
| liblzma (XZ Utils) | CPython 빌드 명세 xz 5.2.5 | public domain, `XZ-COPYING.txt`. This software includes code from XZ Utils <https://tukaani.org/xz/>. XZ 명령줄 도구는 배포하지 않음 |
| zlib-ng | CPython 빌드 명세 2.2.4 | zlib 조건, `ZLIB-NG-LICENSE.txt` |
| zlib | 포함 zlib1.dll 버전 1.3.2 | zlib 조건, `ZLIB-LICENSE.txt` |
| bzip2 / libmpdec / Zstandard 등 Python 포함 코드 | Python 확장 및 런타임에 포함된 구성 | 각 조건은 동봉 Python 원문에 포함. bzip2 전용 조건, libmpdec BSD 형태, Zstandard BSD 조건 등 원문 참조 |
| Microsoft VC 런타임 및 컴파일러 지원 코드 | VCRUNTIME140.dll, VCRUNTIME140_1.dll 및 Python 바이너리에 포함 | `PYTHON-WINDOWS-LICENSE.txt`의 Windows binary build 추가 조건, 루트 LICENSE 7항 |

PyInstaller 부트로더 예외와 포함 런타임 훅의 조건은 동봉 COPYING 원문을 참조하세요.

CPython은 별도로 수정하지 않고 런타임과 필요한 모듈을 결합했습니다. 공식 원문 내 원저작자·면책·허가 조건을 보존합니다. 자체 무료 이용 조건은 각 제3자 원문이 부여하는 권리를 제한하지 않습니다.

## 원문 출처

Python Windows 배포본의 `LICENSE.txt`와 3.14.7 동봉 문서의 `license.rst.txt`, psutil 설치본의 LICENSE, PyInstaller 설치본의 COPYING.txt를 그대로 복사했습니다. pywin32 Win32 원문은 [pywin32 312](https://pypi.org/project/pywin32/312/)의 로컬 설치 배포본에서 복사했습니다. 다음은 기존에 수집한 나머지 원문의 출처입니다.

- [CPython 3.14.7 고정 의존성 명세](https://github.com/python/cpython/blob/v3.14.7/PCbuild/get_externals.bat)
- [Tcl 9.0.4](https://github.com/tcltk/tcl/blob/core-9-0-4/license.terms)
- [CPython 의존성 Tk 9.0.4.1](https://github.com/python/cpython-source-deps/blob/tk-9.0.4.1/license.terms)
- [CPython Tcl 의존성의 LibTomMath](https://github.com/python/cpython-source-deps/blob/tcl-9.0.4.0/libtommath/LICENSE)
- [OpenSSL 3.5.7](https://github.com/openssl/openssl/blob/openssl-3.5.7/LICENSE.txt)
- [XZ 5.2.5](https://github.com/python/cpython-source-deps/blob/xz-5.2.5/COPYING)
- [zlib-ng 2.2.4](https://github.com/python/cpython-source-deps/blob/zlib-ng-2.2.4/LICENSE.md)
- [zlib 1.3.2](https://github.com/madler/zlib/blob/v1.3.2/LICENSE)
