# Codex routing surfaces

Checked on 2026-12-14 with CLI 0.177.4. These profiles are starting points.
Confirm the active account's model and effort pairs before selecting one.
[Native model guidance](https://learn.chatgpt.com/docs/model-selection)

| Profile | Model | Starting effort |
| --- | --- | --- |
| luna-efficient | gpt-6-luna | high, max in conservation |
| sol-general, terra-general (alias) | gpt-6.2-sol | low |
| sol-expert | gpt-6.2-sol | high |
| astra-integrator | gpt-6.3-astra | medium |

Keep older IDs for explicit compatible routes. Persistent requires separate host
activation and is excluded from automatic recommendations. The Decisions evaluator
uses Luna independently of downstream model selection.

## Thread and model behavior

- The ChatGPT desktop app exposes model and reasoning controls beneath the composer.
- Interactive Codex CLI supports `/model` for changing the model or reasoning effort.
- Codex app-server accepts per-turn model and effort overrides; those values become defaults for later turns on the same thread.
- A generic model change therefore does not inherently require a new chat. Confirm the behavior of the active surface instead of assuming a session boundary.
- Continuing a coherent chat preserves its reasoning trail. A new chat has its own transcript; a fork copies stored history into a new thread.
- Subagents do their own model and tool work and therefore consume more tokens than a comparable inline run.

Even without a new thread, later turns process relevant retained context. Optimize the amount and relevance of context, not merely the number of thread IDs.

Do not claim a measured billing or cache penalty for changing models unless the active Codex surface exposes that evidence. The routing policy treats context transfer, coordination, and rework as real costs; exact cross-model cache behavior remains an evidence boundary. Reasoning-effort changes stay on the same model when the surface supports them. See [switching-economics.md](switching-economics.md) for the break-even analysis and planning checklist.

## Custom agents

Native custom-agent templates are in `assets/agents/` and are registered by the
installers. Existing named local profiles are preserved. Optional historical
profiles live in `assets/legacy-agents/` and are installed only with the explicit
legacy-profile option; their example localhost endpoint must be configured.
The generic local process adapter does not require a custom-agent profile or a
particular local model name. See [local-workers.md](local-workers.md).

Custom-agent provider execution requires a compatible Responses endpoint;
Chat Completions-only servers use the generic bounded process route. Selecting
a recommendation is separate from invoking a custom agent or changing the main
session's model. No launcher changes Codex permissions or executes native work.

## Package installation

Install the entire `codex-model-routing` directory, not only `SKILL.md`, because the workflow refers to this reference and ships custom-agent templates, a setup prompt, and an installer.

For a personal Codex installation, use Codex's own skill root:
`~/.codex/skills/`. The separate `~/.agents/skills/` root is shared by other
tools and is not an installation target for this package.

For a personal installation:

1. Copy the package to `~/.codex/skills/codex-model-routing/`.
2. Copy `assets/agents/*.toml` to `~/.codex/agents/`.
3. Merge `assets/AGENTS.md.snippet` into the user's Codex home `~/.codex/AGENTS.md` when routing should apply across projects. A user-root `~/AGENTS.md` is not the Codex global instruction file. Preserve unrelated instructions and keep local customizations outside the package's marked block.
4. Do not enable `assets/profiles/routing-bypass.config.toml` unless the user explicitly requests that permission profile.
5. Start a new chat or restart Codex if the updated skill or custom agents are not detected automatically.

On macOS and Linux, `scripts/install.sh` performs steps 1-3. On Windows,
`scripts/install.ps1` performs the same steps. Both leave the optional bypass
profile disabled.
The complete prompt in `assets/setup-prompt.md` can be pasted into another Codex Desktop chat to perform and verify the setup.

## Constraints

- Model names, supported effort levels, and UI controls can change. Re-check the current Codex manual or active model catalog before updating templates.
- Custom-agent selection depends on the active Codex client and tool surface.
- Do not use undocumented model aliases or copy pricing assumptions from another provider into Codex.
