"""NEW-02 behavior with controlled windows and settings."""
import logging
from pathlib import Path
import tempfile
import unittest


class FakeWindows:
    def __init__(self, candidate):
        self.candidate = candidate
        self.visible = True
        self.valid = True
        self.state = 'same'
        self.delivered = True
        self.state_after_click = 'absent'
        self.scans = self.calls = 0

    def candidates(self, profiles):
        self.scans += 1
        return [self.candidate] if self.visible else []

    def recheck(self, candidate):
        return self.valid and self.state == 'same'

    def identity_state(self, candidate):
        return self.state

    def click_close(self, candidate):
        self.calls += 1
        self.state = self.state_after_click
        return self.delivered


class PopupTests(unittest.TestCase):
    def setUp(self):
        from alyac_popup import Candidate, PopupEngine

        self.candidate = Candidate(101, 202, 303, 456.0, r'C:\Fixture\popats.exe',
                                   '#32770', close=True)
        self.windows = FakeWindows(self.candidate)
        self.setting = {'enabled': True, 'error': None}
        self.time = 1.0
        self.logger = logging.getLogger('test.alyac')
        self.engine = PopupEngine(lambda: self.setting, self.logger, windows=self.windows,
                                  profiles=(object(),), clock=lambda: self.time)

    def test_default_profiles_enumerate_and_detection_only_never_closes(self):
        from dataclasses import replace
        from alyac_popup import POPUP_PROFILES, PopupEngine

        self.assertTrue(any(profile.exe.name.casefold() == 'aypop.aye' for profile in POPUP_PROFILES))
        self.assertTrue(any(profile.close for profile in POPUP_PROFILES))
        self.windows.candidate = replace(self.candidate, close=False)
        PopupEngine(lambda: self.setting, self.logger, windows=self.windows).tick()
        self.assertEqual((1, 0), (self.windows.scans, self.windows.calls))

    def test_protected_titles_never_allow_closing(self):
        from alyac_popup import protected_title

        for title in ('알약 악성코드 탐지', '실시간 보호 해제', '환경 설정', 'Malware detected'):
            self.assertTrue(protected_title(title), title)
        self.assertFalse(protected_title('검사 완료'))
        self.assertFalse(protected_title('광고'))

    def test_disabled_or_invalid_settings_do_not_scan(self):
        for setting in ({'enabled': False, 'error': None},
                        {'enabled': True, 'error': 'broken state'}):
            self.setting = setting
            self.engine.tick()
        self.assertEqual((0, 0), (self.windows.scans, self.windows.calls))

    def test_changed_identity_and_disabled_after_scan_do_not_click(self):
        self.windows.valid = False
        self.engine.tick()
        self.windows.valid = True
        self.engine.read_settings = iter((self.setting, {'enabled': False, 'error': None})).__next__
        self.engine.tick()
        self.assertEqual(0, self.windows.calls)

    def test_confirmed_synchronous_close_logged_once(self):
        with self.assertLogs(self.logger, 'INFO') as logs:
            self.engine.tick()
            self.engine.tick()
        self.assertEqual(1, self.windows.calls)
        self.assertEqual(1, sum('광고 팝업 창 종료 확인' in line for line in logs.output))

    def test_vanished_before_request_is_not_a_close(self):
        self.windows.state = 'absent'
        with self.assertLogs(self.logger, 'INFO') as logs:
            self.engine.tick()
        self.assertEqual(0, self.windows.calls)
        self.assertTrue(any('닫기 요청 전' in line for line in logs.output))
        self.assertFalse(any('광고 팝업 창 종료 확인' in line for line in logs.output))

    def test_undelivered_or_replaced_window_does_not_count(self):
        for delivered, final_state in ((False, 'absent'), (True, 'changed'), (True, 'unknown')):
            with self.subTest(delivered=delivered, state=final_state):
                self.setUp()
                self.windows.delivered = delivered
                self.windows.state_after_click = final_state
                with self.assertLogs(self.logger, 'INFO') as logs:
                    self.engine.tick()
                self.assertEqual(1, self.windows.calls)
                self.assertFalse(any('광고 팝업 창 종료 확인' in line for line in logs.output))

    def test_later_disappearance_and_remaining_window_never_count_or_retry(self):
        for final_state in ('absent', 'same'):
            with self.subTest(state=final_state):
                self.setUp()
                self.windows.state_after_click = 'same'
                with self.assertLogs(self.logger, 'INFO') as logs:
                    self.engine.tick()
                    self.time += 10
                    self.windows.state = final_state
                    self.engine.tick()
                    self.engine.tick()
                self.assertEqual(1, self.windows.calls)
                if final_state == 'same':
                    self.assertFalse(any('광고 팝업 창 종료 확인' in line for line in logs.output))
                else:
                    self.assertEqual(1, sum('광고 팝업 창 종료 확인' in line for line in logs.output))

    def test_delayed_disappearance_logs_confirmed_close_and_counts_in_history(self):
        from blocker_history import read_history

        self.windows.state_after_click = 'same'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'blocker.log'
            handler = logging.FileHandler(path, encoding='utf-8')
            handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)
            try:
                self.engine.tick()
                self.time += 10
                self.windows.state = 'absent'
                self.engine.tick()
            finally:
                self.logger.removeHandler(handler)
                handler.close()
            content = path.read_text(encoding='utf-8')
            self.assertIn('광고 팝업 창 지연 소멸 확인: HWND 101', content)
            self.assertIn('광고 팝업 창 종료 확인: PID 202, HWND 101, 경로 C:\\Fixture\\popats.exe', content)
            history = read_history(path)
            self.assertEqual(1, history['total'])
            self.assertEqual(('window', 101), (history['records'][0].kind, history['records'][0].hwnd))

    def test_history_keeps_process_records_and_requires_confirmed_window_line(self):
        from blocker_history import read_history

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'blocker.log'
            path.write_text(
                '2026-11-29 23:59:00,000 INFO 광고 프로세스 종료 확인: PID 123\n'
                '2026-11-30 00:00:00,000 INFO 광고 팝업 창 종료 확인: PID 202, HWND 101, 경로 C:\\Fixture\\AYPop.aye\n'
                '2026-11-30 00:00:01,000 INFO 광고 팝업 창 닫기 요청: PID 202, HWND 102\n'
                '2026-11-30 00:00:02,000 WARNING 광고 팝업 닫기 전달 실패: HWND 103\n',
                encoding='utf-8')
            history = read_history(path)
            self.assertEqual(2, history['total'])
            window, process = history['records']
            self.assertEqual(('window', 101), (window.kind, window.hwnd))
            self.assertEqual('process', process.kind)

    def test_aypop_profiles_enable_close(self):
        from alyac_popup import POPUP_PROFILES

        aypop_profiles = [p for p in POPUP_PROFILES if p.exe.name.casefold() == 'aypop.aye']
        expected = {
            r'D:\ALYac\AYPop.aye'.casefold(),
            r'C:\Program Files (x86)\ESTsoft\ALYac\AYPop.aye'.casefold(),
            r'C:\Program Files\ESTsoft\ALYac\AYPop.aye'.casefold(),
        }
        self.assertEqual(expected, {str(p.exe).casefold() for p in aypop_profiles})
        self.assertTrue(all(p.close for p in aypop_profiles))

    def test_owned_alcapture_popup_uses_default_scan_and_normal_close(self):
        import ctypes as c
        from ctypes import wintypes as w
        from unittest.mock import Mock, patch
        from alyac_popup import PopupEngine, Windows

        popup, owner, banner = 101, 102, 103
        pid, thread = 202, 303
        alcapture = r'C:\Program Files (x86)\ESTsoft\ALCapture\popats.exe'
        alzip = r'C:\Program Files (x86)\ESTsoft\ALZip\popats.exe'
        for description, exe, owner_pid, owner_visible, owner_class, has_banner, title, enabled, outcome in (
            ('common popup', alcapture, pid, False, 'AfxFrameOrView140su', True, '', True, 'close'),
            ('ALZip common popup', alzip, pid, False, 'AfxFrameOrView140su', True, '', True, 'close'),
            ('ALSee common popup', str(Path(alzip).parent.parent / 'ALSee' / 'popats.exe'), pid, False, 'AfxFrameOrView140su', True, '', True, 'close'),
            ('ALSong common popup', str(Path(alzip).parent.parent / 'ALSong' / 'popats.exe'), pid, False, 'AfxFrameOrView140su', True, '', True, 'close'),
            ('ALPDF common popup', r'C:\Program Files\ESTsoft\ALPDF\popats.exe', pid, False, 'AfxFrameOrView140su', True, '', True, 'close'),
            ('unregistered product', r'C:\Fixture\popats.exe', pid, False, 'AfxFrameOrView140su', True, '', True, 'ignore'),
            ('different process', alcapture, 999, False, 'AfxFrameOrView140su', True, '', True, 'ignore'),
            ('visible owner', alcapture, pid, True, 'AfxFrameOrView140su', True, '', True, 'ignore'),
            ('different owner class', alcapture, pid, False, '#32770', True, '', True, 'ignore'),
            ('ambiguous popup', alcapture, pid, False, 'AfxFrameOrView140su', False, '', True, 'detect'),
            ('protected title', alcapture, pid, False, 'AfxFrameOrView140su', True, '환경 설정', True, 'detect'),
            ('blocking disabled', alcapture, pid, False, 'AfxFrameOrView140su', True, '', False, 'ignore'),
        ):
            with self.subTest(description=description):
                win = Windows.__new__(Windows)
                win.visit = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
                win.windows = lambda: [popup]
                win.window_class = {popup: '#32770', owner: owner_class,
                                    banner: 'alad2_web_banner1'}.__getitem__
                win.owner_ids = lambda hwnd: (owner_pid if hwnd == owner else pid, thread)
                win.bottom_right = lambda hwnd: hwnd == popup
                win.user = Mock()
                win.user.GetWindowLongW.return_value = 0x9488004C
                win.user.GetAncestor.side_effect = lambda hwnd, _: hwnd
                win.user.GetWindow.side_effect = lambda hwnd, _: owner if hwnd == popup else None
                win.user.IsWindowVisible.side_effect = lambda hwnd: hwnd != owner or owner_visible
                win.user.IsWindowEnabled.return_value = True
                win.user.IsIconic.return_value = False

                def get_title(hwnd, buffer, _):
                    buffer.value = title if hwnd == popup else ''
                    return len(buffer.value)

                win.user.GetWindowTextW.side_effect = get_title
                win.user.EnumChildWindows.side_effect = lambda hwnd, callback, _: (
                    callback(banner, 0) if hwnd == popup and has_banner else True)
                win.user.SendMessageTimeoutW.return_value = 1
                win.user.IsWindow.side_effect = lambda hwnd: not (
                    hwnd == popup and win.user.SendMessageTimeoutW.called)
                process = Mock()
                process.exe.return_value = exe
                process.create_time.return_value = 456.0
                log = Mock()
                engine = PopupEngine(lambda: {'enabled': enabled, 'error': None}, log, windows=win)
                with patch('alyac_popup.psutil.Process', return_value=process):
                    engine.tick()

                messages = [call.args[0] for call in log.info.call_args_list]
                self.assertEqual(outcome != 'ignore', bool(engine.observed))
                self.assertEqual(outcome == 'close', win.user.SendMessageTimeoutW.called)
                self.assertEqual(outcome == 'close', any('종료 확인' in msg for msg in messages))
                if outcome == 'close':
                    self.assertEqual((popup, 0x0010, 0, 0),
                                     win.user.SendMessageTimeoutW.call_args.args[:4])

    def test_can_close_blocks_protected_child_control_even_with_empty_top_title(self):
        import ctypes as c
        from ctypes import wintypes as w
        from unittest.mock import Mock
        from alyac_popup import Windows

        win = Windows.__new__(Windows)
        win.visit = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        for child_text, expected in (('악성코드 탐지', False), ('엔진 업데이트', False), ('광고 닫기', True)):
            with self.subTest(child_text=child_text):
                texts = {101: '', 102: child_text}

                def fake_get_text(hwnd, buf, size):
                    text = texts.get(hwnd, '')
                    buf.value = text[: size - 1]
                    return len(buf.value)

                def fake_enum_children(hwnd, callback, lparam):
                    callback(102, lparam)
                    return True

                user = Mock()
                user.GetWindowTextW.side_effect = fake_get_text
                user.IsWindowEnabled.return_value = True
                user.EnumChildWindows.side_effect = fake_enum_children
                win.user = user
                self.assertIs(expected, win.can_close(101))

    def test_click_close_uses_command_1003_first_for_aypop_and_wm_close_for_popats(self):
        from dataclasses import replace
        from unittest.mock import Mock, patch
        from alyac_popup import Windows

        aypop_candidate = replace(self.candidate, exe=r'D:\ALYac\AYPop.aye')
        for states, expected_msgs in (
            (('absent',), [(101, 0x0111, 1003, 0)]),
            (('same', 'same', 'absent'), [(101, 0x0111, 1003, 0), (101, 0x0112, 0xF060, 0), (101, 0x0111, 2, 0)]),
        ):
            with self.subTest(target='aypop', states=states):
                win = Windows.__new__(Windows)
                sent = []
                state_iter = iter(states)

                def fake_send(hwnd, msg, wparam, lparam, flags, timeout, result):
                    sent.append((hwnd, msg, wparam, lparam))
                    return 1

                user = Mock()
                user.SendMessageTimeoutW.side_effect = fake_send
                win.user = user

                with patch.object(win, 'recheck', return_value=True), \
                        patch.object(win, 'identity_state', side_effect=lambda _: next(state_iter)):
                    self.assertTrue(win.click_close(aypop_candidate))

                self.assertEqual(expected_msgs, sent)

        with self.subTest(target='popats'):
            win = Windows.__new__(Windows)
            sent = []
            user = Mock()
            user.SendMessageTimeoutW.side_effect = lambda hwnd, msg, wp, lp, *_: sent.append((hwnd, msg, wp, lp)) or 1
            win.user = user

            with patch.object(win, 'recheck', return_value=True), \
                    patch.object(win, 'identity_state', return_value='same'):
                self.assertTrue(win.click_close(self.candidate))

            self.assertEqual([(101, 0x0010, 0, 0)], sent)
