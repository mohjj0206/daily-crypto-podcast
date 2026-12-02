# GitHub Actions shared production environment

The daily, Mini Story, special-topic and validation workflows use
`.github/actions/setup-production-env` so that environment setup is maintained
in one place.

## Profiles

- `production`: Python 3.11, requirements.txt, CPU-only PyTorch/torchvision,
  OpenCLIP, faster-whisper, FFmpeg, Noto CJK fonts and Playwright Chromium.
- `test`: Python 3.11, requirements.txt and FFmpeg for the validation suite.

The action exposes the cached virtual environment on `PATH`, and exports
`TORCH_HOME`, `HF_HOME` and `PLAYWRIGHT_BROWSERS_PATH` consistently.

## What is reused

GitHub-hosted runners are fresh virtual machines for each job. A composite
action does not make the runner itself persistent. Reuse is provided by
GitHub Actions caches:

- `.venv`: installed Python environment, keyed by OS, Python, profile,
  requirements and the shared action definition.
- `~/.cache/pip`: pip download cache managed by setup-python.
- `.cache/ms-playwright`: Chromium browser binaries, shared by production
  workflows on the same repository/default-branch cache scope.
- Existing `.cache/torch` and `.cache/huggingface` remain dedicated to
  downloaded visual models.

When the dependency manifest or shared action changes, the environment cache
key changes and a clean environment is rebuilt. Cache misses are normal and
must never prevent a workflow from reinstalling its dependencies.

## What is still installed on each fresh runner

Operating-system packages and shared libraries still need to be provisioned
on every GitHub-hosted runner. The action consolidates their setup and avoids
duplicated workflow definitions, but it does not claim that apt packages are
persistently installed between jobs.

If measured startup time remains too high after cache warm-up, the next
evidence-based option is a versioned container image in GHCR containing the
OS packages, Python dependencies and browser runtime. That is a separate
change because it introduces image publishing, package permissions, image
versioning and maintenance. A self-hosted runner is not required for this
first stage.

## Safety

The action only prepares the runtime. It does not invoke production scripts,
publish releases, upload videos, or modify production data. TEST_MODE,
workflow-specific environment variables, output paths and publish gates
remain owned by their existing workflows.
