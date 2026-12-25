"""Read existing rotating logs. Only confirmed termination lines count."""
from dataclasses import dataclass
from collections import Counter
from datetime import date, datetime, timedelta
import ntpath
import os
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
    r'광고 프로세스 종료(?: 확인)?: PID (\d{1,10})(?:, 경로 (.+))?$')
WINDOW_SUCCESS = re.compile(
    r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[,.]\d{3}) INFO '
    r'광고 팝업 창 종료 확인: PID ([1-9]\d{0,9}), HWND ([1-9]\d{0,19}), 경로 (.+)$')
MAX_FILE_BYTES = 2 * 1024 * 1024
LOG_STAMP = re.compile(r'^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[,.]\d{3}) '
                       r'(?:DEBUG|INFO|WARNING|ERROR|CRITICAL) ')
SYNTHETIC_TAG = re.compile(r'(?<!\S)\[(?:synthetic|fixture|test|합성(?:\s*시험)?|모의|시험용)\](?!\S)', re.I)
EFFECT_PERIODS = (7, 30)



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


def rotation_signature(paths):
    identities = []
    for path in paths:
        try:
            info = path.stat()
        except OSError:
            identities.append(None)
        else:
            identities.append((info.st_dev, info.st_ino))
    return tuple(identities)


def read_history(path=None, limit=100, *, today=None):
    path = Path(path) if path is not None else log_path()
    paths = (path.with_name(path.name + '.2'), path.with_name(path.name + '.1'), path)
    today = date.today() if today is None else today
    signature = rotation_signature(paths)
    for _ in range(2):
        snapshot = read_snapshot(path, paths, limit, today)
        current = rotation_signature(paths)
        if current == signature:
            break
        signature = current
    else:
        snapshot['effect']['rotating'] = True
    return snapshot


def read_snapshot(path, paths, limit, today):
    records, errors, sources = [], [], []
    day = today.isoformat()
    starts = {days: (today - timedelta(days=days - 1)).isoformat() for days in EFFECT_PERIODS}
    counts = {days: Counter() for days in EFFECT_PERIODS}
    oldest = newest = None
    files_seen, events_seen = set(), {}
    damaged = duplicates = excluded_tests = 0
    for source in paths:
        try:
            with source.open('rb') as stream:
                info = os.fstat(stream.fileno())
                identity = (info.st_dev, info.st_ino)
                if info.st_ino and identity in files_seen:
                    continue
                raw = stream.read(MAX_FILE_BYTES + 1)
            if len(raw) > MAX_FILE_BYTES:
                raise OSError('로그가 읽기 한도 2 MiB를 초과했습니다.')
            content = raw.decode('utf-8-sig')
            files_seen.add(identity)
            sources.append(str(source))
            lines = content.splitlines()
            first_line = next((line.strip() for line in lines if line.strip()), '')
            synthetic_file = bool(SYNTHETIC_TAG.match(first_line.lstrip('# ')))
            for line in lines:
                window = WINDOW_SUCCESS.fullmatch(line)
                process = None if window else PROCESS_SUCCESS.fullmatch(line)
                marked_test = synthetic_file or bool(SYNTHETIC_TAG.search(line))
                is_confirmation = ' INFO 광고 팝업 창 종료 확인:' in line
                header = LOG_STAMP.match(line)
                stamp = header[1].replace('.', ',') if header else ''
                # The existing history keeps successful legacy process entries.
                # Range bounds reflect dated log records, not just successes.
                needs_stamp = window or process or (not marked_test and stamp and
                    (oldest is None or stamp < oldest or stamp > newest))
                if needs_stamp:
                    try:
                        datetime.strptime(stamp, '%Y-%m-%d %H:%M:%S,%f')
                    except ValueError:
                        damaged += int(is_confirmation and not marked_test)
                        continue
                    if not marked_test:
                        oldest = stamp if oldest is None else min(oldest, stamp)
                        newest = stamp if newest is None else max(newest, stamp)
                if window:
                    original, pid, hwnd, exe = window.groups()
                    record = BlockRecord(original, int(pid), exe, source.name, 'window', int(hwnd))
                elif process:
                    original, pid, exe = process.groups()
                    record = BlockRecord(original, int(pid), exe or '로그에 경로 없음', source.name)
                else:
                    damaged += int(is_confirmation and not marked_test)
                    continue
                if marked_test:
                    excluded_tests += int(bool(window))
                    continue
                records.append(record)
                if not window:
                    continue
                if not ntpath.isabs(record.path) or not ntpath.basename(record.path):
                    damaged += 1
                    continue
                if not starts[30] <= stamp[:10] <= day:
                    continue
                event = (stamp, record.pid, record.hwnd, record.path)
                previous_source = events_seen.setdefault(event, source.name)
                if previous_source != source.name:
                    duplicates += 1
                    continue
                product = history_product(record.path)
                for days, first in starts.items():
                    if first <= stamp[:10]:
                        counts[days][product] += 1
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError) as exc:
            errors.append(f'{source.name}: {type(exc).__name__}: {exc}')
    records.sort(key=lambda r: r.timestamp.replace('.', ','), reverse=True)
    return dict(records=records[:max(0, limit)], total=len(records), sources=sources, errors=errors,
                missing=not sources and not errors, path=str(path),
                scope='읽을 수 있는 blocker.log 및 .1·.2의 종료 성공 기록 기준 (전체 사용 기간 아님)',
                effect=dict(day=day, starts=starts, counts={days: dict(values) for days, values in counts.items()},
                            oldest=oldest, newest=newest, damaged=damaged, duplicates=duplicates,
                            excluded_tests=excluded_tests, unreadable=len(errors)),
                **summarize(records, today=today))
