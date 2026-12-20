"""Interactive live CLI; only the bounded native sampler is elevated."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
import os
import re
import subprocess
import sys
from version import VERSION
from cli_options import build_parser
from platform_info import intel_macos, physical_cores, logical_cpus
from platform_diagnostics import query, report_platform
from telemetry import parse_samples, mean_pairs, reconcile_nvme_zeros
from session_data import summary_data, structured_text
from signatures import rows_for, residency_table
from report import report
from workload import report_workload
from report_log import save_report, save_structured
from pcie import MSI, pci_mapping, read_ioreg


def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')


def host_info():
    info = {}
    for key, argv, pattern in [
        ('version', ['/usr/bin/sw_vers','-productVersion'], r'\d+(?:\.\d+){1,3}'),
        ('build', ['/usr/bin/sw_vers','-buildVersion'], r'[0-9A-Za-z]{1,20}'),
        ('cpu', ['/usr/sbin/sysctl','-n','machdep.cpu.brand_string'], r'[A-Za-z0-9 .()@+\-]{1,100}')]:
        raw, error = query(argv)
        value = raw.strip()
        if not error and re.fullmatch(pattern,value): info[key] = value
    return info


def render(fn, *args):
    buf = StringIO()
    with redirect_stdout(buf): result = fn(*args)
    return buf.getvalue(), result


def capture(advanced=False, *, sampler=None):
    n = 6 if advanced else 3
    argv = ['/usr/bin/powermetrics','-i','10000','-n',str(n),'-a','0','-s','tasks,cpu_power,gpu_power,interrupts','-r','wakeups','--show-process-samp-norm']
    if advanced:
        argv.append('--show-usage-summary')
    info = host_info(); physical = physical_cores(); logical = logical_cpus()
    if physical and logical and logical < physical: logical = None
    if sampler is None:
        subprocess.run(['/usr/bin/sudo','-v'], check=True)
        print(f'Collecting {n} ten-second intervals. Leave the machine undisturbed.', flush=True)
        start = now()
        proc = subprocess.run(['/usr/bin/sudo','-n',*argv], check=True, stdout=subprocess.PIPE,
                              text=True, errors='replace', timeout=n*10+45)
        end = now(); raw = proc.stdout
    else:
        raw, start, end = sampler(argv)
    samples = parse_samples(raw)
    if not samples or not any(s['packages'] and not s['duplicate'] for s in samples):
        raise ValueError('No usable package samples; capture not replaced.')
    mapping = {}; mapping_status = 'Not collected in standard mode; choose advanced diagnostics.'
    platform_text = ''; platform = {}
    if advanced:
        try: mapping,mapping_status = pci_mapping(read_ioreg(MSI),read_ioreg('IOPCIDevice'))
        except (OSError,ValueError,subprocess.SubprocessError) as e: mapping_status = 'Registry query failed: '+type(e).__name__
        reconcile_nvme_zeros(raw, samples, mapping, n, logical)
        platform_text, platform = render(report_platform)
        platform = platform or {}
    return dict(samples=samples, physical=physical, logical=logical, info=info, start=start,end=end,
                argv=argv, advanced=advanced, mapping=mapping, mapping_status=mapping_status,
                platform_text=platform_text, platform=platform)


def summary(c):
    data = summary_data(c)
    info = c['info']; values = data['summary']
    status, notes = values['diagnostic_status'], values['notes']
    power, method = values['mean_package_power_w'], values['package_power_mean_method']
    cpu = values['cpu_activity_percent']
    print(f'\nC-State Analyzer {VERSION} | macOS {info.get("version","unknown")} ({info.get("build","unknown")})')
    print(f'CPU: {info.get("cpu","unknown")} | {c["physical"] or "?"} cores / {c["logical"] or "?"} logical CPUs')
    print(f'Capture: {c["start"]} to {c["end"]} | {"advanced" if c["advanced"] else "standard"}')
    if power is not None: print(f'Estimated mean package power: {power:.2f} W ({method})')
    if cpu is not None: print(f'CPU activity: {cpu:.2f}% of logical capacity (valid intervals)')
    print(residency_table(c['samples'],c['physical'],c['logical']))
    print('Diagnostic status: '+status)
    for note in notes: print('  '+note)
    library = data['signature_library']
    print(f"Signature library r{library['revision']}: {library['quiet_intervals']}/{library['valid_intervals']} quiet intervals")
    if not library['matches']: print('  No library match established; this does not rule out a problem.')
    for match in library['matches']:
        print(f"  [{match['rule_id']}] {match['kind']}: {match['title']}")
        print('    Intervals: '+', '.join(map(str, match['intervals'])))
        print('    '+match['evidence'])
        print('    '+match['next_step'])
    return status


def local_processes(c):
    print('\nLocal-only process view (not saved): top 10 names by largest individual sample-normalized CPU rate.')
    peaks = {}
    for r in rows_for(c['samples'],c['physical'],c['logical']):
        d = r['tasks']
        if not d or d['detail_reason'] is not None: continue
        for name,rate in d['local_rows']:
            if name not in peaks or rate > peaks[name][0]: peaks[name] = (rate,r['index'])
    if not peaks: print('  Process detail unavailable or inconsistent.')
    else: print('   CPU ms/s   Interval   Process name')
    for name,(rate,index) in sorted(peaks.items(),key=lambda x:x[1][0],reverse=True)[:10]:
        safe = ''.join(ch if ch.isprintable() else '?' for ch in name)[:80]
        print(f'  {rate:9.2f}   {index:8}   {safe}')
    print('Rates are interval averages, not instantaneous CPU usage. Same-name processes are not summed.')
    print('Open Activity Monitor for live process investigation. Exited-task aggregates are omitted.')


def full_detail(c):
    report(c['samples'],c['mapping'],c['mapping_status'],c['physical'],'current host hw.physicalcpu')
    report_workload(c['samples'],c['logical'],c['physical'])
    print(c['platform_text'],end='')


def share_text(c, detailed=False):
    # Independent rendering: never copy the local process screen into an export.
    buf=StringIO()
    with redirect_stdout(buf):
        print('Diagnostic Signature / '+('detailed log' if detailed else 'shareable report'))
        summary(c)
        print('Sampler argv: '+' '.join(c['argv']))
        if detailed:
            full_detail(c)
        else:
            # Selected observations, not arbitrary names or a full process list.
            print('\nRelevant hardware/software observations:')
            if c['advanced']:
                for key,v in c['platform'].get('Selected loaded sensor/graphics drivers',{}).items(): print(f'  {key}: {v}')
                for key,v in c['platform'].get('XCPM',{}).items(): print(f'  XCPM {key}: {v} (snapshot; semantics may be unknown)')
                print('  '+c['mapping_status'])
                for v,label in sorted(c['mapping'].items()):
                    rates=[(s['irq'][(v,label[0])],s['seconds']) for s in c['samples'] if not s['duplicate'] and (v,label[0]) in s['irq']]
                    if rates:
                        rate,_=mean_pairs(rates); print(f'  {label[1]}: {rate:.2f} IRQ/s mean when listed ({len(rates)} intervals); not causal evidence.')
            else: print('  Advanced hardware/driver inventory not collected.')
            for key,label in [('gpu','GPU Active (not render utilization)'),('dc6','GPU DC6 (not RC6)')]:
                vals=[s[key] for s in c['samples'] if not s['duplicate'] and s[key] is not None]
                if vals: print(f'  {label}: {min(vals):.2f}–{max(vals):.2f}%')
        print('\nNo raw process list, PID, registry dump, serial number or network address included. Review before sharing.')
    return buf.getvalue()


def save(c, detailed):
    text=share_text(c,detailed)
    if not detailed: print(text)
    path=save_report(text,Path(__file__).resolve().parent,shareable=not detailed)
    print(f'Saved: {path.name} (application directory)')


def show_help():
    """Keep the help page visible until the user returns to the menu."""
    print(f"\nC-State Analyzer {VERSION} — Help / Information")
    print("=" * 62)
    print("""Read-only Intel macOS diagnostics for CPU and package idle behavior.
