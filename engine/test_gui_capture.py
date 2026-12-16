import json
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import subprocess
import tempfile
import gui_capture as gui
from test_interactive import CAPTURE

START = '2026-12-15T05:00:00Z'
END = '2026-12-15T05:00:30Z'
RAW = START + '\n' + CAPTURE * 3 + '\n' + END + '\n'

class GuiCaptureTests(unittest.TestCase):

    def _run_native(self, argv, payload, start=START, end=END):
        work = tempfile.mkdtemp(prefix='cstate-gui-test-')

        def fake_run(*args, **kwargs):
            Path(work, 'powermetrics.txt').write_text(payload)
            Path(work, 'timing.txt').write_text(start + '\n' + end + '\n')

            # native_sample() already holds the FIFO open O_RDWR.
            # Simulate the detached privileged sampler completing.
            with open(Path(work, 'done.fifo'), 'w') as fifo:
                fifo.write('0\n')

            return SimpleNamespace()

        with patch('gui_capture.tempfile.mkdtemp', return_value=work), \
             patch('gui_capture.subprocess.run', side_effect=fake_run) as run:
            result = gui.native_sample(argv)

        return result, run

    def test_fixed_native_command_and_timing(self):
        (raw, start, end), run = self._run_native(
            gui.STANDARD, CAPTURE * 3
        )

        self.assertEqual((start, end), (START, END))
        self.assertEqual(raw.strip(), (CAPTURE * 3).strip())

        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ['/usr/bin/osascript', '-e'])
        self.assertIn('with administrator privileges', ' '.join(argv))
        self.assertEqual(argv[-2], '--')

        shell = argv[-1]
        self.assertIn('/usr/bin/powermetrics', shell)
        self.assertIn(' -n 3 ', shell)
        self.assertNotIn('sudo', shell)
        self.assertNotIn('python', shell)
        self.assertTrue(shell.rstrip().endswith('&'))

        self.assertEqual(run.call_args.kwargs['timeout'], 180)

    def test_fixed_advanced_command(self):
        finish = '2026-12-15T05:01:00Z'

        (raw, start, end), run = self._run_native(
            gui.ADVANCED, CAPTURE * 6, START, finish
        )

        self.assertEqual((start, end), (START, finish))
        self.assertEqual(raw.strip(), (CAPTURE * 6).strip())

        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ['/usr/bin/osascript', '-e'])
        self.assertIn('with administrator privileges', ' '.join(argv))
        self.assertEqual(argv[-2], '--')

        shell = argv[-1]
        self.assertIn('/usr/bin/powermetrics', shell)
        self.assertIn(' -n 6 ', shell)
        self.assertNotIn('sudo', shell)
        self.assertNotIn('python', shell)
        self.assertTrue(shell.rstrip().endswith('&'))

        self.assertEqual(run.call_args.kwargs['timeout'], 210)

    def test_advanced_engine_and_export(self):
        finish = '2026-12-15T05:01:00Z'

        def platform():
            print('Private platform text must not reach JSON stdout')
            return {'XCPM': {'mode': 1}}

        with patch('gui_capture.intel_macos', return_value=True), \
             patch('gui_capture.os.geteuid', return_value=501), \
             patch('gui_capture.sys.argv',
                   ['gui_capture.py', 'advanced']), \
             patch('interactive.host_info', return_value={}), \
             patch('interactive.physical_cores', return_value=4), \
             patch('interactive.logical_cpus', return_value=8), \
             patch('gui_capture.native_sample',
                   return_value=(CAPTURE * 6, START, finish)) as sampler, \
             patch('interactive.read_ioreg',
                   return_value='') as registry, \
             patch('interactive.pci_mapping',
                   return_value=({}, 'Invalid controller range.')) as mapping, \
             patch('interactive.report_platform',
                   side_effect=platform) as snapshot, \
             redirect_stdout(StringIO()) as out:

            self.assertEqual(gui.main(), 0)

        data = json.loads(out.getvalue())

        self.assertEqual(
            data['capture'],
            {
                'start_utc': START,
                'end_utc': finish,
                'mode': 'advanced'
            }
        )
        self.assertEqual(len(data['intervals']), 6)
        self.assertTrue(data['platform']['requested'])
        self.assertFalse(data['platform']['capture_synchronized'])
        self.assertEqual(data['platform']['xcpm']['mode'], '1')
        self.assertTrue(data['interrupts']['requested'])
        self.assertEqual(
            data['interrupts']['mapping_status'],
            'Invalid controller range.'
        )
        self.assertIsNone(data['battery'])
        self.assertNotIn('Private', out.getvalue())

        sampler.assert_called_once_with(gui.ADVANCED)
        self.assertEqual(registry.call_count, 2)
        mapping.assert_called_once()
        snapshot.assert_called_once()

    def test_advanced_incomplete_or_duplicate_rejected(self):
        from telemetry import parse_samples

        complete = parse_samples(CAPTURE * 6)

        cases = (
            complete[:3],
            complete + complete[:1],
            [
                dict(s, duplicate=True) if i == 2 else s
                for i, s in enumerate(complete)
            ],
        )

        for samples in cases:
            with patch('gui_capture.intel_macos',
                       return_value=True), \
                 patch('gui_capture.os.geteuid',
                       return_value=501), \
                 patch('gui_capture.sys.argv',
                       ['gui_capture.py', 'advanced']), \
                 patch('gui_capture.capture',
                       return_value={'samples': samples}), \
                 redirect_stdout(StringIO()) as out:

                self.assertEqual(gui.main(), 4)
                self.assertEqual(out.getvalue(), '')

    def test_invalid_mode_or_root_refused(self):
        cases = (
            (['gui_capture.py', '--advanced'], 501),
            (['gui_capture.py', 'advanced', 'extra'], 501),
            (['gui_capture.py', 'advanced'], 0),
        )

        for args, uid in cases:
            with patch('gui_capture.intel_macos',
                       return_value=True), \
                 patch('gui_capture.os.geteuid',
                       return_value=uid), \
                 patch('gui_capture.sys.argv', args), \
                 patch('gui_capture.capture') as capture:

                self.assertEqual(gui.main(), 2)
                capture.assert_not_called()

    def test_refuses_arbitrary_commands(self):
        with patch('gui_capture.subprocess.run') as run:
            with self.assertRaises(ValueError):
                gui.native_sample(['/bin/sh'])

            with self.assertRaises(ValueError):
                gui.native_sample(gui.STANDARD + ['extra'])

        run.assert_not_called()

    def test_invalid_time(self):
        timings = (
            '',
            'bad\n' + END + '\n',
            END + '\n' + START + '\n',
        )

        for timing in timings:
            work = tempfile.mkdtemp(prefix='cstate-gui-test-')

            def fake_run(*args, **kwargs):
                Path(work, 'powermetrics.txt').write_text(CAPTURE * 3)
                Path(work, 'timing.txt').write_text(timing)

                with open(Path(work, 'done.fifo'), 'w') as fifo:
                    fifo.write('0\n')

                return SimpleNamespace()

            with patch('gui_capture.tempfile.mkdtemp',
                       return_value=work), \
                 patch('gui_capture.subprocess.run',
                       side_effect=fake_run):

                with self.assertRaises(ValueError):
                    gui.native_sample(gui.STANDARD)

    def test_full_engine_and_export(self):
        with patch('gui_capture.intel_macos',
                   return_value=True), \
             patch('gui_capture.os.geteuid',
                   return_value=501), \
             patch('gui_capture.sys.argv',
                   ['gui_capture.py']), \
             patch('interactive.host_info',
                   return_value={}), \
             patch('interactive.physical_cores',
                   return_value=4), \
             patch('interactive.logical_cpus',
                   return_value=8), \
             patch('gui_capture.native_sample',
                   return_value=(CAPTURE * 3, START, END)) as sampler, \
             redirect_stdout(StringIO()) as out:

            self.assertEqual(gui.main(), 0)

        data = json.loads(out.getvalue())

        self.assertEqual(
            data['capture'],
            {
                'start_utc': START,
                'end_utc': END,
                'mode': 'standard'
            }
        )
        self.assertEqual(len(data['intervals']), 3)
        self.assertIsNone(data['battery'])
        self.assertNotIn('PrivateApplication', out.getvalue())

        sampler.assert_called_once_with(gui.STANDARD)

    def test_failure_no_json(self):
        cases = (
            (subprocess.CalledProcessError(1, 'osascript'), 3),
            (subprocess.TimeoutExpired('osascript', 180), 4),
            (ValueError('bad'), 4),
        )

        for err, status in cases:
            with patch('gui_capture.intel_macos',
                       return_value=True), \
                 patch('gui_capture.os.geteuid',
                       return_value=501), \
                 patch('gui_capture.sys.argv',
                       ['gui_capture.py']), \
                 patch('gui_capture.capture',
                       side_effect=err), \
                 redirect_stdout(StringIO()) as out:

                self.assertEqual(gui.main(), status)

            self.assertEqual(out.getvalue(), '')

    def test_incomplete_capture_no_json(self):
        with patch('gui_capture.intel_macos',
                   return_value=True), \
             patch('gui_capture.os.geteuid',
                   return_value=501), \
             patch('gui_capture.sys.argv',
                   ['gui_capture.py']), \
             patch('gui_capture.capture',
                   return_value={'samples': []}), \
             redirect_stdout(StringIO()) as out:

            self.assertEqual(gui.main(), 4)
            self.assertEqual(out.getvalue(), '')

    def test_unsupported_no_capture(self):
        with patch('gui_capture.intel_macos',
                   return_value=False), \
             patch('gui_capture.sys.argv',
                   ['gui_capture.py']), \
             patch('gui_capture.capture') as capture:

            self.assertEqual(gui.main(), 2)

        capture.assert_not_called()


