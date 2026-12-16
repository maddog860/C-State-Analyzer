"""Workload regression tests with synthetic, non-identifying fixtures."""
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from test_analyzer import HEADER, POWER, PACKAGE, CORES
from telemetry import parse_samples
from workload import parse_tasks, quality, report_workload
from cstate_analyzer import main
from platform_info import logical_cpus
from types import SimpleNamespace

TABLE = '''Name                               ID     CPU ms/s  User%  Deadlines (<2 ms, 2-5 ms)  Wakeups (Intr, Pkg idle)
kernel_task 0 50.00 0.00 0.00 0.00 100.00 80.00
mdworker_shared 10 100.00 80.00 0.00 0.00 2.00 1.00
mdworker_shared 11 20.00 80.00 0.00 0.00 1.00 0.00
PrivateApplication 12 20.00 90.00 0.00 0.00 1.00 1.00
DEAD_TASKS -1 10.00 70.00 0.00 0.00 2.00 1.00
ALL_TASKS -2 200.00 70.00 0.00 0.00 106.00 83.00
'''
def normalize_table(table):
    lines = table.splitlines()
    result = [lines[0].replace('CPU ms/s  User%', 'CPU ms/s  samp ms/s  User%')]
    for line in lines[1:]:
        fields = line.split()
        fields.insert(3, fields[2])
        result.append(' '.join(fields))
    return '\n'.join(result) + '\n'

NORMAL_TABLE = normalize_table(TABLE)
CAPTURE = HEADER+'*** Running tasks ***\n'+TABLE+'\n**** Processor usage ****\n'+POWER+PACKAGE+CORES

