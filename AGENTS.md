# Repository Guidelines

## Current Goal (must read)

The active goal and open-issue ledger is
[`docs/design/social-authority-loop-goal.md`](docs/design/social-authority-loop-goal.md).
Read it before planning or changing code. Update the ledger after every verified
fix; never mark an issue fixed without a focused test or a recorded
remote-provider probe.

## Project Structure

- `src/sim2/` contains the Python package. Keep the independent model/ReAct runtime in `agents/` and the world clock, state changes, and authorized read views in `platform/`.
- Keep prompt assembly, tool-to-intent mapping, and model turn orchestration in `bridge/`. Use Platform's public operations and authorized views from Bridge. Platform owns world evidence, resident controllers, durable scheduling, model audit, and structural checkpoints. Keep repositories in `infra/storage/` and provider transport in `infra/models/`.
- Keep package loading and instance creation in `platform/instances/`. Keep reusable world definitions, behavior/action evaluation and evolution contracts in `world/`, expression parsing and evaluation in `dsl/`, and concrete characters, goals and effects in each world package.
- `worlds/starter_village/` is an importable configuration package, not hard-coded game logic. Add new worlds as sibling configuration packages.
- `tests/` contains vertical and integration coverage. `scripts/` contains benchmarks, model checks, and long-run verification. Design and world guides live under `docs/`.

## Development Commands

Install the editable package once:

```bash
python -m pip install -e .
```

Run the full checks before a release or pull request:

```bash
python scripts/test_parallel.py --workers 4
python -m compileall -q src scripts
python scripts/benchmark_platform.py --agents 1000 --runs 5
```

For iteration, do not launch the full sequential suite every time:

```bash
# 2-5 seconds for the tests affected by the current git diff
python scripts/test_parallel.py --changed

# Full suite split across isolated worker processes
python scripts/test_parallel.py --workers 4

# Profile the slowest tests
python -m pytest -q --durations=10
```

Use `python scripts/run_long_simulation.py --minutes 10080` for a deterministic one-week smoke run. Real-provider checks use `python scripts/verify_agent_models.py` or `sim2 simulate --provider remote`; both start the internal Platform runtime and require `~/.sim2/llm.json`, which stores provider metadata and environment-variable names only.

Run `remote` checks in an interactive Bash so its startup files load the provider's API-key environment variable. From a tool runner or script, invoke the command through `bash -ic`.

```bash
bash -ic 'exec python scripts/verify_agent_models.py --skip-local --provider remote'
bash -ic 'exec "$@"' sim2-remote sim2 simulate --db "$sim2_probe_db" --minutes 56 --provider remote
```

For the simulation example, set `sim2_probe_db` to the probe database path before running the command. If a non-interactive run reports a missing credential, retry in interactive Bash before treating it as a provider failure. Keep credential values out of command arguments, output, and the repository.

## Three Banners desktop tools

Use `scripts/three-banners` from the repository root for Godot, Blender, and the
RTS service. Run `doctor` to see which local binaries are selected. On this
workstation, Godot 4.7.2 and Blender 5.2.2 reside under `/ssd`. The launcher
supports `THREE_BANNERS_GODOT` and `THREE_BANNERS_BLENDER` on other machines.
Use `play` for the desktop game, `preview` for the authored asset previews,
`assets` to rebuild the GLB and WAV files, and `check` for headless validation.
Use `check` and `check-live` for automated Godot runs, and `play --headless`
when starting a game without a window. Run rendered captures under Xvfb on
an isolated display, including when the workstation already has an X session.
These commands call the local executables on demand. For live Agent runs,
`scripts/three-banners serve --db PATH --provider remote` loads credentials
through interactive Bash.

## Style and Design Rules

Use Python 3.10+, four-space indentation, type hints, and small focused modules. Keep names in `snake_case`, classes in `PascalCase`, and constants in `UPPER_SNAKE_CASE`. Prefer standard-library code and existing dependencies. Format prompts as compact, readable projections; keep tool schemas in JSON Schema. Do not add per-world `if/else` branches to Platform: actions, behavior trees, rules, and effects must remain configuration-driven. Agents submit intents; Platform alone mutates SQLite state.

Put architecture and shared design documents in `docs/design/` and feature specifications in `docs/specs/`. This repository uses its own documentation conventions. Do not use the `standardized-design-skill` or create a `gs-records/` directory for this project.

## Game Design Deliverables

When the user asks for a complete or detailed game design, deliver the full GDD in `docs/specs/` in that turn. Start with the player's goal and show a complete playable session from opening through resolution.

- Describe what the player sees and does, how orders or actions are executed, how opponents can respond, and how the player can recover from setbacks. Show how the systems create consequences for one another and what changes after the outcome.
- Specify the content, map and UI feedback, costs and timings, and the rules that resolve contention, cancellation, failure, and simultaneous events. Use diagrams or examples where they make play or settlement easier to follow.
- Include the first playable build's scope, an end-to-end acceptance scenario, and a plan to validate balance and player experience. Label proposed tuning, paper checks, simulated results, and human playtest findings with their actual evidence.

Before calling the GDD complete, trace a sample session as a player, then check that client, server, AI, and QA can each implement or verify their part from the document. For review requests, compare the existing work at the requested scope.

## Testing Guidelines

Add a focused regression test for each behavior change and keep tests deterministic with fixed configuration and provider responses. Cover transaction rollback, intent rejection, long-action progress, and Agent context boundaries when relevant. A green unit suite is not sufficient for Agent changes; inspect model outputs with the verification scripts without printing secrets or raw reasoning.

## Commits and Pull Requests

For commit requests in this repository, use Git directly. Skip the
`git-commit-tools` skill unless the user explicitly asks to use it.

Use short imperative commit subjects, matching the existing history (for example, `Add snapshot recovery`). Keep unrelated changes separate. Pull requests should explain behavior and affected modules, link an issue when available, list commands and results, and include a sample CLI/API interaction for user-facing changes. Update the relevant world or design documentation when schemas or configuration contracts change.

## Security and Licensing

Never commit API keys, `~/.sim2/llm.json`, SQLite runtime files, `artifacts/`, or generated caches. Reference secrets through environment variables. New source and documentation are released under [Apache License 2.0](LICENSE).
