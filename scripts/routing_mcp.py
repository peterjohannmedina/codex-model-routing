"""Local stdio tools. Trust settings only from the user's fixed routing directory."""
import json
import subprocess
import time
import uuid
from dataclasses import asdict, replace
from typing import Literal

from mcp.server.fastmcp import FastMCP
from pydantic import StrictBool, StrictInt

import routing_benchmark as benchmark
import routing_catalog as catalog
import routing_decision as core
import routing_outcomes as outcomes
import routing_runtime as runtime
import routing_state as state

app = FastMCP("hybrid-routing")


def settings():
    root = state.state_root()
    path = root / 'config.json'
    config = runtime.Config.parse(core.load_file(path)) if path.exists() else runtime.Config()
    return config, state.Ledger(root, config.observability)


def switching():
    stage, enabled = 'unknown', False
    try:
        result = subprocess.run([catalog.cli_path() or 'codex', 'features', 'list'],
                                capture_output=True, text=True, timeout=8, check=True)
        for line in result.stdout.splitlines():
            parts = line.split()
            if parts[:1] == ['step_model_switching'] and len(parts) >= 3:
                stage, enabled = ' '.join(parts[1:-1]), parts[-1] == 'true'
    except (OSError, subprocess.SubprocessError):
        pass
    return dict(stage=stage, enabled=enabled, dispatch='host_only',
                stable_and_enabled=stage == 'stable' and enabled)


def conservation(root):
    path = root.parent / 'state' / 'codex-routing-usage.json'
    if not path.exists():
        return None
    data = core.load_file(path)
    return data.get('conservation_mode') is True or any(
        data.get(bucket, {}).get('used_percent', 0) >= 90 for bucket in ('session', 'weekly'))


@app.tool()
def routing_status(refresh_catalog: StrictBool = False) -> dict:
    """Show policy, host switching support and catalog. Refresh uses local Codex without inference."""
    config, ledger = settings()
    info = (catalog.refresh(ledger.root, ledger.root.parent) if refresh_catalog
            else catalog.public(catalog.load(ledger.root)))
    return dict(catalog_status=info['status'], models=info['models'],
                allowed_models=config.native.allowed_models, switching=switching(),
                saved_conservation=conservation(ledger.root), local_enabled=config.local.enabled,
                local_model=state.label(config.local.model), observability=config.observability.enabled)


def route(packet, overrides, execute=False, adaptive=False, workload=None, check=None):
    cfg, ledger = settings()
    if len(json.dumps(packet).encode()) > core.MAX_PACKET_BYTES:
        raise ValueError('packet_too_large')
    packet = dict(packet)
    if conservation(ledger.root):
        packet.update(conservation_mode=True, stronger_exception=False)
    native = catalog.load(ledger.root)
    if cfg.native.allowed_models is None and catalog.public(native)['status'] == 'queried':
        # Use a fresh host list when present. Never expand caller-supplied choices.
        cfg = replace(cfg, native=runtime.NativeConfig([m['id'] for m in native['models']]))
    override = core.Overrides.parse({} if overrides is None else overrides)
    started = time.monotonic()
    if execute:
        packet['require_local'] = True
        result = runtime.execute_local(packet, cfg, override, allow_local_inference=True,
                                       native_catalog=native)
    else:
        result = runtime.route(packet, cfg, override, native_catalog=native)
        if adaptive:
            evidence = outcomes.compare(ledger, workload, check)
            decision = outcomes.adapt(result, evidence, override, cfg.local.prefer_when_eligible)
            if isinstance(decision, dict):
                chosen = next(c for c in packet['candidates'] if c['id'] == decision['candidate_id'])
                result['recommendation'] = asdict(core.Candidate.parse(chosen))
                result['provenance'].update(adaptive='measured_improvement', used_provider='adaptive')
            else:
                result['provenance']['adaptive'] = decision
    selected = result.get('recommendation') or {}
    provenance = result.get('provenance', {})
    run_id = str(uuid.uuid4())
    event = dict(source='router', request_id=run_id, session_id='unassigned',
                 mode='local_execute' if execute else 'recommend',
                 model=selected.get('model'), adapter=selected.get('adapter'), effort=selected.get('effort'),
                 selected_candidate_id=selected.get('id'), selected_action=selected.get('action'),
                 admitted_choices=provenance.get('admitted_choices'),
                 execution_status=result.get('execution', {}).get('status', 'unobserved'),
                 elapsed_ms=round((time.monotonic()-started)*1000), **result.get('observations', {}))
    event.update(used_provider=provenance.get('used_provider'), local_status=provenance.get('local_status'),
                 local_enabled=cfg.local.enabled, policy_version=core.POLICY_VERSION)
    try:
        result['logged'] = ledger.put(event)
    except (ValueError, OSError, state.sqlite3.Error):
        result['logged'] = False
    result.update(run_id=run_id, elapsed_ms=event['elapsed_ms'], native_execution_started=False)
    if not execute:
        admitted = {c['id'] for c in provenance['admitted_choices']}
        result['excluded_ids'] = [c['id'] for c in packet['candidates'] if c['id'] not in admitted]
        result['ceilings'] = packet.get('ceilings', {})
        result['selection_basis'] = (provenance.get('adaptive') or
             ('configured_local_preference' if cfg.local.prefer_when_eligible and selected['adapter']=='local'
              else 'parent_fallback' if selected['id']==packet['fallback_id'] else 'first_admissible'))
        result['catalog_source'] = 'host_intersection' if cfg.native.allowed_models is not None else 'caller'
    return result


