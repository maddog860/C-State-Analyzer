"""Bundled offline observation library. No sampling, repair, or device identity.

Matches describe evidence, not confirmed causes. Rule IDs identify rules, not hosts.
Thresholds are provisional screens; the existing diagnostic status remains authoritative.
"""
from math import isfinite
from telemetry import PACKAGE_STATES

REVISION = 1
STATES = tuple(f'c{k}' for k in sorted(PACKAGE_STATES))
DEEP = tuple(f'c{k}' for k in sorted(PACKAGE_STATES) if k >= 6)


def number(value):
    return type(value) in (int, float) and isfinite(value)


def package(row):
    p = row['package_residency_percent']
    if not all(number(p.get(k)) and 0 <= p[k] <= 100 for k in STATES):
        return None
    return p if sum(p[k] for k in STATES) <= 100.05 else None


def evaluate(intervals, graphics, known_issue_indices=()):
    """Evaluate filtered schema-1 interval data plus the existing known-issue match.

    The caller supplies engine-validated data; duplicate rows do not contribute.
    Old filtered exports cannot establish the local-only known service match.
    """
    valid = [r for r in intervals if not r['duplicate']]
    quiet = [r for r in valid if number(r['cpu_activity_percent']) and
             0 <= r['cpu_activity_percent'] <= 5]
    complete = [r for r in quiet if package(r) is not None]
    deep = [r for r in complete if any(package(r)[k] > 0 for k in DEEP)]
    zero = [r for r in complete if all(package(r)[k] == 0 for k in STATES)]
    overlap = [r for r in zero if number(r['core_c7_overlap_lower_bound_percent']) and
               70 <= r['core_c7_overlap_lower_bound_percent'] <= 100]
    matches = []

    def add(rule_id, kind, title, rows, evidence, next_step):
        matches.append(dict(rule_id=rule_id, kind=kind, title=title,
                            intervals=[r['index'] for r in rows], evidence=evidence,
                            next_step=next_step))

    if len(quiet) >= 2 and len(deep) == len(quiet):
        add('idle.deep-observed', 'Healthy observation', 'Repeatable deep package idle', deep,
            f'{len(deep)}/{len(quiet)} quiet intervals report package C6 or deeper.',
            'Retain as a reference under comparable conditions; not certification of all settings.')
    # Do not describe a mixed capture as a persistent all-zero pattern.
    any_deep = any(package(r) is not None and any(package(r)[k] > 0 for k in DEEP) for r in valid)
    all_zero = len(quiet) >= 2 and len(zero) == len(quiet) and not any_deep
    if all_zero and len(overlap) >= 2:
        add('idle.zero-high-overlap', 'Failure candidate', 'Repeated zero package residency with high core overlap', overlap,
            f'{len(overlap)}/{len(quiet)} quiet intervals have all reported package states zero and C7 overlap lower bound >=70%.',
            'Verify counters and repeat under matched conditions; overlap is not uninterrupted idle and zeros do not prove a hardware restriction.')
    if all_zero:
        grouped = {}
        for g in (graphics or {}).get('intervals', []):
            grouped.setdefault(g['index'], []).append(g.get('gpu_active_percent'))
        values = [grouped.get(r['index'], []) for r in zero]
        if all(len(v) == 1 and number(v[0]) and 95 <= v[0] for v in values):
            low, high = min(v[0] for v in values), max(v[0] for v in values)
            add('graphics.active-with-zero-idle', 'Investigative pattern', 'Persistent reported GPU Active with zero package idle', zero,
                f'GPU Active {low:.2f}–{high:.2f}% across all {len(zero)} quiet all-zero intervals; {len(overlap)} meet the C7 overlap screen.',
                'Compare graphics telemetry with a healthy capture under the same OS and display conditions. GPU Active is not render utilization or RC6; cause unresolved.')
    known = [r for r in valid if r['index'] in known_issue_indices]
    if known:
        add('software.virtualsmc-sequoia-perfpower', 'Known issue candidate', 'VirtualSMC / PerfPowerServices workload pattern', known,
            'Existing Sequoia 15.4+ / pre-1.3.6 VirtualSMC rule matched the same-interval service, kernel and zero-residency evidence.',
            'Check the documented compatibility fix and repeat after a user-approved update. See existing diagnostic notes for upstream references.')
    return dict(revision=REVISION, quiet_intervals=len(quiet), valid_intervals=len(valid), matches=matches)
