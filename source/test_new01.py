"""NEW-01 regression checks with disposable data and a mocked registry."""
import os
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


class ManagementTests(unittest.TestCase):
    def test_saved_preference_is_distinct_from_confirmed_runtime_state(self):
        from blocker_state import Client, StateStore

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'state.json'
            stopped = Client(store=StateStore(path))
            self.assertFalse(stopped.set_enabled(False)['desired'])
            self.assertFalse(Client(store=StateStore(path)).snapshot()['desired'])
            running = Client(store=StateStore(path), running=lambda: True)
            self.assertTrue(running.set_enabled(True)['desired'])
            self.assertTrue(Client(store=StateStore(path)).snapshot()['desired'])
            self.assertIsNone(running.snapshot()['applied'])

    @unittest.skipUnless(os.name == 'nt', 'Windows named objects')
    def test_named_objects_do_not_share_stop_or_duplicate_state(self):
        import management_session as session
        from uuid import uuid4

        name = 'Local\\NEW01.Test.' + uuid4().hex
        with patch.object(session, 'MUTEX_NAME', name + '.Mutex'), patch.object(
                session, 'STOP_NAME', name + '.Stop'):
            first, second = session.Instance(), session.Instance()
            try:
                self.assertTrue(first.acquire())
                self.assertFalse(second.acquire())
                self.assertTrue(session.monitor_running())
                self.assertFalse(first.stopped())
                session.request_stop()
                self.assertTrue(first.stopped())
            finally:
                second.close()
                first.close()
            self.assertFalse(session.monitor_running())

    def test_history_uses_only_isolated_data_and_counts_real_success_format(self):
        from blocker_history import log_path, read_history

        with tempfile.TemporaryDirectory() as folder, patch.dict(
                os.environ, {'LOCALAPPDATA': folder}):
            path = log_path()
            self.assertEqual(path.parent.name, 'ALTools_Ad_Blocker_New')
            self.assertEqual(read_history()['total'], 0)
            path.parent.mkdir()
            with path.open('w', encoding='utf-8') as log:
                log.write('2026-11-30 00:00:00,000 INFO 프로그램 시작\n')
            self.assertEqual(read_history()['total'], 0)
            path.with_name(path.name + '.1').write_text(
                '2026-11-29 23:59:00,000 INFO 광고 프로세스 종료 확인: PID 123, 경로 C:\\Fixture\\popats.exe\n',
                encoding='utf-8')
            history = read_history()
            self.assertEqual(history['total'], 1)
            self.assertEqual(history['records'][0].pid, 123)
            self.assertEqual(history['records'][0].source, 'blocker.log.1')

    def test_main_runs_from_an_unrelated_working_directory(self):
        script = Path(__file__).resolve().with_name('ALTools_Ad_Blocker.py')
        with tempfile.TemporaryDirectory() as folder:
            completed = subprocess.run([sys.executable, '-E', '-s', '-B', str(script), '--help'],
                                       cwd=folder, capture_output=True, timeout=10)
        self.assertEqual(completed.returncode, 0, completed.stderr.decode('utf-8', errors='replace'))
        self.assertIn(b'--enable-startup', completed.stdout)

    def test_startup_registration_and_removal_cannot_touch_other_entries(self):
        import winreg
        from startup_manager import RUN_KEY, RUN_VALUE, StartupManager, WindowsStartup

        legacy_name = 'ALTools_Ad_Blocker'
        entries = {(RUN_KEY, legacy_name): (r'D:\Existing\ALTools_Ad_Blocker.exe', winreg.REG_SZ)}

        def read(_root, key, name):
            return entries.get((key, name))

        def set_value(key, name, _reserved, kind, value):
            entries[key, name] = (value, kind)

        def delete(key, name):
            del entries[key, name]

        def query(key, name):
            try:
                return entries[key, name]
            except KeyError:
                raise FileNotFoundError from None

        backend = WindowsStartup()
        manager = StartupManager(backend)
        with patch.object(backend, 'read', side_effect=read), \
                patch.object(winreg, 'CreateKeyEx', return_value=nullcontext(RUN_KEY)), \
                patch.object(winreg, 'OpenKey', return_value=nullcontext(RUN_KEY)), \
                patch.object(winreg, 'QueryValueEx', side_effect=query), \
                patch.object(winreg, 'SetValueEx', side_effect=set_value), \
                patch.object(winreg, 'DeleteValue', side_effect=delete):
            self.assertEqual(manager.status()['entries'], [])
            manager.apply(True)
            command = entries[RUN_KEY, RUN_VALUE][0]
            self.assertIn('--autostart', command)
            if Path(sys.executable).with_name('pythonw.exe').is_file():
                self.assertIn('pythonw.exe', command.casefold())
            self.assertEqual(manager.status()['entries'][0]['target'],
                             str(Path(__file__).resolve().with_name('ALTools_Ad_Blocker.py')))
            manager.apply(False)
            self.assertEqual(list(entries), [(RUN_KEY, legacy_name)])
            entries[RUN_KEY, RUN_VALUE] = ('foreign.exe', winreg.REG_SZ)
            for enabled in (True, False):
                with self.assertRaises(OSError):
                    manager.apply(enabled)
            self.assertEqual(entries[RUN_KEY, RUN_VALUE], ('foreign.exe', winreg.REG_SZ))

    def test_management_widgets_and_removal_guide(self):
        import tkinter as tk
        from app_info import SAFETY_NOTICE
        from blocker_history import BlockRecord
        from blocker_management import ManagementWindow

        root = tk.Tk()
        try:
            with patch.object(ManagementWindow, 'refresh'):
                window = ManagementWindow(root, services=object())
            with patch.object(window, 'poll'):
                window.render({
                    'running': True,
                    'blocking': {'desired': True, 'applied': None, 'error': None},
                    'history': {
                        'total': 1, 'records': [BlockRecord(
                            '2026-11-30 00:00:00,000', 123, r'C:\Fixture\popats.exe', 'fixture.log')],
                        'errors': [], 'missing': False, 'scope': '시험 기록',
                    },
                })
                root.update_idletasks()
            self.assertIn('실행 중', window.live_status.get())
            self.assertIn('설정 저장', window.blocking_status.get())
            self.assertEqual(window.total_value.get(), '1건')
            row, = window.tree.get_children()
            window.tree.selection_set(row)
            window.show_detail()
            self.assertIn('fixture.log', window.detail.get('1.0', 'end'))
            window.guide()
            self.assertEqual(window.notebook.select(), str(window.help_page))
            self.assertIn('ALTools Ad Blocker 제거 방법', window.guide_text.get('1.0', 'end'))
            start, end = window.guide_text.tag_ranges('safety')
            self.assertEqual(window.guide_text.get(start, end), SAFETY_NOTICE)
            self.assertEqual(window.guide_text.tag_cget('safety', 'foreground'), '#b00020')
            self.assertIn('bold', window.guide_text.tag_cget('safety', 'font'))
        finally:
            root.destroy()
