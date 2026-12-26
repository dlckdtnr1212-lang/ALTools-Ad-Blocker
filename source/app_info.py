"""Application identity, isolated paths, and operator guidance."""
import os
from pathlib import Path
import sys

APP_NAME = 'ALTools Ad Blocker'
VERSION = '2.0.1.17'
FILE_VERSION = (2, 0, 1, 17)
BUILD_STATUS = 'Windows x64'
AUTHOR = 'JYrun'
BLOG = 'https://blog.naver.com/asdfgh1'
BLOG_NAME = '하늘구름그리고별'
GITHUB = 'https://github.com/dlckdtnr1212-lang'
APP_DESCRIPTION = '알약 및 알툴즈 팝업 차단기'


def application_target():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve()
    return Path(__file__).resolve().with_name('ALTools_Ad_Blocker.py')


def application_command(*args):
    interpreter = [] if getattr(sys, 'frozen', False) else [sys.executable]
    return [*interpreter, str(application_target()), *args]


def data_directory():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'ALTools_Ad_Blocker_New'


USER_GUIDE = """사용설명서

관리 화면에서 팝업 처리 활성화·해제 설정을 저장할 수 있습니다. 지원하는 설치 경로의 알약 및 알툴즈 우측 하단 대상 팝업에 정상 닫기를 요청합니다.

1. 실행 및 관리
압축을 풀고 ALTools_Ad_Blocker.exe를 실행하세요. 백그라운드 실행 중 X 버튼이나 최소화는 관리 화면을 트레이로 숨깁니다. 트레이 아이콘을 더블클릭하거나 ‘관리 화면 열기’를 선택하면 복원됩니다. --manage 옵션은 관리 화면만 엽니다.

자동시작 등록은 --enable-startup 옵션으로 요청할 수 있습니다. 등록된 경우 Windows 로그인 후 관리창을 숨긴 채 트레이로 시작합니다. 수동 실행은 자동시작 등록을 변경하지 않습니다.

2. 프로그램 종료
트레이 메뉴에서 ‘프로그램 종료’를 선택하고 확인하세요. 관리 화면의 ‘백그라운드 종료’로도 백그라운드 프로그램을 정상 종료할 수 있습니다.

3. ALTools Ad Blocker 제거 방법
관리 화면에서 ‘자동시작 해제’와 ‘백그라운드 종료’를 차례로 선택하세요. 관리창을 닫고 작업 관리자에서 본인이 실행한 경로의 프로그램이 종료된 것을 확인하세요. 탐색기에서 본인의 차단기 전용 폴더만 직접 삭제하세요. 파일 사용 중 또는 접근 거부라면 종료 여부와 경로를 먼저 확인하세요. 기록과 설정은 문의에 필요하면 보관하세요.

4. 프로그램 업데이트
배포 안내는 제작자 블로그 ‘하늘구름그리고별’을 확인하세요."""

SAFETY_NOTICE = """※ 사용 전 반드시 확인하시기 바랍니다.
본 프로그램은 이스트소프트 및 알툴즈 제품의 우측 하단 팝업을 자동으로 제거하는 프로그램입니다. 광고뿐 아니라 일반 안내 및 보안 관련 알림도 표시되지 않을 수 있습니다.
중요한 보안 상태, 바이러스 검사, 탐지 내역, 치료 및 업데이트 결과는 반드시 알약 본체를 직접 실행하여 확인하시기 바랍니다.
본 프로그램은 백신 프로그램이 아니며 바이러스 검사 및 치료 기능을 제공하지 않습니다."""
