#!/usr/bin/env python3
"""Read-only modular C-State Analyzer. Pipe native powermetrics text or use --input."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
from telemetry import parse_samples
from platform_info import intel_macos, physical_cores, logical_cpus
from report import report
from report_log import save_report
from cli_options import build_parser, NO_BORDER_FLAGS


def main():
    p = build_parser()
    args = p.parse_args()
    if args.interactive or args.no_border:
        if any(token not in ('--interactive', *NO_BORDER_FLAGS) for token in sys.argv[1:]):
            p.error('Interactive mode accepts only --interactive and the no-border option; choose diagnostics in the menu.')
        from interactive import run_menu
        return run_menu(border=not args.no_border)
    if len(sys.argv) == 1 and sys.stdin.isatty() and sys.stdout.isatty():
        from interactive import run_menu
        return run_menu()
    if args.cores is not None and not 1 <= args.cores <= 256: p.error('--cores must be 1–256')
    if args.logical_cpus is not None and not 1 <= args.logical_cpus <= 512: p.error('--logical-cpus must be 1–512')
    if args.logical_cpus is not None and args.cores is not None and args.logical_cpus < args.cores: p.error('Logical CPU count cannot be below physical core count.')
    if args.input and args.sensors: p.error('--sensors requires a live same-host capture, not --input.')
    if args.input and args.platform: p.error('--platform requires a live same-host capture, not --input.')
    if args.input and args.pci_map: p.error('Live registry cannot be safely attributed to a saved --input capture.')
    try:
        if args.input:
            with open(args.input, encoding='utf-8', errors='replace') as f: text = f.read()
        else: text = sys.stdin.read()
        samples = parse_samples(text)
        excluded_first = bool(args.skip_first and samples)
        if excluded_first:
            samples = samples[1:]
        count = args.cores
        source = 'explicit override' if count else 'not established'
        if count is None and not args.input:
            count = physical_cores()
            if count: source = 'current host hw.physicalcpu; assumes live same-host capture'
        mapping = {}; status = 'Mapping not requested.'
        if args.pci_map:
            if intel_macos():
                from pcie import MSI, pci_mapping, read_ioreg
                try: mapping,status = pci_mapping(read_ioreg(MSI),read_ioreg('IOPCIDevice'))
                except (OSError, ValueError, subprocess.SubprocessError) as e: status = 'Registry query failed: ' + type(e).__name__
            else: status = 'Live mapping requires Intel macOS.'
        output = StringIO()
        with redirect_stdout(output):
            if excluded_first:
                print('First parsed interval excluded by request.')
            report(samples,mapping,status,count,source,args.debug_irq)
            if args.workload:
                from workload import report_workload
                logical = args.logical_cpus
                if logical is None and not args.input:
                    logical = logical_cpus()
                if logical is not None and count is not None and logical < count:
                    logical = None
                report_workload(samples, logical, count)
            if args.platform:
                from platform_diagnostics import report_platform
                report_platform()
            if args.sensors:
                from battery import report_battery
                report_battery()
        formatted = output.getvalue()
        print(formatted, end='')
        if args.log:
            try:
                path = save_report(formatted, Path(__file__).resolve().parent)
            except OSError as e:
                print(f'Report displayed, but log could not be saved: {e.strerror or type(e).__name__}', file=sys.stderr)
                return 1
            print(f'Log saved: {path.name} (application directory)')
        return 0
    except (OSError, ValueError) as e:
        print(f'Analysis failed: {e}',file=sys.stderr); return 1

if __name__ == '__main__': sys.exit(main())
