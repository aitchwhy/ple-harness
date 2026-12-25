# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Pi coding agent harness (`@earendil-works/pi-coding-agent`).

Runs one headless Pi session per task. Pi runs in the serve container while the
task's files live in the task container. `task-tools.ts` replaces Pi's built-in
`read`, `write`, `edit`, and `bash` tools with versions that operate on the task
container through `taskbridge.Relay`, and the task's MCP servers are proxied
through the same relay. Pi's agent loop handles model calls, tool execution,
retries, and conversation compaction, returning its last response as the final
message.

The model is configured from the environment variables set by the evaluator in
`models.json` for each task. Claude and Gemini models use their native APIs
under Pi's built-in provider names (`anthropic` and `google`) so Pi's catalog
supplies their limits, thinking support, and image input capabilities. Any other
model uses the OpenAI-compatible `MODEL_BASE_URL` and `MODEL_API_KEY` under a
custom `model` provider with `UNKNOWN_MODEL` limits.
"""

from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import tempfile
import uuid
from typing import Any

import taskbridge

HERE = pathlib.Path(__file__).resolve().parent
# npm ci, from package-lock.json
PI = shutil.which("pi") or str(HERE / "node_modules" / ".bin" / "pi")
# Thinking level. Pi 1.1.0 can send Gemini 4 only a thinking budget, which
# Gemini 4 refuses with HTTP 400, so the model entry below leaves `reasoning`
# unset and Pi sends no level at all, whatever --thinking says. The gateway then
# applies the model's highest level (xhigh for Neon and Hydrogen, in Stage 2 and
# in the kit's model proxy since December 21, 2026).
THINKING = "max"
# stop pi this long before the deadline (less on short tasks) so its answer
# arrives
STOP_BEFORE_SEC = 90
CATALOG_TIMEOUT_SEC = 30
# Request features the Google Cloud route for Claude refuses. pi leaves them
# out, and the Anthropic API works without them too.
COMPAT = {
    "supportsStrictTools": False,
    "supportsMidConvoEffort": False,
    "supportsMidConvoSystemMessages": False,
    "supportsMidConvoToolChanges": False,
}
# A model pi's catalog does not know gets these limits; tune them for yours.
UNKNOWN_MODEL = {"input": ["text"], "contextWindow": 128000, "maxTokens": 16384}
# A0 model limits (aitchwhy-ple). Pi 1.1.0's catalog does not list the Gemini 4
# models, so the template ran them with UNKNOWN_MODEL: no image input (the
# model never saw a drawing or scan), a 128K window (compaction every few calls
# on long tasks) and 16K output tokens shared with thinking. We measured on
# Vertex AI (Dec 2, 2026) that Gemini 4 Hydrogen accepts PNG input and a
# 988K-token prompt. The working window stays below that to bound cost per call.
MODEL_LIMITS = os.environ.get("PLE_MODEL_LIMITS", "1") == "1"
GEMINI_4 = {
    "input": ["text", "image"],
    "contextWindow": int(os.environ.get("PLE_CONTEXT", "262144")),
    "maxTokens": 65536,
}
SEE = (
    " The read tool shows you an image file (PNG, JPG, GIF, WebP) as a"
    " picture: look at drawings and scans that way instead of decoding pixels"
    " in code. For a PDF drawing, render the page to PNG first (for example"
    " with pymupdf or pdftoppm, if the container has one) and read the PNG."
)
KNOWN_MODELS = {
    f"gemini-4-{m}": GEMINI_4 for m in ("hydrogen", "neon", "argon", "carbon")
}
NOTE = (
    "You are working on an engineering task. Your tools act on the task's Linux"
    " container, whose working directory is {workdir}; it has no internet"
    " access. Read the whole instruction and the files it points to, put every"
    " deliverable exactly where and in the format the instruction asks, and"
    " check what you wrote. When you are done, reply with a short summary of"
    " what you delivered and where."
)
# A1 deliverable gate (aitchwhy-ple). In our v0 dev run every failure did real
# work and then stopped (an empty model turn) before writing the file the
# grader reads. Before the harness may finish, it checks the paths the
# instruction names that did not exist when the task started, and sends any
# that are still missing or unreadable back to the model in the same session.
# It reads only the instruction and the task container, never grading files.
GATE = os.environ.get("PLE_GATE", "1") == "1"
# A2 plan-keeping compaction (plan-keeper.ts); off for the ablation baseline
PLAN_KEEPER = os.environ.get("PLE_PLAN_KEEPER", "1") == "1"
GATE_ROUNDS = 4
# seconds allowed for each try of the deliverable check
CHECK_TIMEOUTS = (60, 120)
# do not start another round with less time than this left
GATE_MIN_SEC = 240
# A3 self-check round (aitchwhy-ple). In run 2 the remaining zero scores were
# deliverables that existed but broke a hard constraint the instruction states
# (for example clashing routes). Once the deliverables exist, the model gets one
# more turn in the same session to check each stated requirement with code and
# fix what fails. It sees only the instruction and its own files.
REVIEW = os.environ.get("PLE_REVIEW", "1") == "1"
# skip the round with less time than this left
REVIEW_MIN_SEC = 900
REVIEW_PROMPT = (
    "Before you finish, check your work against the instruction once more."
    " List every requirement, constraint and acceptance criterion the"
    " instruction states (quantities, limits, clearances, code checks,"
    " formats, file names, units). Check each one against your deliverables"
    " with code where you can (recompute the numbers, parse the files you"
    " wrote, test geometry for overlaps and clearances), not from memory. Fix"
    " every failure you find and run the check again. Then reply with a short"
    " summary of what you delivered and where, and what the check found and"
    " fixed."
)
# names in backticks (an absolute path may hold spaces) and bare absolute paths
PATH_RE = re.compile(
    r"`([^`\s]{3,200}|/[^`\n]{3,200})`"
    r"|(?<![\w`*\"/.:<~-])(/[\w.\-]+(?:/[\w.\-]+)+)"
)
EXT_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,5}$")
GAP = (
    "You stopped, but the task is not finished. The instruction names these"
    " paths, and they are still missing or unreadable in the task container:\n"
    "{gaps}\n\nRe-read the instruction's deliverable section, finish the work"
    " and write every deliverable exactly where and in the format it asks"
    " (for a zip, build it and list its contents to check). If a path above"
    " is not a deliverable (an example, an input or a name the instruction"
    " rules out), say so in one line. Then reply with a short summary of what"
    " you delivered and where."
)
# Sent when the same files are still missing after GAP.
GAP_AGAIN = (
    "These files the instruction names still do not exist or cannot be read:\n"
    "{gaps}\n\nDo not check for them again and do not start new analysis. Your"
    " next command must write them: use the results you already have, make the"
    " simplest complete version of each file in the format the instruction asks,"
    " then list them with `ls -l` (for a zip, list its contents). Improve them"
    " only after they exist. If one of them is truly not a deliverable, reply"
    " with a line `NOT A DELIVERABLE: <path>` and the reason."
)
UNCHECKED = (
    "The harness could not check your deliverables. List each file the"
    " instruction asks for with `ls -l` (for a zip, list its contents), write"
    " any that is missing, then reply with a short summary of what you"
    " delivered and where."
)
WAIVED_RE = re.compile(r"NOT A DELIVERABLE:\s*(`[^`\n]+`|[^\s`]+)", re.I)
# Last resort for a zip the model never built: pack the files it wrote. Args:
# the zip, the task's start time, the workdir, then the member names the
# instruction gives. With no names, it packs what was written beside the zip.
# A name after "--also" (a relative path that may belong in the zip or beside
# it) is packed if it exists. A zip that opens is never replaced.
PACK = r"""
import os, sys, zipfile
z, start, root, names = sys.argv[1], float(sys.argv[2]), sys.argv[3], sys.argv[4:]
cut = names.index("--also")
names, also = names[:cut], names[cut + 1:]
try:
    with zipfile.ZipFile(z) as f:
        if f.namelist() and f.testzip() is None:
            print("NOPACK the zip is there and opens"); sys.exit()
