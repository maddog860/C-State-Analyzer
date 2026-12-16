"""Shared command-line options for CLI and interactive help."""
import argparse
import sys
from version import VERSION

NO_BORDER_FLAGS = ('-noborder', '--no-border', '-noboarder')


def build_parser():
    # Python 3.14 enables automatic ANSI coloring for help. The embedded
    # reference and standalone CLI must stay identical on TTYs and pipes.
    options = {'color': False} if sys.version_info >= (3, 14) else {}
    p = argparse.ArgumentParser(**options, prog="cstate_analyzer.py", description="Read-only modular C-State Analyzer. Pipe native powermetrics text or use --input.")
    p.add_argument('--interactive', action='store_true', help='Launch the guided live diagnostic menu.')
    p.add_argument(*NO_BORDER_FLAGS, dest='no_border', action='store_true', help='Use the plain interactive menu without the ASCII border.')
    p.add_argument('--version', action='version', version=VERSION)
    p.add_argument('--input', help='Read saved capture instead of stdin; specify its physical core count with --cores.')
    p.add_argument('--cores', type=int, help='Override physical core count; for offline captures, use known source topology.')
    p.add_argument('--workload', action='store_true', help='Analyze tasks sampler from the same capture; requires -s tasks; add --show-process-samp-norm for task CPU detail.')
    p.add_argument('--logical-cpus', type=int, help='Known logical CPU count for workload normalization; required for offline capacity percentages.')
    p.add_argument('--sensors', action='store_true', help='Collect optional current-host battery telemetry after the capture.')
    p.add_argument('--platform', action='store_true', help='Collect optional current-host platform diagnostics after the capture.')
    p.add_argument('--pci-map', action='store_true', help='Query current host IORegistry; valid only for same-session capture.')
    p.add_argument('--skip-first', action='store_true', help='Exclude first parsed interval of this input (optional warm-up).')
    p.add_argument('--debug-irq', action='store_true', help='Include unmatched interrupt vector and names; review before sharing.')
    p.add_argument('-log', '--log', action='store_true', help='Save the formatted report beside this script, with a unique timestamped filename.')
    return p