class WorkloadTests(unittest.TestCase):
    def test_parse(self):
        s,=parse_samples(CAPTURE); d,e=parse_tasks(s['task_sections'])
        self.assertIsNone(e); self.assertEqual(d['total'],(200.,106.,83.)); self.assertEqual(d['kernel'],(50.,100.,80.))
        self.assertEqual(d['groups']['Spotlight indexing'],[120.,3.,1.]); self.assertEqual(d['groups']['Exited tasks (aggregate)'],[10.,2.,1.]); self.assertEqual(d['rejected'],0)
        self.assertEqual(s['power'],2.51)
    def test_missing(self):
        self.assertEqual(parse_tasks([]),(None,'tasks table missing'))
        self.assertEqual(parse_tasks([TABLE.splitlines()[:-1]])[1],'ALL_TASKS summary missing')
    def test_unknown_layout(self):
        self.assertEqual(parse_tasks([TABLE.replace('CPU ms/s','CPU %').splitlines()])[1],'unsupported tasks column layout')
    def test_duplicate_summary(self):
        self.assertEqual(parse_tasks([TABLE.splitlines()+[TABLE.splitlines()[-1]]])[1],'duplicate ALL_TASKS summary')
    def test_duplicate_section(self):
        s,=parse_samples(CAPTURE.replace('**** Processor usage ****','*** Running tasks ***\n'+TABLE+'**** Processor usage ****'))
        self.assertEqual(parse_tasks(s['task_sections'])[1],'multiple tasks tables')
    def test_duplicate_pid(self):
        d,e=parse_tasks([TABLE.splitlines()+[TABLE.splitlines()[2]]]); self.assertIsNone(e); self.assertEqual(d['rejected'],1); self.assertEqual(d['groups']['Spotlight indexing'][0],120)
    def test_bad_row(self):
        d,e=parse_tasks([TABLE.splitlines()+['broken row']]); self.assertIsNone(e); self.assertEqual(d['rejected'],1)
    def test_sample_alignment(self):
        s=parse_samples(CAPTURE+HEADER+POWER+PACKAGE+CORES+CAPTURE)
        self.assertEqual([len(x['task_sections']) for x in s],[1,0,1])
    def test_quality(self):
        self.assertEqual(quality(400,8),'low CPU activity'); self.assertEqual(quality(401,8),'moderate CPU activity'); self.assertEqual(quality(1201,8),'high CPU activity'); self.assertEqual(quality(9000,8),'capacity inconsistent'); self.assertEqual(quality(100,None),'unclassified')
    def test_report_privacy_and_priorities(self):
        with redirect_stdout(StringIO()) as out: report_workload(parse_samples(CAPTURE.replace(TABLE,NORMAL_TABLE)),8,4)
        text=out.getvalue(); self.assertIn('2.50%',text); self.assertIn('Kernel task CPU: 50.00',text); self.assertIn('1 low-CPU interval',text); self.assertNotIn('PrivateApplication',text); self.assertIn('Other tasks (names omitted)',text)
    def test_unknown_capacity(self):
        with redirect_stdout(StringIO()) as out: report_workload(parse_samples(CAPTURE),None,4)
        self.assertIn('unclassified',out.getvalue()); self.assertNotIn('Mean logical CPU capacity used',out.getvalue())
    def test_time_weighting(self):
        second=CAPTURE.replace('10000.00ms','20000.00ms').replace('200.00 70.00','500.00 70.00')
        with redirect_stdout(StringIO()) as out: report_workload(parse_samples(CAPTURE+second),8,4)
        self.assertIn('Mean ALL_TASKS CPU: 400.00 ms/s (time-weighted)',out.getvalue())
    def test_opt_in_logging(self):
        for enabled in (False,True):
            args=['analyzer','--cores','4','--logical-cpus','8','-log']+(['--workload'] if enabled else [])
            with patch('sys.argv',args), patch('sys.stdin',StringIO(CAPTURE)), patch('cstate_analyzer.save_report',return_value=Path('test.log')) as save, redirect_stdout(StringIO()) as out:
                self.assertEqual(main(),0); self.assertEqual('Optional workload diagnostics' in save.call_args.args[0],enabled); self.assertNotIn('PrivateApplication',out.getvalue())
    def test_short_lived_workers(self):
        # Numeric values from live capture; synthetic PIDs, partial table.
        table = NORMAL_TABLE.splitlines()[0] + '\n' + """mdworker_shared 101 326.87 7.40 69.78 0.00 0.00 0.00 0.00
mdworker_shared 102 328.63 7.35 69.85 0.00 0.00 0.00 0.00
mdworker_shared 103 324.49 7.19 71.04 0.00 0.00 0.00 0.00
ALL_TASKS -2 443.68 443.68 60.60 3.49 0.50 447.24 302.38
"""
        d,e = parse_tasks([table.splitlines()]); self.assertIsNone(e)
        self.assertAlmostEqual(d['groups']['Spotlight indexing'][0],21.94)
        self.assertEqual(d['total'],(443.68,447.24,302.38)); self.assertIsNone(d['detail_reason'])
    def test_normalized_excess_suppressed(self):
        t=NORMAL_TABLE.replace('100.00 100.00 80.00','100.00 500.00 80.00')
        d,e=parse_tasks([t.splitlines()]); self.assertIsNone(e); self.assertEqual(d['detail_reason'],'detail CPU exceeds ALL_TASKS')
        with redirect_stdout(StringIO()) as out: report_workload(parse_samples(CAPTURE.replace(TABLE,t)),8,4)
        self.assertIn('detail CPU exceeds ALL_TASKS',out.getvalue()); self.assertIn('Mean ALL_TASKS CPU: 200.00',out.getvalue()); self.assertNotIn('Spotlight indexing',out.getvalue())
    def test_legacy_summary_only(self):
        with redirect_stdout(StringIO()) as out: report_workload(parse_samples(CAPTURE),8,4)
        self.assertIn('sample-normalized CPU column missing',out.getvalue()); self.assertIn('Mean ALL_TASKS CPU: 200.00',out.getvalue()); self.assertNotIn('Spotlight indexing',out.getvalue())
    def test_normalized_duplicate_suppressed(self):
        t=NORMAL_TABLE+NORMAL_TABLE.splitlines()[2]+'\n'
        d,e=parse_tasks([t.splitlines()]); self.assertIsNone(e); self.assertEqual(d['detail_reason'],'rejected detail rows')
    def test_normalized_summary_disagreement(self):
        t=NORMAL_TABLE.replace('200.00 200.00 70.00','200.00 300.00 70.00')
        self.assertEqual(parse_tasks([t.splitlines()])[1],'ALL_TASKS normalization inconsistent')
    def test_normalized_wakeup_columns_and_policy(self):
        with redirect_stdout(StringIO()) as out: report_workload(parse_samples(CAPTURE.replace(TABLE,NORMAL_TABLE)),8,4)
        self.assertIn('ALL_TASKS Package-idle wakeups: 83.00/s',out.getvalue()); self.assertIn('Group wakeup sums omitted',out.getvalue()); self.assertIn('120.00',out.getvalue())
    def test_live_logical_count_mock(self):
        with patch('platform_info.intel_macos',return_value=True), patch('platform_info.subprocess.run',return_value=SimpleNamespace(stdout='8\n')) as run:
            self.assertEqual(logical_cpus(),8); self.assertEqual(run.call_args.args[0][-1],'hw.logicalcpu')

if __name__=='__main__': unittest.main()
