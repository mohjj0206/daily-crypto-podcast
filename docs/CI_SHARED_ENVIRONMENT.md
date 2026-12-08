# GitHub Actions shared production environment

The three production workflows (daily, Mini Story and special topic) run inside
one versioned-at-build GHCR container image:

- Image: `ghcr.io/mohjj0206/daily-crypto-podcast:production`
- Immutable build reference: `ghcr.io/mohjj0206/daily-crypto-podcast:sha-<commit>`
- Build definition: `Dockerfile`
- Image publisher: `.github/workflows/build-production-image.yml`

The validation workflow remains on GitHub-hosted Ubuntu and uses
`.github/actions/setup-production-env` with the `test` profile. It installs only
core dependencies; NotebookLM SDK and PDF conversion dependencies are reserved
for the production profile because unit tests do not call the external NotebookLM client.
This keeps ordinary syntax/unit validation independent of the large production
image.

## What's inside the production image

- Python 3.11 and core `requirements.txt`
- Optional NotebookLM Q&A / Studio dependencies from `requirements-notebooklm.txt`
- CPU-only PyTorch 2.5.1 / torchvision 0.20.1
- OpenCLIP 2.32.0 and faster-whisper 1.1.1
- Playwright Chromium and its Linux runtime libraries
- FFmpeg, Noto CJK fonts, git, GitHub CLI, OpenSSL, Node.js 22 and GitHub Copilot CLI

The production workflows keep checking out the repository at the requested
commit. The image contains runtime dependencies only: it does not contain
scripts, source data, credentials, YouTube tokens, DCA ledgers, learning
history, or media-library contents.

## Build and publish

The image workflow:
- builds (without publishing) on pull requests that change the Dockerfile,
  requirements or image workflow;
- publishes `:production` and an immutable `:sha-<commit>` tag on pushes to
  `main`;
- uses GitHub Actions BuildKit cache to avoid rebuilding unchanged layers;
- authenticates with the repository's `GITHUB_TOKEN` and
  `packages: write` permission.

The image includes the OCI source label linking it to this repository. The
production jobs authenticate to GHCR with their own `GITHUB_TOKEN` and
`packages: read` permission, so the package can remain private; public package
visibility is not required.

**First deployment:** after merging the image PR, wait for both
`Build Production Container Image` and `container-runtime-smoke` to finish
successfully before manually starting any production workflow. The next scheduled daily run will then use
the published `:production` image.

## What remains outside the image

GitHub-hosted runners are still provisioned for each job. The container image
removes repeated OS/Python/browser installation, but the runner still has to
pull the image. Runtime caches for CLIP/Hugging Face models, B-roll history,
production learning, encrypted media assets and generated video remain in
their existing GitHub cache/workspace/repository flows.

The image is rebuilt only when its Dockerfile, requirements or build workflow
changes (or when manually dispatched). The `:sha-<commit>` tag provides an
immutable rollback point; `:production` is the current deployment pointer.

## Safety and compatibility

The container runs as root because GitHub-hosted container jobs need to install
and execute existing tooling; no long-lived host is involved. Secrets are
injected by the workflows at runtime and are never copied into the image.
Existing `TEST_MODE`, YouTube upload controls, artifact paths, Release
publishing, Git commits, and production self-learning steps remain in the
workflows. No production render or YouTube upload is triggered by image builds.


## Optional Copilot Free fallback

The shared image includes Node.js 22 and GitHub Copilot CLI. The daily, Mini Story and special-topic workflows pass the optional repository secret COPILOT_GITHUB_TOKEN only to their Python production process. Create a user-owned fine-grained PAT with the Account permission Copilot Requests: Read, then save it under Settings > Secrets and variables > Actions as COPILOT_GITHUB_TOKEN. Do not paste the token into source code or chat. The workflow deliberately does not grant copilot-requests: write to GITHUB_TOKEN, because that path is billed to an organization/installation rather than the user's personal Copilot entitlement.

The provider order is Gemini > OpenRouter > Copilot CLI. Copilot is attempted only when the first two providers cannot return usable text, only when the secret exists, and at most once per Python process. TEST_MODE never invokes Copilot. The CLI is run in non-interactive silent mode with shell, file read/write, URL and memory tools denied; no repository-editing or shell permissions are granted. A timeout, invalid JSON, missing CLI, missing/expired token or exhausted Free entitlement is treated as a failed optional fallback and is never retried. Copilot Free usage is subject to GitHub's plan limits and may be shared with interactive Copilot use; the workflow cannot guarantee a fixed monthly request count.