except Exception:
    pass
skip = ("proc", "sys", "dev", "node_modules", ".git", "__pycache__")
def fresh(top):
    n = 0
    for d, subs, files in os.walk(top):
        subs[:] = [s for s in subs if s not in skip and not s.startswith(".")]
        for f in files:
            n += 1
            if n > 50000:
                return
            p = os.path.join(d, f)
            if p == z or f.startswith(".") or os.path.islink(p):
                continue
            st = os.stat(p)
            if st.st_mtime >= start and st.st_size > 0:
                yield st.st_mtime, st.st_size, p
here = os.path.dirname(z)
os.makedirs(here, exist_ok=True)
found = {}
if names:
    for top in dict.fromkeys((here, root)):
        for m, size, p in sorted(fresh(top)):
            for n in names + also:
                if p.endswith("/" + n):
                    found.setdefault(n, p)
    if any(n not in found for n in names):
        print("NOPACK missing", [n for n in names if n not in found]); sys.exit()
else:
    found = {os.path.relpath(p, here): p for m, size, p in fresh(here)}
if not found or sum(os.path.getsize(p) for p in found.values()) > 90 << 20:
    print("NOPACK nothing to pack or too large"); sys.exit()
tmp = z + ".part"
with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as f:
    for n, p in sorted(found.items()):
        f.write(p, n)
