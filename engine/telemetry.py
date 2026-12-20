"""Parse powermetrics text; retain missing data and validate residency totals."""
import re
import math
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR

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
    # A final summary is not another interval (nor part of the last sample).
    text = text.split("\n*** Summary system activity", 1)[0]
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


# Native text prints milliseconds and IRQ/s to two decimal places on the
# verified Intel build. Only accept an integer count if rounding both printed
# quantities leaves exactly one possible nonnegative integer.
def _rounded_irq_count(rate_text, ms_text):
    if not all(re.fullmatch(r"[0-9]{1,12}\.[0-9]{2}", x)
               for x in (rate_text, ms_text)):
        return None
    rate, ms = Decimal(rate_text), Decimal(ms_text)
    half = Decimal("0.005")
    if ms <= half:
        return None
    low = max(Decimal(0), rate-half) * (ms-half) / 1000
    high = (rate+half) * (ms+half) / 1000
    lo = int(low.to_integral_value(rounding=ROUND_CEILING))
    hi = int(high.to_integral_value(rounding=ROUND_FLOOR))
    return lo if lo == hi else None


def _irq_table(block, logical):
    # Require precisely one full native interrupt table, every expected CPU,
    # and no malformed rows. Fail closed on other OS output layouts.
    lines = block.splitlines()
    header = ELAPSED.search(lines[0]) if lines else None
    if not header or not re.fullmatch(r"[0-9]{1,12}\.[0-9]{2}", header[1]):
        return None
    headings = [i for i, line in enumerate(lines)
                if re.fullmatch(r"\*{4}\s+Interrupt distribution\s+\*{4}", line.strip())]
    if len(headings) != 1:
        return None
    ms = header[1]
    cpus, rows = set(), {}
    cpu = None
    for line in lines[headings[0]+1:]:
        line = line.strip()
        if not line:
            continue
        if line.startswith("***"):
            break
        if (m := re.fullmatch(r"CPU ([0-9]{1,3}):", line)):
            cpu = int(m[1])
            if cpu in cpus:
                return None
            cpus.add(cpu)
        elif cpu is not None and (m := IRQ.fullmatch(line)):
            key = (cpu, int(m[1], 16), m[2])
            if key in rows:
                return None
            rows[key] = m[3]
        else:
            return None
    if cpus != set(range(logical)) or {key[0] for key in rows} != cpus:
        return None
    return ms, rows


def reconcile_nvme_zeros(text, samples, mapping, expected, logical):
    """Mark missing *NVMe* graph observations only when the native summary
    reconciles to an exact integer total. Never alter parsed rates or make a
    claim about counters independently of powermetrics.
    """
    if (expected != 6 or len(samples) != expected or
            not isinstance(logical, int) or not 1 <= logical <= 512 or
            any(s["duplicate"] or not s["header"] for s in samples)):
        return
    parts = text.split("\n*** Summary system activity")
    if len(parts) != 2 or "*** Sampled system activity" in parts[1]:
        return
    blocks = parts[0].split("*** Sampled system activity")[1:]
    if len(blocks) != expected:
        return
    tables = [_irq_table(b, logical) for b in [*blocks, parts[1]]]
    if any(t is None for t in tables):
        return
    intervals, (summary_ms, summary_rows) = tables[:-1], tables[-1]
    # The real summary includes a tiny boundary overhead (0.10 ms in the
    # verified capture). Allow at most 10 ms over the full 60 s window.
    # Each rate is still independently converted with its own duration.
    if abs(sum(Decimal(ms) for ms, _ in intervals)-Decimal(summary_ms)) > Decimal("10"):
        return
    for vector, (node, label) in mapping.items():
        if label != "Non-volatile memory controller":
            continue
        key = (vector, node)
        missing = [i for i, sample in enumerate(samples) if key not in sample["irq"]]
        if not missing or len(missing) == expected:
            continue
        counts = []
        for i, (ms, rows) in enumerate(tables):
            relevant = [(name, rate) for (_, v, name), rate in rows.items() if v == vector]
            if any(name != node for name, _ in relevant):
                break
            if i < expected and relevant:
                parsed = samples[i]["irq"].get(key)
                if parsed is None or not math.isclose(parsed, sum(float(rate) for _, rate in relevant), rel_tol=1e-12, abs_tol=1e-12):
                    break
            values = [_rounded_irq_count(rate, ms) for _, rate in relevant]
            if any(v is None for v in values):
                break
            counts.append(sum(values) if values else None)
        if len(counts) != expected+1 or counts[-1] is None:
            continue
        if any((count is None) != (i in missing)
               for i, count in enumerate(counts[:-1])):
            continue
        # Missing rows may be treated as zeros only if the sum of every
        # observed count exhausts the final summary. Unresolved stays null.
        if sum(c for c in counts[:-1] if c is not None) == counts[-1]:
            for i in missing:
                samples[i].setdefault("irq_reconciled_zero", set()).add(key)
