"""Conservative, replaceable diagnostic rules. No personal identifiers or repair actions."""
from telemetry import complete_package, overlap, PACKAGE_STATES
from workload import parse_tasks, quality


def rows_for(samples, physical, logical=None):
    rows = []
    for index, s in enumerate(samples, 1):
        single = set(s['packages']) == {0} and not s['duplicate']
        b = overlap(s, physical) if single else None
        core = sum(c['states'][7] for c in s['cores'].values()) / physical if b is not None else None
        pkg = s['packages'][0]['states'] if single and complete_package(s) else None
        d, _ = parse_tasks(s.get('task_sections', [])) if not s['duplicate'] else (None, None)
        cpu = d['total'][0] if d else None
        screen = quality(cpu, logical) if cpu is not None else 'unclassified'
        rows.append(dict(index=index, seconds=s['seconds'], core=core, bound=b, pkg=pkg,
                         cpu=cpu, screen=screen, tasks=d))
    return rows


def residency_table(samples, physical, logical=None):
    def f(v): return f'{v:6.2f}' if v is not None else '   n/a'
    text = ['\nPer-interval residency (%; missing = n/a):',
            '  #   sec    CPU ms/s  Core C7  C7 LB   ' + ' '.join(f'C{k:>2}   ' for k in sorted(PACKAGE_STATES))]
    for r in rows_for(samples, physical, logical):
        p = r['pkg'] or {}
        text.append(f" {r['index']:2} {f(r['seconds'])} {f(r['cpu']):>10} {f(r['core']):>8} {f(r['bound'])}  " + ' '.join(f(p.get(k)) for k in sorted(PACKAGE_STATES)))
    text.append('  C7 LB is a guaranteed overlap bound if counters are accurate, not measured synchronization. Zero does not prove no overlap.')
    return '\n'.join(text)


def known_smc_matches(rows, os_version, drivers):
    # Narrow rule: documented Sequoia issue, numeric versions only; thresholds are screening heuristics.
    try:
        os_v = tuple(int(x) for x in os_version.split('.'))
        smc_v = tuple(int(x) for x in drivers['as.vit9696.VirtualSMC'].split('.'))
    except (KeyError, ValueError, AttributeError):
        return []
    if not ((15,4) <= os_v < (16,) and (1,0,0) <= smc_v < (1,3,6)):
        return []
    matches = []
    for r in rows:
        d = r['tasks']
        if not d or d['detail_reason'] is not None or r['pkg'] is None or any(r['pkg'].values()):
            continue
        perf = sum(v for n,v in d['local_rows'] if n == 'PerfPowerServices')
        kernel = d['kernel'][0] if d['kernel'] else 0
        if perf >= 400 and kernel >= 200:
            matches.append(r['index'])
    return matches


def known_smc(rows, os_version, drivers):
    matches = known_smc_matches(rows, os_version, drivers)
    if not matches:
        return None
    return ('Known issue candidate: VirtualSMC / PerfPowerServices excessive CPU activity '
            f'(intervals {", ".join(map(str,matches))}; VirtualSMC {drivers["as.vit9696.VirtualSMC"]}).\n'
            '  Matching known system-service workload and zero package residency; thresholds are heuristic.\n'
            '  Check compatible VirtualSMC release containing the 15.4+ fix; repeat capture after any user-approved update.\n'
            '  https://github.com/acidanthera/bugtracker/issues/2480\n'
            '  https://github.com/acidanthera/VirtualSMC/releases/tag/1.3.6')


def assess(rows, os_version='', drivers=None):
    complete = [r for r in rows if r['pkg'] is not None]
    quiet = [r for r in complete if r['screen'] == 'low CPU activity']
    deep = [r for r in quiet if any(r['pkg'].get(k,0)>0 for k in (6,7,8,9,10))]
    anomaly = [r for r in quiet if r['bound'] is not None and r['bound'] >= 70 and not any(r['pkg'].values())]
    zero = [r for r in complete if not any(r['pkg'].values())]
    notes = []
    if deep and anomaly:
        status = 'Mixed evidence — inconsistent idle behavior'
        notes.append(f'{len(deep)} quiet interval(s) report package C6 or deeper; {len(anomaly)} quiet interval(s) show C7 overlap bound >=70% with zero reported package residency. Repeat for a stable reference; cause unresolved.')
    elif anomaly:
        status = 'Failure signature candidate' if len(anomaly) >= 2 else 'Warning — single-interval observation'
        notes.append(f'{len(anomaly)} quiet interval(s) with C7 overlap bound >=70% and zero reported package residency. Check counter validity and platform constraints; cause unresolved.')
    elif len(deep) >= 2 and len(deep) == len(quiet):
        status = 'Healthy deep-idle behavior observed'
        notes.append(f'{len(deep)} quiet intervals report package C6 or deeper. This is not certification of all settings.')
    elif deep:
        status = 'Deep idle observed — limited or mixed evidence'
        notes.append(f'{len(deep)} quiet interval(s) show deep package idle; repeat for a stable reference.')
    elif complete and not quiet:
        status = 'Indeterminate — no low-CPU interval'
        notes.append('Workload may prevent package idle; allow system to settle and repeat.')
    else:
        status = 'Indeterminate — further evidence needed'
        notes.append('No repeatable healthy or failure pattern established from available counters.')
    if zero:
        quiet_zero = sum(r['screen'] == 'low CPU activity' for r in zero)
        notes.append(f'{len(zero)}/{len(complete)} complete intervals report all package idle states zero ({quiet_zero} screened low CPU activity). Reported zeros alone do not establish a fault.')
    if deep and len(deep) < len(quiet) and not anomaly: notes.append('Quiet intervals differ; behavior is mixed.')
    known = known_smc(rows, os_version, drivers or {})
    if known:
        notes.append(known)
    return status, notes