class GuiBatteryTests(unittest.TestCase):
    def run_battery(self, telemetry, health):
        with patch('gui_capture.intel_macos', return_value=True), patch('gui_capture.os.geteuid', return_value=501), patch('gui_capture.sys.argv', ['gui_capture.py','battery']), patch('gui_capture.capture') as capture, patch('gui_capture.native_sample') as sampler, patch('battery.intel_macos', return_value=True), patch('battery.query', return_value=telemetry) as iq, patch('battery_health.query', return_value=health) as hq, redirect_stdout(StringIO()) as out:
            status = gui.main()
            capture.assert_not_called()
            sampler.assert_not_called()
            iq.assert_called_once_with(['/usr/sbin/ioreg','-a','-r','-c','AppleSmartBattery','-d','1','-l'])
            hq.assert_called_once_with(['/usr/sbin/system_profiler','SPPowerDataType'],20)
        return status, out.getvalue()

    def test_battery_json_no_sampler_or_raw_output(self):
        import plistlib
        raw = plistlib.dumps([{'ExternalConnected':False,'IsCharging':False,'Voltage':8000,'InstantAmperage':-1000,'Amperage':-1500,'Serial':'PRIVATE'}]).decode()
        status, out = self.run_battery((raw,None), ('Condition: Normal\nCycle Count: 42\nMaximum Capacity: 92%\nSerial Number: PRIVATE',None))
        self.assertEqual(status,0)
        b = json.loads(out)
        self.assertFalse(b['capture_synchronized'])
        self.assertFalse(b['external_power_connected'])
        self.assertEqual(b['instantaneous_discharge_w'],8)
        self.assertEqual(b['average_discharge_w'],12)
        self.assertEqual(b['cycle_count'],42)
        self.assertEqual(b['maximum_capacity_percent'],92)
        self.assertNotIn('PRIVATE',out)

    def test_partial_snapshot_preserves_missing_values(self):
        status, out = self.run_battery(('', 'timed out'), ('Condition: Service Recommended\nCycle Count: 250',None))
        self.assertEqual(status,0)
        b = json.loads(out)
        self.assertIsNone(b['voltage_v'])
        self.assertEqual(b['telemetry_error'],'timed out')
        self.assertEqual(b['condition'],'Service Recommended')

    def test_unavailable_returns_no_json(self):
        self.assertEqual(self.run_battery(('', 'timed out'), ('','timed out')), (4,''))

    def test_battery_root_unsupported_and_extra_args_refused(self):
        for args, uid, supported in ((['battery'],0,True), (['battery'],501,False), (['battery','extra'],501,True)):
            with patch('gui_capture.intel_macos', return_value=supported), patch('gui_capture.os.geteuid', return_value=uid), patch('gui_capture.sys.argv', ['gui_capture.py']+args), patch('gui_capture.show_battery') as battery:
                self.assertEqual(gui.main(),2)
                battery.assert_not_called()
