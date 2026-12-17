"""Task checks supplied by callers, kept separate from response counts."""
from collections import defaultdict
import sqlite3
import statistics
import time

import routing_decision as core
import routing_state as state


def record(ledger, run_id, workload, check, adapter, model, effort, passed, elapsed_ms,
           tokens=None, cost_usd=None):
    if not ledger.settings.enabled:
        raise ValueError("observability_disabled")
    key = state.identifier(run_id, allow_unassigned=False)
    if (not all(state.label(s) for s in (workload, check, model))
            or adapter not in ('native', 'local')
            or effort not in core.EFFORTS | ({'default'} if adapter == 'local' else set())
            or type(passed) is not bool or state.count(elapsed_ms) is None
            or (tokens is not None and state.count(tokens) is None)
            or (cost_usd is not None and not core.number(cost_usd, 0, 10**6))):
        raise ValueError("invalid_measurement")
    with ledger.connect() as db:
        try:
            db.execute('INSERT INTO outcomes VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (key, time.time(), workload, check, adapter, model, effort,
                        int(passed), elapsed_ms, tokens, cost_usd))
        except sqlite3.IntegrityError:
            raise ValueError('duplicate_run') from None
        ledger.prune(db)
    return {'recorded': key}


def compare(ledger, workload, check):
    if not all(state.label(s) for s in (workload, check)):
        raise ValueError('invalid_label')
    if not ledger.settings.enabled or not ledger.path.exists():
        return []
    groups = defaultdict(list)
    with ledger.connect() as db:
        ledger.prune(db)
        for row in db.execute('''SELECT adapter, model, effort, passed, elapsed_ms, tokens, cost
                                  FROM outcomes WHERE workload=? AND check_id=?''', (workload, check)):
            groups[row[:3]].append(row[3:])
    result = []
    for (adapter, model, effort), rows in sorted(groups.items()):
        passed, elapsed, tokens, costs = zip(*rows)
        wins = sum(passed)
        result.append(dict(adapter=adapter, model=model, effort=effort, runs=len(rows),
                           passed=wins, success_rate=wins / len(rows),
                           median_ms=statistics.median(elapsed),
                           tokens_per_success=sum(tokens)/wins if wins and None not in tokens else None,
                           usd_per_success=sum(costs)/wins if wins and None not in costs else None))
    return result


def adapt(result, evidence, overrides, prefer_local=False):
    """Conservative advisory change only among previously admitted choices."""
    current = result['recommendation']
    if (overrides != core.Overrides() or prefer_local
            or result['provenance']['used_provider'] != 'rules'):
        return 'explicit_policy'
    def key(row):
        return row['adapter'], row['model'], row['effort']
    rows = {key(row): row for row in evidence if row['runs'] >= 5}
    baseline = rows.get(key(current))
    if not baseline:
        return 'insufficient_history'
    eligible = []
    for choice in result['provenance']['admitted_choices']:
        row = rows.get(key(choice))
        if not row or row['success_rate'] < max(0.8, baseline['success_rate']):
            continue
        # Require comparable measurements, no measured regressions, and a
        # meaningful improvement before departing from the parent's fallback.
        metrics = ['median_ms', 'tokens_per_success', 'usd_per_success']
        if any(baseline[m] is not None and (row[m] is None or row[m] > baseline[m]) for m in metrics):
            continue
        if (row['success_rate'] > baseline['success_rate'] or
                any(baseline[m] and row[m] <= 0.8 * baseline[m] for m in metrics)):
            eligible.append((-row['success_rate'], row['median_ms'], choice['id']))
    if not eligible:
        return 'retain_fallback'
    return {'candidate_id': min(eligible)[2]}
