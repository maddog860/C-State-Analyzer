"""Interpret the verified Intel Sonoma powermetrics tasks table. No raw task names in reports."""
import re
import math
from collections import defaultdict
from telemetry import mean_pairs, overlap, complete_package

HEADER = re.compile(r'^Name\s+ID\s+CPU ms/s\s+User%\s+Deadlines\s+\(<2 ms, 2-5 ms\)\s+Wakeups\s+\(Intr, Pkg idle\)$')
NORMAL_HEADER = re.compile(HEADER.pattern.replace(r"CPU ms/s\s+User%", r"CPU ms/s\s+samp ms/s\s+User%"))
N = r'(\d+(?:\.\d+)?)'
ROW = re.compile(r'^(.+?)\s+(-?\d+)\s+' + r'\s+'.join([N]*6) + r'\s*$')
NORMAL_ROW = re.compile(r'^(.+?)\s+(-?\d+)\s+' + r'\s+'.join([N]*7) + r'\s*$')
GROUPS = {
    'mds': 'Spotlight indexing', 'mds_stores': 'Spotlight indexing',
    'mdworker': 'Spotlight indexing', 'mdworker_shared': 'Spotlight indexing',
    'backupd': 'Backup service', 'backupd-helper': 'Backup service',
    'diskimagesiod': 'Disk image service', 'diskimages-helper': 'Disk image service',
    'WindowServer': 'WindowServer', 'Activity Monitor': 'System monitoring',
    'sysmond': 'System monitoring', 'HWMonitor': 'System monitoring',
    'powermetrics': 'Diagnostic sampler', 'airportd': 'Wireless services',
    'wifip2pd': 'Wireless services', 'wifianalyticsd': 'Wireless services',
    'bluetoothd': 'Bluetooth services', 'powerd': 'Power management',
}

def parse_tasks(sections):
    if not sections:
        return None, 'tasks table missing'
    if len(sections) != 1:
        return None, 'multiple tasks tables'
    lines = [x.strip() for x in sections[0] if x.strip()]
    normalized = bool(lines and NORMAL_HEADER.fullmatch(lines[0]))
    if not lines or not (normalized or HEADER.fullmatch(lines[0])):
        return None, 'unsupported tasks column layout'
    groups = defaultdict(lambda: [0., 0., 0.])
    total = None; kernel = None; seen = set(); rejected = 0; local_rows = []
    for line in lines[1:]:
        m = (NORMAL_ROW if normalized else ROW).fullmatch(line)
        if not m:
            rejected += 1; continue
        name, pid = m[1], int(m[2])
        vals = list(map(float, m.groups()[2:]))
        if not all(math.isfinite(x) for x in vals) or vals[2 if normalized else 1] > 100:
            rejected += 1; continue
        rates = (vals[1] if normalized else vals[0], vals[-2], vals[-1])
        if pid == -2 and name == 'ALL_TASKS':
            if total is not None:
                return None, 'duplicate ALL_TASKS summary'
            if normalized and abs(vals[0] - vals[1]) > .02:
                return None, 'ALL_TASKS normalization inconsistent'
            total = rates; continue
        if (pid < 0 and not (pid == -1 and name == 'DEAD_TASKS')) or pid in seen or (pid == 0 and name != 'kernel_task'):
            rejected += 1; continue
        seen.add(pid)
        if pid == 0 and name == 'kernel_task':
            kernel = rates; label = 'Kernel task'
        elif pid == -1:
            label = 'Exited tasks (aggregate)'
        else:
            label = GROUPS.get(name, 'Other tasks (names omitted)')
        if pid >= 0:
            local_rows.append((name, rates[0]))
        for i, v in enumerate(rates): groups[label][i] += v
    if total is None:
        return None, 'ALL_TASKS summary missing'
    # A malformed detail row does not invalidate an independently parsed summary.
    detail_cpu = sum(g[0] for g in groups.values())
    tolerance = .005 * (len(seen) + 1) + 1e-8  # two-decimal rounding per row and summary
    reason = ('sample-normalized CPU column missing' if not normalized else
              'detail CPU exceeds ALL_TASKS' if detail_cpu > total[0] + tolerance else
              'rejected detail rows' if rejected else None)
    return dict(total=total, kernel=kernel, groups=dict(groups), rejected=rejected,
                normalized=normalized, detail_reason=reason, local_rows=local_rows), None


def quality(cpu, logical):
    if not logical or logical < 0: return 'unclassified'
    pct = cpu / (10 * logical)
    if pct > 100.01: return 'capacity inconsistent'
    if pct <= 5: return 'low CPU activity'
    if pct <= 15: return 'moderate CPU activity'
    return 'high CPU activity'