The analyzer measures and compares residency, workload and interrupts.
It suggests investigative leads; it does not repair or change settings.

MENU GUIDE
  S  Show current summary — redisplay the saved capture, without measuring again.
  1  Detailed measurements — review the current capture.
  2  Take advanced diagnostics — 60 seconds plus hardware snapshots.
  3  Local top processes — up to 10 names; never exported.
  4  Battery information — on-demand battery and health snapshot.
  5  Save detailed diagnostic log — privacy-filtered detail, saved only.
  6  Generate shareable report — Diagnostic Signature and evidence, shown and saved.
  7  Run standard capture again — replace capture after success.
  8  Help / info (also H or ?) — this page.
  J  Save structured data (JSON) — current capture and any requested battery snapshot; no new capture.
  Q  Quit — return to your normal Terminal prompt.
  Ctrl-C during capture cancels that measurement and retains the previous result.

READING THE RESULTS
  Core C7: deep idle of individual physical CPU cores.
  C7 overlap lower bound: minimum simultaneous idle fraction, not uninterrupted duration.
  Package C-states: reported idle of the processor package.
  Healthy: repeated deep package idle observed under low CPU activity.
  Failure candidate: evidence suggests a problem; cause not proven.
  Mixed evidence: quiet intervals show both deep idle and an anomalous zero-residency pattern.
  Known issue candidates are listed separately from the residency assessment.
  Indeterminate: more or quieter measurements may be needed.
  Battery warnings describe reported health, not proven idle blockers.