os.replace(tmp, z)
print("PACKED", sorted(found))
"""
# One container-side check per entry: an absolute path; FIND::ROOT::NAME for
# a relative name (any file under ROOT whose path ends with it); or
# ZIP::NAME for a bare file name while a zip is a deliverable.
CHECK = r"""
import json, os, sys, zipfile
def walk(root):
    n = 0
    for d, subs, files in os.walk(root):
        subs[:] = [s for s in subs if s not in ("proc", "sys", "node_modules", ".git")]
        for f in files:
            n += 1
            if n > 50000:
                return
            yield os.path.join(d, f)
def verdict(p):
    if not os.path.exists(p):
        return "MISSING"
    if os.path.isdir(p) or os.path.getsize(p) == 0:
        return "EMPTY"
    low = p.lower()
    if low.endswith(".zip"):
        with zipfile.ZipFile(p) as z:
            if not z.namelist() or z.testzip() is not None:
                return "BADZIP"
    elif low.endswith(".json"):
        json.load(open(p))
    return "OK"
for e in sys.argv[1:]:
    try:
        if e.startswith("FIND::"):
            _, root, name = e.split("::", 2)
            hits = [p for p in walk(root) if p.endswith("/" + name)]
            print(verdict(hits[0]) if hits else "MISSING", e)
        elif "::" in e:
            z, name = e.split("::", 1)
            if not os.path.exists(z):
                print("MISSING", e); continue
            with zipfile.ZipFile(z) as f:
                hit = [i for i in f.infolist()
                       if i.filename == name or i.filename.endswith("/" + name)]
            print("OK" if hit and hit[0].file_size > 0 else "MISSING", e)
        else:
            print(verdict(e), e)
    except Exception:
        print("BAD", e)