@app.tool()
def routing_recommend(packet: dict, overrides: dict | None = None, adaptive: StrictBool = False,
                      workload: str | None = None, check: str | None = None) -> dict:
    """Admit a v1 packet and recommend only. Optional local model probe, no inference.
    Pass direct user overrides separately. Adaptive ranking needs workload and check labels."""
    return route(packet, overrides, adaptive=adaptive, workload=workload, check=check)


@app.tool()
def routing_budget(packet: dict, overrides: dict | None = None) -> dict:
    """Check token, USD and latency ceilings without inference. Local eligibility can probe /models."""
    result = route(packet, overrides)
    return {k: result[k] for k in ('recommendation','ceilings','excluded_ids','selection_basis','run_id')}


@app.tool()
def routing_explain(run_id: str) -> dict:
    """Retrieve one recorded selection with admitted alternatives and execution status."""
    key = state.identifier(run_id, allow_unassigned=False)
    _, ledger = settings()
    events = ledger.snapshot() if ledger.settings.enabled else []
    return next((event for event in events if event['source']=='router' and event['request_id']==key),
                {'status':'unavailable'})


@app.tool()
def routing_local_execute(packet: dict, authorized: StrictBool, overrides: dict | None = None) -> dict:
    """Send only the packet summary to the configured local provider after explicit task consent.
    Requires local_work_eligible and a matching local delegate candidate. Never calls a native fallback."""
    if not authorized:
        raise ValueError('local_inference_not_authorized')
    return route(packet, overrides, execute=True)


@app.tool()
def routing_record_outcome(run_id: str, workload: str, check: str, adapter: Literal['native','local'],
                           model: str, effort: str, passed: StrictBool, elapsed_ms: StrictInt,
                           tokens: StrictInt | None = None, cost_usd: float | None = None) -> dict:
    """Record one caller-verified run UUID with measured totals including retries. No text or estimates."""
    return outcomes.record(settings()[1], run_id, workload, check, adapter, model, effort,
                           passed, elapsed_ms, tokens, cost_usd)


@app.tool()
def routing_compare(workload: str, check: str) -> dict:
    """Compare caller-reported success, latency, tokens and cost per success for the same check."""
    return {'routes': outcomes.compare(settings()[1], workload, check)}


@app.tool()
def routing_history(limit: StrictInt = 10) -> dict:
    """Return recent sanitized router records, excluding prompts and provider output."""
    _, ledger = settings()
    if not 1 <= limit <= 50:
        raise ValueError('invalid_limit')
    events = ledger.snapshot() if ledger.settings.enabled else []
    return {'events': [e for e in events if e['source'] == 'router'][:limit]}


@app.tool()
def routing_benchmark(suite: dict, observations: dict | None = None) -> dict:
    """Plan an offline benchmark or compare supplied paired trials. Never runs inference."""
    return benchmark.plan(suite) if observations is None else benchmark.compare(suite, observations)


if __name__ == '__main__':
    app.run(transport='stdio')