def report_workload(samples, logical, physical):
    print('\nOptional workload diagnostics (same sampling intervals):')
    print(f'  Logical CPUs: {logical if logical else "unknown"}; normalization uses logical CPU capacity, not physical cores.')
    print('  CPU activity screening: low <=5%, moderate >5–15%, high >15% (heuristic, not a hardware idle criterion).')
    rows = []; unavailable = defaultdict(int)
    for i,s in enumerate(samples,1):
        if s['duplicate']:
            unavailable['duplicate telemetry interval'] += 1; continue
        data,reason = parse_tasks(s.get('task_sections', []))
        if data is None:
            unavailable[reason] += 1; continue
        rows.append((i,s,data))
    print(f'  Usable ALL_TASKS summaries: {len(rows)}/{len(samples)}')
    for reason,n in sorted(unavailable.items()): print(f'    {reason}: {n}')
    if not rows:
        print('  Workload unavailable; include tasks sampler with full sample headers.'); return
    print('  Sample   CPU ms/s   Capacity   Pkg wake/s   C7 overlap LB   Screen')
    for i,s,d in rows:
        cpu,_,wake = d['total']; q=quality(cpu,logical)
        cap = f'{cpu/(10*logical):.2f}%' if logical else 'n/a'
        b = overlap(s,physical) if set(s['packages']) == {0} else None
        bound = f'{b:.2f}%' if b is not None else 'n/a'
        print(f'  {i:6}   {cpu:8.2f}   {cap:>8}   {wake:10.2f}   {bound:>13}   {q}')
    avg,method = mean_pairs([(d['total'][0],s['seconds']) for _,s,d in rows])
    print(f'  Mean ALL_TASKS CPU: {avg:.2f} ms/s ({method}); {avg/1000:.3f} logical-CPU equivalents.')
    if logical and all(quality(d['total'][0],logical) != 'capacity inconsistent' for _,s,d in rows):
        print(f'  Mean logical CPU capacity used: {avg/(10*logical):.2f}%')
    for index,label in [(1,'Interrupt wakeups'),(2,'Package-idle wakeups')]:
        v,m = mean_pairs([(d['total'][index],s['seconds']) for _,s,d in rows]); print(f'  ALL_TASKS {label}: {v:.2f}/s ({m}, as attributed by powermetrics)')
    kernels = [(s,d) for _,s,d in rows if d['kernel'] is not None and all(k <= t+.01 for k,t in zip(d['kernel'],d['total']))]
    print(f'  Kernel split available: {len(kernels)}/{len(rows)} summaries')
    if kernels:
        k,m = mean_pairs([(d['kernel'][0],s['seconds']) for s,d in kernels]); other,_ = mean_pairs([(max(0,d['total'][0]-d['kernel'][0]),s['seconds']) for s,d in kernels]); print(f'    Kernel task CPU: {k:.2f} ms/s; remaining task CPU: {other:.2f} ms/s ({m})')
        kw,m = mean_pairs([(d['kernel'][2],s['seconds']) for s,d in kernels]); print(f'    Kernel task package-idle wakeups: {kw:.2f}/s ({m})')
    grouped = defaultdict(list)
    eligible = [(s,d) for _,s,d in rows if d['detail_reason'] is None]
    print(f'  Sample-normalized task CPU detail: {len(eligible)}/{len(rows)} summaries usable')
    reasons = defaultdict(int)
    for _,s,d in rows:
        if d['detail_reason']: reasons[d['detail_reason']] += 1
    for reason,n in sorted(reasons.items()): print(f'    {reason}: {n}; group CPU omitted for affected intervals.')
    if any(not d['normalized'] for _,s,d in rows):
        print('    For additive task CPU detail, include --show-process-samp-norm in powermetrics.')
    for s,d in eligible:
        for label,rates in d['groups'].items(): grouped[label].append((rates,s['seconds']))
    if grouped:
        print('  Task CPU detail (sample-normalized; means when group listed):')
        print('    CPU ms/s   Coverage   Group')
        details=[]
        for label,vals in grouped.items():
            cpu,_=mean_pairs([(v[0],t) for v,t in vals]); details.append((cpu,len(vals),label))
        for cpu,n,label in sorted(details,reverse=True): print(f'    {cpu:8.2f}   {n:3}/{len(eligible):<3}    {label}')
    print('  Group wakeup sums omitted: per-process wakeup normalization is not established.')
    print(f'  Rejected detail rows: {sum(d["rejected"] for _,s,d in rows)}; arbitrary names and process IDs omitted.')
    print('  Task wakeups are attribution metrics, not physical package residency or PCIe IRQ counts.')
    quiet = [(s,d) for _,s,d in rows if quality(d['total'][0],logical)=='low CPU activity']
    quiet_zero = sum(complete_package(s) and all(v==0 for v in s['packages'][0]['states'].values()) for s,d in quiet)
    print('  Workload-based diagnostic priorities (not proven causes):')
    if quiet_zero:
        print(f'    - {quiet_zero} low-CPU interval(s) still show zero reported package residency: prioritize package telemetry and platform constraints.')
    elif logical and not quiet:
        print('    - No low-CPU intervals: obtain a quieter capture before ruling out workload effects.')
    else:
        print('    - Workload evidence insufficient to prioritize package-level restrictions.')
    if any(quality(d['total'][0],logical)=='high CPU activity' for _,s,d in rows):
        print('    - High CPU activity in at least one interval: compare quieter intervals before interpreting idle behavior.')
    print('    - Low average CPU activity does not establish long uninterrupted idle or absence of wakeups.')
