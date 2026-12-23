# ALTools Ad Blocker v2.0.1.15

[v2.0.1.15 ZIP 다운로드](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/download/v2.0.1.15/ALTools_Ad_Blocker_v2.0.1.15.zip) · Windows 10 x64 검증 · Python 별도 설치 불필요

### 변경 사항

- 알약·알집·알씨·알캡처·알PDF·알송의 차단을 개별 설정할 수 있습니다.
- 관리 화면에서 오늘·보관 로그 누적·제품별 종료 확인 건수를 볼 수 있습니다.
- 관리 화면에서 GitHub 업데이트를 확인하고, 승인한 새 버전을 별도 폴더에 설치할 수 있습니다.

ZIP을 풀고 기존 실행본을 정상 종료한 뒤 새 EXE를 실행하세요. 공개 v2.0.1.14에서 첫 전환은 수동으로 진행합니다. 자동시작을 사용 중이고 EXE 경로가 바뀌었다면 기존 등록 경로를 확인하세요. 재부팅 뒤 자동시작과 차기 공개판을 통한 실제 업데이트 설치는 미검증입니다. 이번 후보의 실제 제품 팝업 종료 표본은 확보되지 않았습니다.

### 실제 실행 화면

v2.0.1.15 후보 EXE의 격리 시험 화면입니다. 표시된 건수는 합성 기록입니다.

![관리 화면](https://raw.githubusercontent.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/v2.0.1.15/images/v2.0.1.15-management.webp)

![제품별 통계](https://raw.githubusercontent.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/v2.0.1.15/images/v2.0.1.15-product-statistics.webp)

### 다운로드 확인

- 파일: `ALTools_Ad_Blocker_v2.0.1.15.zip` (13,076,830바이트)
- ZIP SHA-256: `576ff69829ad7249481ca9df1b9f90085967e6ad9cdfcf257e7b8e2de4738c8c`
- [사용설명서](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/blob/v2.0.1.15/USER_GUIDE_KO.md) · [라이선스](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/blob/v2.0.1.15/LICENSE) · [제3자 고지](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/blob/v2.0.1.15/THIRD_PARTY_NOTICES.md)

<div style="color:#b00020"><strong>
※ 사용 전 반드시 확인하시기 바랍니다.<br>
본 프로그램은 이스트소프트 및 알툴즈 제품의 우측 하단 팝업을 자동으로 제거하는 프로그램입니다. 광고뿐 아니라 일반 안내 및 보안 관련 알림도 표시되지 않을 수 있습니다.<br>
중요한 보안 상태, 바이러스 검사, 탐지 내역, 치료 및 업데이트 결과는 반드시 알약 본체를 직접 실행하여 확인하시기 바랍니다.<br>
본 프로그램은 백신 프로그램이 아니며 바이러스 검사 및 치료 기능을 제공하지 않습니다.
</strong></div>

## 이전 배포 안내

# ALTools Ad Blocker v2.0.1.14

알약 및 알툴즈의 우측 하단 대상 팝업을 감지해 정상 닫기를 요청하는 Windows용 프로그램입니다. 관리 화면에서 팝업 처리를 켜고 끄거나 종료 확인 기록을 볼 수 있습니다.

**[v2.0.1.14 정식 ZIP 다운로드](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/download/v2.0.1.14/ALTools_Ad_Blocker_v2.0.1.14.zip)** · [정식 Release](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/tag/v2.0.1.14)

<div style="color:#b00020"><strong>
※ 사용 전 반드시 확인하시기 바랍니다.<br>
본 프로그램은 이스트소프트 및 알툴즈 제품의 우측 하단 팝업을 자동으로 제거하는 프로그램입니다. 광고뿐 아니라 일반 안내 및 보안 관련 알림도 표시되지 않을 수 있습니다.<br>
중요한 보안 상태, 바이러스 검사, 탐지 내역, 치료 및 업데이트 결과는 반드시 알약 본체를 직접 실행하여 확인하시기 바랍니다.<br>
본 프로그램은 백신 프로그램이 아니며 바이러스 검사 및 치료 기능을 제공하지 않습니다.
</strong></div>

## 사용 방법

기존 버전에서 전환할 때는 기존 차단기의 자동시작을 해제하고 감시 프로그램을 정상 종료하세요.

1. ZIP의 압축을 풀고 `ALTools_Ad_Blocker.exe`를 실행합니다.
2. 백그라운드 실행 중 닫기 또는 최소화를 누르면 관리 화면이 트레이로 숨겨집니다. 트레이 아이콘을 더블클릭하면 다시 열립니다.
3. 로그인 때마다 실행하려면 EXE에 `--enable-startup` 옵션을 붙여 실행합니다. 이 계열의 이전 실행본을 교체할 때 같은 경로와 파일명을 사용하면 기존 자동시작 등록과 호환됩니다. 설정과 기록은 `%LOCALAPPDATA%\ALTools_Ad_Blocker_New`에 저장합니다.

종료·제거·실행 옵션은 ZIP에 동봉한 `USER_GUIDE_KO.md`에서 확인할 수 있습니다.

## 화면

![상태 및 차단 기록](images/%EC%95%8C%ED%88%B4%ED%8C%9D%EC%97%85%EB%A9%94%EC%9D%B8.webp)

![사용설명서와 붉은색 필수 안내](images/%EC%82%AC%EC%9A%A9%EC%84%A4%EB%AA%85%EC%84%9C.webp)

## 검증 범위

- Windows 10 x64에서 최종 EXE의 단독 감시·트레이·관리 화면·중복 방지·기존 설정과 기록 승계를 확인했습니다. 자동시작 등록은 확인했으며 Windows 재로그인, Windows 11·ARM·32비트는 미검증입니다.
- 동일 팝업 엔진을 사용한 이전 빌드의 12월 8일 이후 운영 로그에서 알약 3건, 알캡처 15건, 알씨 1건의 창 종료를 확인했습니다. 알씨는 수정 전에 감지 누락 1건이 있었습니다.
- 알집·알PDF·알송 및 별도 공통 팝업 호스트는 실제 표본이 없었습니다. 최종 EXE 전환 후 신규 실물 팝업도 무표본입니다.
- ZIP SHA-256 `3150ED2EAB1F9F4E0B389E31F44733C7ADF5102E37803DB6156F750430446947`
- EXE SHA-256 `128FC045B81BE572176196D994C5845D6043CBB85F632794D8E73D4C0E3CDD96`

## 라이선스 및 이전 배포

[JYrun 무료 배포 라이선스 1.0](LICENSE). ZIP에는 `THIRD_PARTY_NOTICES.md`와 제3자 라이선스 원문이 함께 들어 있습니다.

- [v2.0.1.13 공개 베타 다운로드](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/download/v2.0.1.13-beta/ALTools_Ad_Blocker_v2.0.1.13_Beta.zip) · [릴리스 안내](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/tag/v2.0.1.13-beta) · [당시 관리 화면](https://github.com/user-attachments/assets/7a9be76a-f2c4-4a80-a14a-7512f3c712fa)
- [v2.0 공개 베타](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/tag/v2.0-beta) · [전체 릴리스](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases)
- [제작자 블로그 — 하늘구름그리고별](https://blog.naver.com/asdfgh1)