COMMAND-LINE REFERENCE (for developers and saved captures)""")
    print(build_parser().format_help().rstrip())
    print("""\nExample: python3 -B cstate_analyzer.py --interactive
Plain menu: python3 -B cstate_analyzer.py --interactive -noborder
Offline: python3 -B cstate_analyzer.py --input capture.txt --cores 4
Use the source machine's known topology for offline captures.
Live-only flags must not be used with saved captures.
The native powermetrics flags (-i, -n, -s, -r and
--show-process-samp-norm) belong to powermetrics, not this analyzer.
Only the native sampler requires elevated privileges. No background monitor.
Review exported reports before sharing.""")
    input("\nPress Enter to return to the main menu: ")


MENU_OPTIONS = (
    ('S', 'Show current summary', ''),
    ('1', 'Detailed measurements', ''),
    ('2', 'Take advanced diagnostics', ' (60 seconds + snapshots)'),
    ('3', 'Local top processes', ''),
    ('4', 'Battery information', ''),
    ('5', 'Save detailed diagnostic log', ' (saved only)'),
    ('6', 'Generate shareable report', ' (shown and saved)'),
    ('7', 'Run standard capture again', ''),
    ('8', 'Help / Info', ''),
    ('J', 'Save structured data (JSON)', ' (saved only)'),
    ('Q', 'Quit', ''),
)


def menu_text(border=True):
    """Fixed 48-column ASCII frame; no terminal width or theme changes."""
    if not border:
        return '\n' + '\n'.join(f'[{key}] {label}{detail}' for key, label, detail in MENU_OPTIONS)
    width = 46  # Interior columns, plus the two vertical borders.
    edge = '+' + '-' * width + '+'
    def row(text=''):
        return '|' + text.ljust(width) + '|'
    title = f'C-STATE ANALYZER v{VERSION}'
    lines = [edge, row(), row(title.center(width)), row(), edge, row()]
    lines.extend(row(f'   [{key}]  {label}') for key, label, _ in MENU_OPTIONS)
    lines.extend([row(), edge])
    return '\n' + '\n'.join(lines)


def run_menu(border=True):
    if not intel_macos() or not sys.stdin.isatty() or not sys.stdout.isatty() or os.geteuid()==0:
        print('Interactive mode requires an ordinary user in an Intel macOS Terminal.',file=sys.stderr); return 1
    c=None
    def attempt(advanced):
        try: return capture(advanced)
        except KeyboardInterrupt:
            print('Capture cancelled. Previous capture retained if available.'); return None
        except (OSError,ValueError,subprocess.SubprocessError) as e:
            print('Capture unsuccessful: '+type(e).__name__+'. Previous capture retained if available.'); return None
    try:
        c=attempt(False)
        if c: summary(c)
        else: print('\nNo usable capture yet.')
        while True:
            print(menu_text(border))
            choice=input('Select: ').strip().lower()
            if choice=='q': return 0
            if choice in ('2','7'):
                new=attempt(choice=='2')
                if new:
                    c=new
                    summary(c)
                    if choice=='2': full_detail(c); local_processes(c)
            elif choice=='4':
                from battery_health import show_battery
                snapshot = show_battery()
                if c is not None: c['battery'] = snapshot
            elif choice in ('8','h','help','?'): show_help()
            elif choice in ('s','1','3','5','6','j'):
                if not c: print('Run a successful capture first.'); continue
                try:
                    if choice=='s': summary(c)
                    elif choice=='1': full_detail(c)
                    elif choice=='3': local_processes(c)
                    elif choice=='j':
                        path=save_structured(structured_text(c),Path(__file__).resolve().parent)
                        print(f'Saved: {path.name} (application directory)')
                    else: save(c,choice=='5')
                except (OSError,ValueError) as e: print('Operation unsuccessful: '+type(e).__name__)
            else: print('Choose one of the listed options.')
    except (EOFError,KeyboardInterrupt): print('\nExiting.'); return 0
