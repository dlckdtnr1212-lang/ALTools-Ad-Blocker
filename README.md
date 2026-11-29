# ALTools Ad Blocker v2.0.1.13 Beta

**알집·알씨·알캡처 등 알툴즈 광고 팝업 자동 차단 무료 프로그램**

ALTools Ad Blocker는 알툴즈 제품에서 별도로 실행되는 지원 대상 광고 팝업을 감지하고 종료하는 Windows용 유틸리티입니다. JYrun이 독립적으로 개발하며, 알툴즈 제작사의 공식 제품은 아닙니다.

## 최신 공개 베타 다운로드

**[ALTools Ad Blocker v2.0.1.13 Beta 다운로드 (ZIP, 16.42MB)](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/download/v2.0.1.13-beta/ALTools_Ad_Blocker_v2.0.1.13_Beta.zip)**

[최신 공개 베타 Release 안내](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/tag/v2.0.1.13-beta)

- 공개일: 2026년 11월 29일
- 이용 요금: 무료
- 실행 확인 환경: Windows 10 x64
- Windows 11·ARM·32비트: 미검증
- ZIP 전체 압축 해제 후 실행 / 별도 Python 설치 불필요
- 한글 사용설명서 및 제거 안내 동봉

**알약 광고 자동 제거 기능은 이번 공개 베타에서 비활성 상태이며 후속 개발 중입니다.**

![ALTools Ad Blocker 공개 베타 관리 화면 (Release 첨부 이미지)](https://github.com/user-attachments/assets/7a9be76a-f2c4-4a80-a14a-7512f3c712fa)

## 주요 기능

- 지원 대상 광고 팝업 백그라운드 감시 및 자동 종료
- Windows 로그인 자동시작 지원
- 시스템 트레이 및 관리 화면
- 광고 차단 활성화·해제 및 사용자 설정 저장
- 실제 광고 종료 성공 기록 확인
- 중복 실행 방지
- 관리창 이중 스크롤 개선

## 제품별 지원 범위

| 대상 | 현재 공개 베타의 지원 범위 |
| --- | --- |
| 알캡처 | 지정 경로의 `popats.exe` 차단 및 실제 광고 종료 성공 이력 |
| 알집·알씨 | 지정 경로의 `popats.exe` 차단 구현, 이번 버전 실사용 종료 미검증 |
| 알PDF·알송 | 지정 경로와 검증된 해시 일치 시 처리, 실제 광고 종료 미검증 |
| 알약 | 실제 광고 식별 자료 확보, 자연 광고 자동 종료 비활성 |
| ALTools 공통 홍보 | 검증된 유형에 한정, 별도 범용 차단 미지원 |
| 프로그램 내부 배너 | 미지원 |

광고 유형과 설치 경로에 따라 차단 결과가 다를 수 있으며, 팝업이 잠시 표시된 후 종료될 수 있습니다. 알툴즈 업데이트에 따라 추가 대응이 필요할 수 있습니다.

## 사용 방법

1. 최신 ZIP을 전용 폴더에 모두 압축 해제하고 동봉된 보안 검사 기록과 체크섬 자료를 확인합니다.
2. `ALTools_Ad_Blocker.exe`를 실행합니다.
3. 관리 화면에서 감시·차단 적용·로그인 자동시작 상태를 확인합니다.
4. 관리창을 닫아도 감시는 트레이에서 계속됩니다. 트레이 아이콘 또는 동봉된 `Manage.cmd`로 관리 화면을 다시 열 수 있습니다.

기존 버전을 교체할 때는 기존 관리 화면에서 자동시작을 해제하고 감시 프로그램을 종료한 뒤 신규 버전을 실행하세요. 제거 시에도 자동시작 해제와 감시 종료를 확인한 후 이 프로그램의 전용 폴더만 삭제하세요. 관리창의 X 버튼만 누르면 감시가 계속될 수 있습니다.

자세한 내용은 ZIP에 포함된 `USER_GUIDE_KO.md`와 `UNINSTALL.md`를 참고하세요.

## 보안 검사 및 파일 무결성

- Windows 10 x64 실행 확인
- 2026년 11월 29일 개발자 직접 알약 검사: 최신 EXE 탐지 0건
- Microsoft Defender 검사 미완료
- EXE 디지털 서명 없음
- 공개 ZIP 다운로드 무결성 검증 완료

| 파일 | SHA-256 |
| --- | --- |
| ZIP | `deefdc6c5cef5a2042be44ca4bcd23d09cb5ad28238cd9b25b5f621753bd739d` |
| EXE | `fb480a93f7a638604045a625b9661be6074811c77ea13813e1154c8ad6bfe0f4` |

백신 검사 결과는 모든 환경에서의 안전을 보증하지 않습니다. 동봉된 `SECURITY_SCAN.md`와 `SHA256SUMS.txt`를 확인하고, 백신 보호 기능을 끄거나 보안 경고를 무시하지 마세요.

## 알약 후속 개발 및 사용자 피드백

2026년 11월 29일 정상 검사 완료 후 발생한 실제 알약 광고 팝업 3건의 자료를 확보했습니다. 정상 보안 안내와 백신 기능을 보호하면서 광고를 제거하는 기술을 추가 개발하고 있습니다.

광고 차단 성공 사례 또는 오류가 있다면 Windows 버전, 알툴즈 제품명·버전, 차단기 버전, 발생 시각과 증상을 알려 주세요. 화면 공유 시 개인정보를 가려 주세요.

[제작자 블로그 — 하늘구름그리고별](https://blog.naver.com/asdfgh1)

## 이전 배포 이력

- [v2.0 Beta (이전 공개 베타)](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases/tag/v2.0-beta)
- [전체 릴리스 보기](https://github.com/dlckdtnr1212-lang/ALTools-Ad-Blocker/releases)

---

**Developed by JYrun**
