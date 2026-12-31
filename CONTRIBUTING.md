# Contributing

## Reporting issues

Use the [issue templates](https://github.com/Matzaptor/ha-memory-tree/issues/new/choose). Report
vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).
Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Development setup

Python 3.14 is needed.

```bash
git clone https://github.com/Matzaptor/ha-memory-tree.git
cd ha-memory-tree
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements_test.txt
# What the conversation and frontend integrations need, at the versions of Home Assistant
pip install $(grep -E '^(gazetteer-matcher|hassil|home-assistant-intents|mutagen|home-assistant-frontend)==' \
  .venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt)
```

## Checks

```bash
ruff check . && ruff format --check .
mypy custom_components/memory_tree tests
pytest --cov=custom_components.memory_tree
```

All of them must pass, and test coverage must stay at 100 %. No test needs a running Home
Assistant instance.

## End-to-end test

`evals/e2e.py` starts a throwaway Home Assistant container, creates a household, talks to a real
model as each member and checks what was stored. It needs Docker, `aiohttp` and an Anthropic API
key, which is billed (about one US cent per run).

```bash
ANTHROPIC_API_KEY=... python evals/e2e.py --version 2026.12.4
```

The panel is driven in a browser too if `--panel-python` names a Python with Playwright and its
Chromium; `--no-model` does only that, without a key. Run it before every release.

## Branches and commits

- `main` is the only long-lived branch. It is always releasable.
- Work on a short-lived branch named `<type>/<short-description>` and open a pull request.
- Types: `feat`, `fix`, `docs`, `refactor`, `perf`, `test`, `ci`, `chore`.
- Commits and pull request titles follow [Conventional Commits](https://www.conventionalcommits.org/).
- Pull requests are squash merged, so the title becomes the commit on `main`.

## Scope and design

Read [docs/design.md](docs/design.md) before changing who may do what: every change of access
needs a test of what each speaker can reach.

`hacs.json` holds the oldest supported Home Assistant version: raise it only when the code needs
a newer API. `requirements_test.txt` pins the version the tests run against; CI also runs them on
the version in `hacs.json`. The weekly **Beta** workflow runs them on the newest Home Assistant,
betas included.

## Releases (maintainers)

Versions follow [Semantic Versioning](https://semver.org/).

1. Set `version` in `manifest.json` and move the `[Unreleased]` entries of `CHANGELOG.md` under
   the new version.
2. Wait for the **Tests** and **Validate** workflows to pass on `main`.
3. Save a **draft** GitHub release tagged `v<version>` that lists what changes for users.
4. Run the **Release** workflow on `main` with that tag: it attaches `memory_tree.zip` and
   publishes the release.