"""


def named(instruction: str) -> list[str]:
  """File names the instruction writes in backticks, as written."""
  names = []
  for groups in PATH_RE.findall(instruction):
    p = next(g for g in groups if g).strip().rstrip(".,;:").removeprefix("./")
    if any(c in p for c in "*?<>{}$|\\'\"") or p.startswith(
        ("http:", "https:", "//")
    ):
      continue
    if " /" in p or " -" in p:  # a command, not a path
      continue
    if re.fullmatch(r"\.\w+", p):  # a file type (`.pdf`), not a file
      continue
    if EXT_RE.search(p) and p not in names:
      names.append(p)
  return names[:40]


async def deliverables(session: taskbridge.Session) -> list[str]:
  """Check entries for files the instruction names that do not exist yet."""
  names = named(session.instruction)
  absolute = [n for n in names if n.startswith("/")]
  find = {
      n: f"FIND::{session.workdir}::{n}"
      for n in names
      if not n.startswith("/")
      and not any(a.endswith("/" + n) for a in absolute)
  }
  status = await check_paths(session, absolute + list(find.values()))
  if status is None:  # nothing is known yet: watch every name
    return absolute + list(find.values())
  # A name found at the start is an input, not a deliverable. One without a
  # verdict is watched: if it is an input, it will be there later too.
  out = [a for a in absolute if status.get(a) in ("MISSING", "UNKNOWN")]
  zips = [a for a in out if a.lower().endswith(".zip")]
  for n, e in find.items():
    if status.get(e) not in ("MISSING", "UNKNOWN"):
      continue
    out.append(f"{zips[0]}::{n}" if zips and "/" not in n else e)
  return out


def shown(entry: str) -> str:
  """An entry as the model should read it."""
  if entry.startswith("FIND::"):
    return entry.split("::", 2)[2]
  if "::" in entry:
    z, name = entry.split("::", 1)
    return f"{name} (inside {z})"
  return entry


async def check_paths(
    session: taskbridge.Session, paths: list[str]
) -> dict[str, str] | None:
  """Returns {entry: OK|MISSING|EMPTY|BAD|BADZIP} from the task container.

  An entry the container gave no verdict on is UNKNOWN, never OK. Returns None
  if the check could not run at all, after CHECK_TIMEOUTS tries.
  """
  if not paths:
    return {}
  args = " ".join(shlex.quote(p) for p in paths)
  cmd = (
      f"if command -v python3 >/dev/null; then python3 -c {shlex.quote(CHECK)}"
      f" {args}; else for p in {args}; do if [ -s \"$p\" ]; then echo OK"
      " \"$p\"; elif [ -e \"$p\" ]; then echo EMPTY \"$p\"; else echo MISSING"
      ' "$p"; fi; done; fi'
  )
  status: dict[str, str] = {}
  for timeout in CHECK_TIMEOUTS:
    left = session.time_left()
    if left is not None:
      timeout = min(timeout, int(left - 10))
    if timeout < 5:
      break
    try:
      result = await session.exec(cmd, timeout_sec=timeout)
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # pylint: disable=broad-except
      await session.log(f"gate: check failed: {type(exc).__name__}: {exc}"[:300])
      continue
    for line in (result.get("output") or "").splitlines():
      word, _, path = line.partition(" ")
      if path in paths:
        status[path] = word
    if len(status) == len(set(paths)):
      return status
    await session.log(f"gate: check answered {len(status)} of {len(paths)}")
  return {p: status.get(p, "UNKNOWN") for p in paths} if status else None


async def pack(
    session: taskbridge.Session,
    wanted: list[str],
    status: dict[str, str],
    start: str,
) -> None:
  """Builds each zip known to be missing or broken from files the model wrote."""
  bad = ("MISSING", "EMPTY", "BADZIP", "BAD")
  for z in [
      g
      for g, v in status.items()
      if v in bad and g.startswith("/") and g.lower().endswith(".zip")
  ]:
    names = [w.split("::", 1)[1] for w in wanted if w.startswith(z + "::")]
    names += ["--also"] + [
        shown(w) for w in wanted if w.startswith("FIND::") and "/" in shown(w)
    ]
    args = " ".join(shlex.quote(x) for x in [z, start, session.workdir, *names])
    try:
      out = await session.exec(
          f"python3 -c {shlex.quote(PACK)} {args}", timeout_sec=60
      )
      said = (out.get("output") or "").strip()
    except taskbridge.Cancelled:
      raise
    except Exception as exc:  # pylint: disable=broad-except
      said = f"{type(exc).__name__}: {exc}"
    await session.log(f"gate: pack {z}: {said}"[:500])


def provider() -> tuple[str, dict[str, Any]]:
  """Returns the Pi provider name and its `models.json` entry.

  Returns:
    A tuple of `(provider_name, provider_config)`.
  """
  if os.environ.get("ANTHROPIC_BASE_URL"):
    return "anthropic", {
        "baseUrl": os.environ["ANTHROPIC_BASE_URL"],
        "api": "anthropic-messages",
        "apiKey": "$ANTHROPIC_API_KEY",
        "compat": COMPAT,
    }
  if os.environ.get("GOOGLE_GEMINI_BASE_URL"):
    return "google", {
        "baseUrl": os.environ["GOOGLE_GEMINI_BASE_URL"] + "/v1beta",
        "api": "google-generative-ai",
        "apiKey": "$GEMINI_API_KEY",
    }
  return "model", {
      "baseUrl": os.environ["MODEL_BASE_URL"],
      "api": "openai-completions",
      "apiKey": "$MODEL_API_KEY",
  }


def in_catalog(name: str, model: str, env: dict[str, str]) -> bool:
  """Checks whether Pi's built-in model catalog recognizes `model`.

  If the probe hangs beyond `CATALOG_TIMEOUT_SEC` or fails, returns `False` so
  the model is configured explicitly with `UNKNOWN_MODEL` limits.

  Args:
    name: Provider name (`anthropic`, `google`, or `model`).
    model: Model identifier string.
    env: Subprocess environment variables for the Pi CLI probe.

  Returns:
    `True` if `(name, model)` appears in `pi --list-models`, else `False`.
  """
  try:
    out = subprocess.run(
        [PI, "--offline", "--list-models", model],
        env=env,
        capture_output=True,
        text=True,
        timeout=CATALOG_TIMEOUT_SEC,
        check=False,
    ).stdout
  except (subprocess.TimeoutExpired, OSError):
    return False
  return any(line.split()[:2] == [name, model] for line in out.splitlines())


def configure(
    agent_dir: pathlib.Path,
    relay: taskbridge.Relay,
    session: taskbridge.Session,
    env: dict[str, str],
) -> tuple[str, str]:
  """Writes Pi's model, settings, and MCP configuration files for a task.

  Args:
    agent_dir: Directory where Pi reads its configuration files.
    relay: Local HTTP relay for the task container and its MCP servers.
    session: Active task session.
    env: Environment dictionary passed to Pi subprocesses.

  Returns:
    A tuple of `(provider_name, model_name)`.
  """
  model = os.environ["MODEL_NAME"]
  name, config = provider()
  models = agent_dir / "models.json"
  # `pi --list-models` reads the provider here
  models.write_text(json.dumps({"providers": {name: config}}))
  if not in_catalog(name, model, env):
    limits = KNOWN_MODELS.get(model, UNKNOWN_MODEL) if MODEL_LIMITS else UNKNOWN_MODEL
    config["models"] = [{"id": model, "name": model, **limits}]
    models.write_text(json.dumps({"providers": {name: config}}))
  settings = {
      "defaultProjectTrust": "never",
      "quietStartup": True,
      "cacheWarming": "off",
      # about 25 minutes of retries: a busy model service must not end a task
      "retry": {"maxRetries": 30, "baseDelayMs": 2000, "maxAgentDelayMs": 60000},
      # Pi drops a stream that is silent for 5 minutes; xhigh thinking can be
      "httpIdleTimeoutMs": 3_600_000,
  }
  (agent_dir / "settings.json").write_text(json.dumps(settings))
  servers = {
      s["name"]: {"url": relay.mcp_url(s["name"]), "timeout": 300}
      for s in session.mcp_servers
  }
  (agent_dir / "mcp.json").write_text(json.dumps({"mcpServers": servers}))
  return name, model


class Run:
  """Tracks JSON stream events from a single Pi subprocess run."""

  def __init__(self, session: taskbridge.Session, model: str):
    self.session, self.model, self.replies = session, model, 0

  async def on_event(self, event: dict[str, Any]) -> None:
    """Processes a parsed JSON event from Pi, updating final message and usage.

    Args:
      event: Decoded JSON event dictionary from Pi's stdout stream.
    """
    kind, message = event.get("type"), event.get("message") or {}
    if kind == "message_end" and message.get("role") == "assistant":
      self.replies += 1
      text = "\n".join(
          b.get("text", "")
          for b in message.get("content") or []
          if b.get("type") == "text"
      )
      if text.strip():
        self.session.final_message = text.strip()
      if message.get("stopReason") == "error":
        await self.session.log(
            f"pi: model error: {message.get('errorMessage')}"
        )
      # input_tokens counts cached prompt tokens too
      u = message.get("usage") or {}
      await self.session.usage(
          self.model,
          input_tokens=u.get("input", 0)
          + u.get("cacheRead", 0)
          + u.get("cacheWrite", 0),
          output_tokens=u.get("output", 0),
          cache_read_tokens=u.get("cacheRead", 0),
      )
    elif kind == "tool_execution_start":
      await self.session.log(
          f"pi: {event.get('toolName')} {json.dumps(event.get('args'))[:300]}"
      )
    elif kind in ("auto_retry_start", "compaction_start"):
      await self.session.log(f"pi: {kind} {json.dumps(event)[:300]}")

  async def on_line(self, line: bytes) -> None:
    """Parses a raw stdout line from Pi as JSON and forwards it to `on_event`.

    Args:
      line: Raw line bytes emitted by Pi.
    """
    try:
      event = json.loads(line)
    except ValueError:
      return
    if isinstance(event, dict):
      await self.on_event(event)



async def rounds(
    session: taskbridge.Session,
    pi_once: Any,
    replies: Any,
    wanted: list[str],
    start: str = "0",
) -> Any:
  """Runs Pi on the instruction, then the A1 gate and A3 self-check rounds.

  Args:
    session: Active task session.
    pi_once: Coroutine function running Pi once on a prompt (same session id).
    replies: Callable returning how many model replies Pi has produced.
    wanted: Deliverable entries the gate checks.
    start: Container clock (epoch seconds) when the task started.

  Returns:
    `(last run_process result, entries still missing)`. The second item is what
    the caller must report: a task never ends as if it were complete while a
    file the instruction names is missing.
  """
  prompt, last_gaps, waived = session.instruction, None, set()
  asked: set[str] = set()  # entries the model was told are missing
  fine: set[str] = set()  # entries that were OK at the last look
  gate_rounds, reviewed = 0, not REVIEW

  async def gaps_now() -> tuple[list[str], dict[str, str] | None]:
    watch = [w for w in wanted if w not in waived]
    status = await check_paths(session, watch)
    if status is None:
      return watch, None
    fine.difference_update(status)
    fine.update(w for w, v in status.items() if v == "OK")
    return [w for w in watch if status[w] != "OK"], status

  async def _rounds() -> Any:
    nonlocal prompt, last_gaps, waived, asked, gate_rounds, reviewed
    while True:
      done = await pi_once(prompt)
      if not replies():
        return done, []
      for path in WAIVED_RE.findall(session.final_message or ""):
        path = path.strip("`").rstrip(".,;:")
        hit = {w for w in wanted if path in (shown(w), w.split("::")[-1])}
        hit &= asked - waived  # only after the model was asked about it
        if hit:
          waived |= hit
          await session.log(f"gate: model says not a deliverable: {sorted(hit)}")
      left = session.time_left()
      if done.stopped or (
          left is not None and left < GATE_MIN_SEC + STOP_BEFORE_SEC
      ):
        break
      if GATE and wanted and gate_rounds < GATE_ROUNDS:
        gaps, status = await gaps_now()
        if gaps:
          gate_rounds += 1
          await session.log(f"gate: round {gate_rounds}, gaps {gaps}")
          listed = "\n".join(
              f"- {shown(p)} ({status[p] if status else 'not checked'})"
              for p in gaps
          )
          if status is None:
            prompt = UNCHECKED
          else:
            prompt = (GAP_AGAIN if gaps == last_gaps else GAP).format(gaps=listed)
            last_gaps = gaps
            asked |= set(gaps)
          continue
      if not reviewed and (left is None or left >= REVIEW_MIN_SEC):
        reviewed = True
        # the self-check edits files, so the gate gets rounds to look again
        gate_rounds = min(gate_rounds, GATE_ROUNDS - 2)
        await session.log("review: self-check round")
        prompt = REVIEW_PROMPT
        continue
      break
    if not (GATE and wanted):
      return done, []
    gaps, status = await gaps_now()
    if gaps and status:
      await pack(session, wanted, status, start)
      gaps, status = await gaps_now()
    if gaps:
      await session.log(f"gate: ended with gaps {gaps}")
    return done, gaps

  try:
    return await _rounds()
  except (taskbridge.Cancelled, asyncio.CancelledError):
    # cut off: the evaluator gets session.final_message, which must not claim
    # files nobody has seen
    if GATE:
      session.final_message = closing(
          session.final_message or "(stopped: time is up)",
          [w for w in wanted if w not in waived and w not in fine],
      )
    raise


def closing(message: str, gaps: list[str]) -> str:
  """The final message, opened with what is missing if anything is."""
  if not gaps:
    return message
  names = ", ".join(shown(g) for g in gaps)
  return (
      "INCOMPLETE: these files named in the instruction are missing, unreadable"
      f" or could not be checked: {names}\n\n{message}"
  )


async def solve(session: taskbridge.Session) -> str:
  """Runs Pi on a single task and returns the final response.

  Creates an isolated temporary agent home, configures tools and MCP servers to
  communicate through `taskbridge.Relay`, and feeds the task instruction on
  standard input.

  Args:
    session: Active task session.

  Returns:
    The final message produced by Pi.

  Raises:
    RuntimeError: If Pi exits before the model produces any assistant reply.
  """
  with tempfile.TemporaryDirectory(
      prefix="pi-",
      dir=os.environ.get("HOME") or None,
      ignore_cleanup_errors=True,
  ) as scratch:
    agent_dir, work = (
        pathlib.Path(scratch) / "agent",
        pathlib.Path(scratch) / "work",
    )
    agent_dir.mkdir()
    work.mkdir()
    async with taskbridge.Relay(session) as relay:
      env = relay.env()
      env.update(
          PI_CODING_AGENT_DIR=str(agent_dir),
          PI_OFFLINE="1",
          PI_SKIP_VERSION_CHECK="1",
          PI_TELEMETRY="0",
          NODE_NO_WARNINGS="1",
          TASK_WORKDIR=session.workdir,
      )
      name, model = await asyncio.to_thread(
          configure, agent_dir, relay, session, env
      )
      # A1: paths the instruction names that do not exist yet are the
      # candidate deliverables (inputs already exist).
      try:
        clock = await session.exec("date +%s", timeout_sec=30)
        start = str(int((clock.get("output") or "").strip()))
      except taskbridge.Cancelled:
        raise
      except Exception:  # pylint: disable=broad-except
        start = "0"
      wanted = await deliverables(session)
      await session.log(f"gate: watching {wanted}")
      brief = pathlib.Path(scratch) / "brief.md"
      files = "\n".join(f"- {shown(p)}" for p in wanted)
      brief.write_text(
          session.instruction
          + (f"\n\nFiles to deliver (named above):\n{files}\n" if files else "")
      )
      env["TASK_BRIEF_FILE"] = str(brief)
      extensions = ["-e", str(HERE / "task-tools.ts")]
      if PLAN_KEEPER:
        extensions += ["-e", str(HERE / "plan-keeper.ts")]
      sessions = pathlib.Path(scratch) / "sessions"
      argv = [
          PI,
          "--print",
          "--mode",
          "json",
          "--session-dir",
          str(sessions),
          "--session-id",
          str(uuid.uuid4()),
          "-nc",
          "-ns",
          "-np",
          "-na",
          *extensions,
          "--provider",
          name,
          "--model",
          model,
          "--thinking",
          THINKING,
          "--append-system-prompt",
          NOTE.format(workdir=session.workdir)
          + (SEE if MODEL_LIMITS and model in KNOWN_MODELS else ""),
      ]
      run = Run(session, model)

      async def pi_once(prompt: str) -> Any:
        return await taskbridge.run_process(
            argv,
            session,
            env=env,
            cwd=str(work),
            on_line=run.on_line,
            stdin=prompt.encode(),
            stop_before_sec=STOP_BEFORE_SEC,
            log_prefix="pi: ",
        )

      done, gaps = await rounds(
          session, pi_once, lambda: run.replies, wanted, start
      )
  if not run.replies:
    raise RuntimeError(
        f"pi exited with {done.code} before the model answered:"
        f" {done.stderr[-2000:]}"
    )
  return closing(
      session.final_message or "(pi stopped without a final message)", gaps
  )
