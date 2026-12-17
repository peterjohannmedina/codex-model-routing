# Hybrid routing

Use Codex for ordinary engineering, native delegation and context management.
Use this plugin to compare routes, check budgets or run a bounded local worker.
The server runs on the host. It cannot intercept turns or change the active model.

## Local installation

From the Git checkout with Python 3.11+, uv and Codex CLI on PATH, run

```sh
python3.12 scripts/build_plugin.py --output dist/v0.1.0
codex plugin marketplace add "$PWD/dist/v0.1.0"
codex plugin add codex-model-routing@hybrid-local
codex mcp list
```

Use a fresh output directory for each build. Keep the marketplace directory in
place for reinstall. The adjacent ZIP contains only the portable plugin. uv
installs the locked Python MCP SDK on first use. Standalone CLI and skill users
can continue to use the standard library without uv. Choose one skill discovery
location to avoid duplicate prompts. Back up an older standalone skill outside
the skills directory before migrating. Preserve user-owned agent customizations.
Remove with `codex plugin remove codex-model-routing@hybrid-local` and
`codex plugin marketplace remove hybrid-local` if no longer needed.

## Example workflow

1. Call routing_status. Use refresh_catalog=true for a fresh Codex account read.
   Refresh never starts inference. Use fixed efforts supported by the host.
   Native switching is reported from the CLI feature stage and enabled flag.
   A missing, experimental or disabled flag confers no dispatch capability.
2. Start from [the packet](../assets/routing-packet.example.json). Replace the
   example model list with the current picker, supply a bounded summary and safe
   fallback, and remove any candidate you would not accept. The MCP path intersects
   a fresh host list with the packet and user allowlist. Without a fresh list,
   unmanaged installations use caller evidence. Saved allowlists fail closed.
3. Call routing_budget or routing_recommend with the packet. Each ceiling needs a
   corresponding upper bound on each candidate. Keep direct user overrides outside
   task evidence. Both tools may contact the configured local /models endpoint
   for eligible local candidates. Neither runs inference. routing_explain takes
   the returned run_id. routing_history shows recent metadata.
4. For authorized text work, configure CODEX_HOME/routing/config.json. A minimal
   example follows. Replace the model and endpoint with your service's actual ID
   and OpenAI-compatible base URL. LAN endpoints require explicit allow_remote.
   Configure api_key_env by name if needed. Never put keys in tool arguments.

```json
{"schema_version":1,"local":{"enabled":true,"base_url":"http://127.0.0.1:8000/v1","model":"example"}}
```

Set local_work_eligible to true and add this candidate to the packet.

```json
{"id":"worker","adapter":"local","action":"delegate","model":"example","effort":"default"}
```

Call routing_local_execute with authorized=true only after explicit task consent.
Only the summary and fixed text-generation settings reach /chat/completions.
Execution forces require_local. Truncated, tool-call and mismatched model replies
fail. The model probe establishes availability only. User-supplied token or
dollar ceilings that cannot be enforced block execution. The MCP server never
calls paid Decisions. The CLI retains its separate opt-in evaluator.

## Measure and compare

After checking the actual result, call routing_record_outcome with an execution
UUID, workload and check labels, actual adapter, model, effort, passed and
elapsed_ms. Include all retries and handoff time. Pass measured total tokens
and cost_usd only if known. A distinct execution needs a distinct UUID. Keep
labels generic, with no prompts or personal identifiers. Duplicate UUIDs are
rejected during retention. The local usage database stores these caller-reported
measurements separately from router events. Both follow observability settings
(default seven days and 500 rows per table) and dashboard history clearing.

routing_compare groups by workload, check, adapter, model and effort. Failed runs
contribute to cost and tokens per success. Incomplete measurements stay unknown.
For paired experiments use routing_benchmark with the repository's benchmark
suite and observations. Negative Decisions-minus-baseline deltas indicate lower
consumption. Unpaired observations never establish savings.

To try adaptive advice, pass adaptive=true, workload and check to routing_recommend.
The parent and alternative each need five observed runs in that group. An
alternative must reach at least 80% success, match or exceed baseline success,
and avoid regression or missing data on every known baseline metric. It also
needs higher success or at least a 20% reduction on one metric. Success then
median latency break ties. Direct overrides and configured local preference
take precedence. This heuristic can reflect selection bias. Use separate
workload labels when providers or acceptance checks change. No recommendation
executes a model or automatically updates future defaults.
