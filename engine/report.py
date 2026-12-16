"""Human-readable report. No raw registry, boot args or task identifiers."""
from collections import defaultdict
from version import VERSION
from telemetry import complete_package, overlap, mean_pairs


def report(samples, mapping, mapping_status, count, count_source, debug=False):
    if not samples:
        raise ValueError('No recognized samples. Supply native powermetrics text or use --input.')
    valid = [s for s in samples if not s['duplicate']]
    complete = [s for s in valid if complete_package(s)]
    if not any(s['packages'] for s in valid):
        raise ValueError('No unambiguous package samples found.')
    print(f'C-State Analyzer {VERSION} | Intel macOS text capture')
    print(f'Samples: {len(samples)}; duplicate samples excluded: {len(samples)-len(valid)}; complete package-0: {len(complete)}/{len(samples)}')
    if not all(s['header'] for s in samples):
        print('Headerless input: elapsed time and IRQ attribution unavailable; sample boundaries inferred from power lines.')
    inconsistent = sum(not r['consistent'] for s in valid for r in [*s['cores'].values(), *s['packages'].values()])
    print(f'Residency aggregate/state inconsistencies: {inconsistent} (not a test of hardware counter validity)')
    if any(len(s['packages']) > 1 or any(k != 0 for k in s['packages']) for s in valid):
        print('Warning: multiple/nonzero package indices observed; overlap not attributed to a single package.')
        count = None
    powers = [(s['power'], s['seconds']) for s in valid if s['power'] is not None and s['packages']]
    if powers:
        mean, method = mean_pairs(powers)
        print(f'Estimated package power: mean {mean:.2f} W ({method}); min {min(v for v,_ in powers):.2f} W; n={len(powers)}')
    zero = sum(all(v == 0 for v in s['packages'][0]['states'].values()) for s in complete)
    print(f'All reported package states C2-C10 zero: {zero}/{len(complete)} complete samples')
    print(f'Physical cores: {count if count else "unknown"} ({count_source})')
    bounds = [(b,s) for s in valid if (b := overlap(s,count)) is not None and set(s['packages']) == {0}]
    print(f'Core topology and residency checks passed: {len(bounds)}/{len(valid)} samples')
    if bounds:
        bound,best = max(bounds, key=lambda x:x[0]); cores = best['cores']
        print(f'Best core C7 sample: mean {sum(c["states"][7] for c in cores.values())/count:.2f}%; simultaneous lower bound {bound:.2f}% (rounding adjusted)')
        print('  Assumes accurate counters covering the same interval; does not establish continuous idle duration.')
        states = sorted(set.intersection(*(set(c['states']) for c in cores.values())))
        print('  Core   ' + '  '.join(f'{"C" + str(k):>7}' for k in states))
        for i,c in sorted(cores.items()):
            print(f'  {i:>4}   ' + '  '.join(f'{c["states"][k]:6.2f}%' for k in states))
        print('  Mean   ' + '  '.join(f'{sum(c["states"][k] for c in cores.values())/count:6.2f}%' for k in states))
        print('  Only reported states shown; missing active/shallow time is not an error.')
        hits = sum(b >= 70 and complete_package(s) and all(v == 0 for v in s['packages'][0]['states'].values()) for b,s in bounds)
        if hits:
            print(f'  Finding: high simultaneous core idle with zero reported package residency in {hits} interval(s); not a causal diagnosis.')
    else:
        print('Core overlap unavailable: requires known physical topology and consistent complete counters.')
    from signatures import residency_table
    print(residency_table(samples, count))
    gpu = [s['gpu'] for s in valid if s['gpu'] is not None]
    dc6 = [s['dc6'] for s in valid if s['dc6'] is not None]
    if gpu: print(f'GPU Active: {min(gpu):.2f}–{max(gpu):.2f}% (as reported; not render utilization)')
    if dc6: print(f'GPU DC6: {min(dc6):.2f}–{max(dc6):.2f}% (not RC6)')
    print('\nPCIe interrupt observations:'); print('  ' + mapping_status)
    series = defaultdict(list); unmatched = defaultdict(int)
    for s in valid:
        for (v,node),rate in s['irq'].items():
            if v in mapping and mapping[v][0] == node:
                series[(v,mapping[v][1])].append((rate,s['seconds'],overlap(s,count)))
            else:
                unmatched[(v,node)] += 1
    for (v,label),rows in sorted(series.items(),key=lambda x:max(r[0] for r in x[1]),reverse=True):
        rate,method = mean_pairs([(r,t) for r,t,_ in rows])
        print(f'  {label} (0x{v:02x}): max interval-average {max(r for r,_,_ in rows):.2f}/s; mean when listed {rate:.2f}/s ({method}); listed {len(rows)}/{len(valid)}')
        if all(t is not None for _,t,_ in rows):
            print(f'    Observed intervals: {sum(t for _,t,_ in rows):.2f}s; estimated interrupts during listed intervals: {sum(r*t for r,t,_ in rows):.0f}')
        # Show paired evidence rather than unreliable coefficients from small samples.
        paired = [(r,b) for r,_,b in rows if b is not None]
        if paired and count:
            print('    Paired IRQ/s : C7 overlap lower bound %: ' + ', '.join(f'{r:.1f}:{b:.1f}' for r,b in paired[:12]) + (' ...' if len(paired)>12 else ''))
    if not series: print('  No uniquely mapped interrupt observations.')
    if debug:
        import re
        print('  Unmatched vector/name pairs (observations, not zero-filled):')
        for (v,node),n in sorted(unmatched.items()):
            safe = node if re.fullmatch(r'[A-Za-z0-9_,.-]{1,64}',node) else '[name omitted]'
            print(f'    0x{v:02x} {safe}: {n}')
    print('  Registry match is not causal evidence; missing lines are not assumed zero.')
    print('\nDiagnostic leads (not proven causes):')
    if complete and zero == len(complete):
        print('  - Independently verify package counters and hardware package-state limit.')
        print('  - Investigate platform/PCIe power constraints; IRQ rates do not prove link power state.')
        if gpu and min(gpu) >= 99:
            print('  - Investigate graphics power telemetry, including actual RC6 if available.')
    elif not complete:
        print('  - Obtain consistent and complete package counters before interpreting residency.')
    else:
        print('  - Nonzero package residency observed; compare with a controlled idle reference.')
    print('  No configuration changes recommended automatically.')
