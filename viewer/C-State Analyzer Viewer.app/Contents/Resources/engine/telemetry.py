"""Parse powermetrics text; retain missing data and validate residency totals."""
import re
import math

NUMBER = r'([0-9]+(?:\.[0-9]+)?)'
STATES = re.compile(r'\bC(\d+):\s*' + NUMBER + '%')
POWER = re.compile(r'package power\s*\([^)]*\):\s*' + NUMBER + r'\s*W', re.I)
RESIDENCY = re.compile(r'(Core|Package) (\d+) C-state residency:\s*' + NUMBER + r'%\s*\(([^)]*)\)')
IRQ = re.compile(r'Vector (0x[0-9a-fA-F]+)\(([^)]*)\):\s*' + NUMBER + r'\s+interrupts/sec')
GPU = re.compile(r'^\s*GPU Active:\s*' + NUMBER + '%')
DC6 = re.compile(r'GPU 0 DC6 Residency\s*:\s*' + NUMBER + '%')
ELAPSED = re.compile(r'\((' + r'[0-9]+(?:\.[0-9]+)?' + r')ms elapsed\)')
PACKAGE_STATES = {2, 3, 6, 7, 8, 9, 10}
CORE_STATES = {3, 6, 7}


def parse_residency(total, raw):
    pairs = [(int(k), float(v)) for k, v in STATES.findall(raw)]
    states = dict(pairs)
    # Printed values are rounded to hundredths. Allow for aggregate rounding too.
    tolerance = .005 * (len(pairs) + 1) + .000001
    good = (bool(pairs) and len(pairs) == len(states)
            and all(math.isfinite(v) and 0 <= v <= 100 for v in states.values())
            and math.isfinite(total) and 0 <= total <= 100
            and sum(states.values()) <= 100 + tolerance
            and abs(sum(states.values()) - total) <= tolerance)
    return {'states': states, 'total': total, 'consistent': good}


def new_sample():
    return dict(cores={}, packages={}, irq={}, power=None, gpu=None, dc6=None,
                duplicate=False, seconds=None, header=False, task_sections=[])


def parse_samples(text):
    samples = []
    sample = new_sample()
    has_headers = '*** Sampled system activity' in text
    def flush():
        if sample['header'] or any(sample[k] for k in ('cores', 'packages', 'irq')) or any(sample[k] is not None for k in ('power', 'gpu', 'dc6')):
            samples.append(sample)
    task_section = None
    for line in text.splitlines():
        if '*** Sampled system activity' in line:
            flush(); sample = new_sample(); sample['header'] = True
            task_section = None
            if (m := ELAPSED.search(line)):
                seconds = float(m[1]) / 1000
                if math.isfinite(seconds) and seconds > 0:
                    sample['seconds'] = seconds
            continue
        if has_headers and not sample['header']:
            continue
        if sample['header'] and line.strip() == '*** Running tasks ***':
            task_section = []
            sample['task_sections'].append(task_section)
            continue
        if task_section is not None:
            if line.lstrip().startswith('***'):
                task_section = None
            else:
                task_section.append(line)
                continue
        if (m := POWER.search(line)):
            if not has_headers and sample['power'] is not None:
                flush(); sample = new_sample()
            elif sample['power'] is not None:
                sample['duplicate'] = True
            sample['power'] = float(m[1])
        elif (m := RESIDENCY.search(line)):
            group = sample['cores' if m[1] == 'Core' else 'packages']
            idx = int(m[2]); sample['duplicate'] |= idx in group
            group[idx] = parse_residency(float(m[3]), m[4])
        elif (m := IRQ.search(line)) and sample['header']:
            key = (int(m[1], 16), m[2])
            sample['irq'][key] = sample['irq'].get(key, 0.) + float(m[3])
        elif (m := GPU.search(line)):
            sample['duplicate'] |= sample['gpu'] is not None
            sample['gpu'] = float(m[1])
        elif (m := DC6.search(line)):
            sample['duplicate'] |= sample['dc6'] is not None
            sample['dc6'] = float(m[1])
    flush()
    return samples


def complete_package(sample):
    p = sample['packages'].get(0)
    return bool(not sample['duplicate'] and p and p['consistent'] and PACKAGE_STATES <= p['states'].keys())


def overlap(sample, count):
    cores = sample['cores']
    if (not count or sample['duplicate'] or set(cores) != set(range(count)) or
        not all(c['consistent'] and CORE_STATES <= c['states'].keys() for c in cores.values())):
        return None
    values = [c['states'][7] for c in cores.values()]
    return max(0., sum(values) - .005 * count - 100 * (count - 1))


def mean_pairs(pairs):
    """Return mean and method; never substitute invented durations."""
    if not pairs:
        return None, 'unavailable'
    if all(t is not None and t > 0 for _, t in pairs):
        return sum(v*t for v,t in pairs) / sum(t for _,t in pairs), 'time-weighted'
    return sum(v for v,_ in pairs) / len(pairs), 'unweighted (duration missing)'
