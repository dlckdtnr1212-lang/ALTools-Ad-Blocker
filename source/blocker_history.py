"""Read existing rotating logs. Only confirmed termination lines count."""
from dataclasses import dataclass
from collections import Counter
from datetime import date, datetime
import ntpath
from pathlib import Path
import re

from app_info import data_directory


@dataclass(frozen=True)
class BlockRecord:
    timestamp: str
    pid: int
    path: str
    source: str
    kind: str = 'process'
    hwnd: int | None = None

    @property
    def result_label(self):
        return '창 종료 확인' if self.kind == 'window' else '프로세스 종료 확인'


def log_path():
    return data_directory() / 'blocker.log'


PROCESS_SUCCESS = re.compile(
    r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[,.]\d{3}) INFO '
    r'광고 프로세스 종료(?: 확인)?: PID (\d+)(?:, 경로 (.+))?$')
WINDOW_SUCCESS = re.compile(
    r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[,.]\d{3}) INFO '
    r'광고 팝업 창 종료 확인: PID ([1-9]\d*), HWND ([1-9]\d*), 경로 (.+)$')
MAX_FILE_BYTES = 2 * 1024 * 1024



PRODUCT_UNIDENTIFIED = 'unidentified'


def history_product(path):
    from alyac_popup import PRODUCT_BY_PATH
    return PRODUCT_BY_PATH.get(ntpath.normcase(ntpath.normpath(path)), PRODUCT_UNIDENTIFIED)


def summarize(records, today=None):
    day = (date.today() if today is None else today).isoformat()
    by_product, today_by_product = Counter(), Counter()
    for record in records:
        key = history_product(record.path)
        by_product[key] += 1
        if record.timestamp[:10] == day:
            today_by_product[key] += 1
    return dict(today=sum(today_by_product.values()), by_product=dict(by_product),
                today_by_product=dict(today_by_product))


def read_history(path=None, limit=100):
    path = Path(path) if path is not None else log_path()
    records, errors, sources = [], [], []
    for source in (path.with_name(path.name + '.2'), path.with_name(path.name + '.1'), path):
        try:
            with source.open('rb') as stream:
                raw = stream.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                raise OSError('로그가 읽기 한도 2 MiB를 초과했습니다.')
            content = raw.decode('utf-8-sig')
            sources.append(str(source))
            for line in content.splitlines():
                window = WINDOW_SUCCESS.fullmatch(line)
                process = None if window else PROCESS_SUCCESS.fullmatch(line)
                if window:
                    stamp, pid, hwnd, exe = window.groups()
                    record = BlockRecord(stamp, int(pid), exe, source.name, 'window', int(hwnd))
                elif process:
                    stamp, pid, exe = process.groups()
                    record = BlockRecord(stamp, int(pid), exe or '로그에 경로 없음', source.name)
                else:
                    continue
                try:
                    datetime.strptime(stamp.replace('.', ','), '%Y-%m-%d %H:%M:%S,%f')
                except ValueError:
                    continue
                records.append(record)
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError) as exc:
            errors.append(f'{source.name}: {type(exc).__name__}: {exc}')
    records.sort(key=lambda r: r.timestamp.replace('.', ','), reverse=True)
    return dict(records=records[:max(0, limit)], total=len(records), sources=sources, errors=errors,
                missing=not sources and not errors, path=str(path),
                scope='읽을 수 있는 blocker.log 및 .1·.2의 종료 성공 기록 기준 (전체 사용 기간 아님)',
                **summarize(records))
