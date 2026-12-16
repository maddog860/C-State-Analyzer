import unittest
from unittest.mock import patch, Mock
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import stat
from types import SimpleNamespace
from test_analyzer import HEADER, POWER, PACKAGE, CORES
from test_workload import NORMAL_TABLE
from telemetry import parse_samples
from signatures import rows_for, assess, known_smc
from interactive import capture, local_processes, share_text, run_menu, menu_text
from battery_health import health_fields
from workload import quality

CAPTURE=HEADER+'*** Running tasks ***\n'+NORMAL_TABLE+'\n*** Processor usage ***\n'+POWER+PACKAGE+CORES
HEALTHY=CAPTURE.replace('Package 0 C-state residency: 0.00%', 'Package 0 C-state residency: 80.00%').replace('C3: 0.00% C6: 0.00% C7: 0.00%', 'C3: 0.00% C6: 80.00% C7: 0.00%')

def session(text=CAPTURE):
    return dict(samples=parse_samples(text), physical=4, logical=8, info={'version':'15.7.9','build':'24G830'},start='test',end='test',argv=['powermetrics'],advanced=False,mapping={},mapping_status='not collected',platform_text='',platform={})

class InteractiveTests(unittest.TestCase):
    def test_signature_repeated(self):
        self.assertIn('Failure signature',assess(rows_for(parse_samples(CAPTURE*2),4,8))[0])
        self.assertIn('single-interval',assess(rows_for(parse_samples(CAPTURE),4,8))[0])
    def test_healthy(self):
        self.assertIn('Healthy',assess(rows_for(parse_samples(HEALTHY*2),4,8))[0])
        self.assertNotIn('Healthy',assess(rows_for(parse_samples(HEALTHY),4,8))[0])
    def test_unknown_and_mixed(self):
        self.assertIn('Indeterminate',assess(rows_for(parse_samples(HEADER+POWER+PACKAGE+CORES),4,8))[0])
        for text in (HEALTHY*2+CAPTURE, HEALTHY+CAPTURE*2):
            status, notes = assess(rows_for(parse_samples(text),4,8))
            self.assertIn('Mixed evidence',status)
            self.assertNotIn('Failure signature',status)
            self.assertTrue(any('screened low CPU activity' in n for n in notes))
        self.assertEqual(quality(50,0),'unclassified')
    def test_multisocket(self):
        s=parse_samples(CAPTURE+PACKAGE.replace('Package 0','Package 1'))
        self.assertIsNone(rows_for(s,4,8)[0]['pkg'])
    def test_privacy(self):
        c=session()
        with redirect_stdout(StringIO()) as out: local_processes(c)
        self.assertIn('PrivateApplication',out.getvalue())
        for detailed in (False,True):
            text=share_text(c,detailed)
            self.assertNotIn('PrivateApplication',text)
            self.assertNotIn('DEAD_TASKS',text)
            self.assertIn('15.7.9',text)
            self.assertIn('C10',text)
    def test_report_filename_distinguishes_menu_exports(self):
        from report_log import save_report
        c = session()
        with TemporaryDirectory() as directory:
            def write(text, _directory, **kwargs):
                return save_report(text, directory, **kwargs)
            with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',return_value=c),patch('builtins.input',side_effect=['5','6','6','q']),patch('interactive.save_report',side_effect=write),patch('report_log.datetime') as dt:
                dt.now.return_value.strftime.return_value = 'fixed'
                self.assertEqual(run_menu(),0)
            files = sorted(Path(directory).glob('*.log'))
            self.assertEqual([p.name for p in files], ['cstate_report_fixed.log','cstate_shareable_report_fixed.log','cstate_shareable_report_fixed_1.log'])
            for p in files:
                self.assertEqual(stat.S_IMODE(p.stat().st_mode),0o600)
                self.assertIn(p.name,out.getvalue())
                self.assertEqual(p.read_text(),share_text(c,detailed=p.name.startswith('cstate_report_')))
                self.assertNotIn('PrivateApplication',p.read_text())
    def test_known_issue(self):
        rows=rows_for(parse_samples(CAPTURE),4,8)
        d=rows[0]['tasks']; d['kernel']=(300,0,0); d['local_rows']=[('PerfPowerServices',650),('kernel_task',300)]
        old={'as.vit9696.VirtualSMC':'1.3.3'}
        self.assertIn('Known issue',known_smc(rows,'15.7.9',old))
        self.assertIsNone(known_smc(rows,'14.8.9',old))
        self.assertIsNone(known_smc(rows,'15.7.9',{'as.vit9696.VirtualSMC':'1.3.6'}))
        d['detail_reason']='rejected detail rows'; self.assertIsNone(known_smc(rows,'15.7.9',old))
    def test_known_issue_separate_from_mixed_status(self):
        rows=rows_for(parse_samples(HEALTHY+CAPTURE*2),4,8)
        # Add a busy interval with the documented service pattern.
        busy=rows_for(parse_samples(CAPTURE),4,8)[0]
        busy['index']=4; busy['screen']='high CPU activity'
        busy['tasks']['kernel']=(300,0,0)
        busy['tasks']['local_rows']=[('PerfPowerServices',650),('kernel_task',300)]
        status,notes=assess(rows+[busy],'15.7.9',{'as.vit9696.VirtualSMC':'1.3.3'})
        self.assertIn('Mixed evidence',status)
        self.assertTrue(any('Known issue candidate' in n for n in notes))
    def test_battery_health(self):
        self.assertEqual(health_fields('Condition: Normal\nCycle Count: 123\nMaximum Capacity: 89%\nSerial Number: SECRET'),{'condition':'Normal','cycles':'123','capacity':'89'})
        self.assertEqual(health_fields('Condition: Normal\nCondition: Service Recommended\nMaximum Capacity: 999%'),{})
    def test_capture_fixed_command(self):
        with patch('interactive.host_info',return_value={}),patch('interactive.physical_cores',return_value=4),patch('interactive.logical_cpus',return_value=8),patch('interactive.subprocess.run',return_value=SimpleNamespace(stdout=CAPTURE)) as run,redirect_stdout(StringIO()):
            c=capture()
        self.assertEqual(run.call_args_list[0].args[0],['/usr/bin/sudo','-v'])
        self.assertEqual(run.call_args_list[1].args[0][:3],['/usr/bin/sudo','-n','/usr/bin/powermetrics'])
        self.assertEqual(len(c['samples']),1)
    def test_menu_quit_and_failed_advanced(self):
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',side_effect=[session(),ValueError('bad')]),patch('builtins.input',side_effect=['2','6','q']),patch('interactive.save') as save:
            self.assertEqual(run_menu(),0)
        self.assertIn('Previous capture retained',out.getvalue()); self.assertEqual(save.call_args.args[0]['info']['version'],'15.7.9')
        self.assertEqual(out.getvalue().count(' | macOS '),1)
    def test_help_page_waits_and_preserves_capture(self):
        from cli_options import build_parser
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',return_value=session()) as cap,patch('builtins.input',side_effect=['8','','q']) as inp:
            self.assertEqual(run_menu(),0)
        self.assertEqual(cap.call_count,1)
        self.assertEqual(inp.call_args_list[1].args[0],'\nPress Enter to return to the main menu: ')
        page=out.getvalue()
        self.assertIn('MENU GUIDE',page)
        self.assertIn('READING THE RESULTS',page)
        self.assertIn(build_parser().format_help().rstrip(),page)
        self.assertNotIn('\x1b[', page)
        self.assertIn('COMMAND-LINE REFERENCE',page)
        self.assertIn('S  Show current summary',page)
        self.assertIn('5  Save detailed diagnostic log',page)
        self.assertIn('6  Generate shareable report',page)
        self.assertEqual(page.count(' | macOS '),1)

    def test_menu_navigation_and_summary(self):
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',return_value=session()) as cap,patch('builtins.input',side_effect=['3','s','q']):
            self.assertEqual(run_menu(),0)
        page=out.getvalue()
        self.assertEqual(cap.call_count,1)
        self.assertEqual(page.count(' | macOS '),2)
        self.assertIn('PrivateApplication',page)
        self.assertIn('[S]  Show current summary',page)
        self.assertIn('[5]  Save detailed diagnostic log',page)
        self.assertIn('[6]  Generate shareable report',page)
        self.assertLess(page.index('PrivateApplication'),page.rindex(' | macOS '))
    def test_cancel_retains_capture(self):
        original=session()
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',side_effect=[original,KeyboardInterrupt()]),patch('builtins.input',side_effect=['7','5','q']),patch('interactive.save') as save:
            self.assertEqual(run_menu(),0)
        self.assertIn('Capture cancelled.',out.getvalue())
        self.assertNotIn('Capture unsuccessful',out.getvalue())
        self.assertEqual(out.getvalue().count(' | macOS '),1)
        self.assertIs(save.call_args.args[0],original)
    def test_successful_advanced_and_repeat(self):
        initial=session(); advanced=session(HEALTHY*2); advanced['advanced']=True
        repeat=session(HEALTHY*2)
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',side_effect=[initial,advanced,repeat]) as cap,patch('builtins.input',side_effect=['2','7','q']),patch('interactive.full_detail') as detail,patch('interactive.local_processes') as local:
            self.assertEqual(run_menu(),0)
        self.assertEqual([c.args for c in cap.call_args_list],[(False,),(True,),(False,)])
        detail.assert_called_once_with(advanced); local.assert_called_once_with(advanced)
        self.assertEqual(out.getvalue().count(' | macOS '),3)
    def test_unsupported(self):
        with patch('interactive.intel_macos',return_value=False),patch('interactive.capture') as capture_mock,redirect_stderr(StringIO()):
            self.assertEqual(run_menu(),1)
        capture_mock.assert_not_called()

    def test_fixed_ascii_frame(self):
        from version import VERSION
        lines = menu_text().strip('\n').splitlines()
        self.assertTrue(all(len(line) == 48 and line.isascii() for line in lines))
        self.assertEqual(lines[0], '+' + '-' * 46 + '+')
        self.assertEqual(lines[-1], lines[0])
        self.assertEqual(lines[2], '|' + f'C-STATE ANALYZER v{VERSION}'.center(46) + '|')
        options = [line for line in lines if line.startswith('|   [')]
        self.assertEqual(len(options), 11)
        self.assertTrue(all(line.endswith('   |') for line in options))
        self.assertTrue(all(line[7:9] == '  ' for line in options))

    def test_plain_menu(self):
        text = menu_text(False)
        self.assertNotIn('|', text)
        self.assertIn('[2] Take advanced diagnostics (60 seconds + snapshots)', text)
        self.assertIn('[5] Save detailed diagnostic log (saved only)', text)
        self.assertIn('[6] Generate shareable report (shown and saved)', text)
        with patch('interactive.intel_macos',return_value=True),patch('interactive.os.geteuid',return_value=501),patch('interactive.sys.stdin.isatty',return_value=True),redirect_stdout(StringIO()) as out,patch.object(out,'isatty',return_value=True),patch('interactive.capture',return_value=session()),patch('builtins.input',side_effect=['q']):
            self.assertEqual(run_menu(border=False),0)
        self.assertIn(text,out.getvalue())
        self.assertNotIn('+' + '-' * 46 + '+',out.getvalue())

    def test_border_flag_routing(self):
        from cstate_analyzer import main
        from cli_options import NO_BORDER_FLAGS
        for flag in NO_BORDER_FLAGS:
            for args in ([flag], ['--interactive',flag]):
                with patch('sys.argv',['cstate_analyzer.py',*args]),patch('interactive.run_menu',return_value=0) as menu:
                    self.assertEqual(main(),0)
                    menu.assert_called_once_with(border=False)
        with patch('sys.argv',['cstate_analyzer.py','--interactive']),patch('interactive.run_menu',return_value=0) as menu:
            self.assertEqual(main(),0)
            menu.assert_called_once_with(border=True)
        with patch('sys.argv',['cstate_analyzer.py','--no-border','--input','capture.txt']),redirect_stderr(StringIO()),patch('interactive.run_menu') as menu:
            with self.assertRaises(SystemExit): main()
            menu.assert_not_called()
