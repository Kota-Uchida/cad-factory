# Security

CadFactory runs **code written by an AI model** (part scripts) on your machine and
serves a web UI that can start paid LLM calls. This page explains what protects you,
what does not, and how to report a problem.

## Trust model

| Thing | Trusted? | Why |
|---|---|---|
| You, at the browser on the same machine | yes | The API has no login. |
| Other machines on your network | **no**, by default | Refused unless `ALLOW_REMOTE=true`. |
| Part scripts in `workspace/parts/` | **no** | An LLM wrote them; a prompt, a spec file or an image could steer it. |
| `workspace/spec/*.md` and sketches | partly | They go into prompts, so they can influence what the model writes. |

## What protects you

**Local-only API.** The server answers only requests from `127.0.0.1` / `::1`.
Other clients get HTTP 403 or a WebSocket close (code 1008). `ALLOW_REMOTE=true`
turns this off. Do that only on a network you trust: anyone who can reach the port can
start LLM runs on your API key and make the backend run new part scripts.

**Part builds run in a separate, limited process** (`backend/app/cad/runner.py`,
`backend/app/cad/sandbox.py`):

- **No secrets.** The build process gets an allowlisted environment: `PATH`, `HOME`,
  locale and temp variables only. API keys and tokens never reach part scripts.
- **Resource limits.** Memory (`CADFACTORY_BUILD_MEMORY_MB`, default 4096), CPU time
  (timeout + 30 s), size of written files (`CADFACTORY_BUILD_FILE_MB`, default 512)
  and a wall-clock timeout. These use POSIX rlimits, so they are not enforced on Windows.
- **Audit hook.** Before the part script is imported, a Python audit hook refuses:
  - network connections;
  - starting other programs (`subprocess`, `os.system`, `exec`, `fork`, …);
  - loading native libraries with `ctypes`;
  - writing, deleting or renaming files anywhere except the build's output folder and a
    private temp folder.

  Reading files is allowed: part scripts read `spec/` and `lib/`.

## What does NOT protect you

**The audit hook is a guardrail, not a security boundary.** It stops a model that
wanders off, not a determined attacker. Python code in the same process can get around
it, for example through C extensions that call the OS directly or by tampering with
interpreter internals. Treat part scripts as you would any code downloaded from the
internet.

For real isolation, run CadFactory in a container or VM with no access to your home
directory, and give it only the API key it needs. A Docker setup is planned for v0.1.0.

Also keep in mind:

- **Part scripts can read files your user can read.** Do not run the backend as a user
  whose files you would not want an LLM-written script to see.
- **Your designs and prompts go to the LLM provider you configure** (OpenAI or
  Anthropic). Mock mode (`LLM_PROVIDER=mock`) makes no network calls.
- **Spend.** Runs call paid APIs. Set a spending limit in your provider's dashboard.

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's private vulnerability reporting:
*Security → Report a vulnerability* on the repository page. Include steps to reproduce,
and we will reply within a week. This is a research project maintained in spare time,
so there is no bug bounty.

Fixes go to the latest release only.
