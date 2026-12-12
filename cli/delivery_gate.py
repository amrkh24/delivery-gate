#!/usr/bin/env python3
"""delivery-gate: a local delivery gate that runs without an agent.

Standard library only. No network, no install, no dependencies.

    python3 cli/delivery_gate.py scan <path>
    python3 cli/delivery_gate.py scan . --diff main --out reports --fail-under 80
"""

import argparse
import ast
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time

VERSION = "1.0.0"

SOURCE_EXT = {".py", ".cs", ".js", ".ts", ".tsx", ".jsx", ".go", ".java", ".php", ".rb"}
UI_EXT = {".xaml", ".razor", ".cshtml", ".html", ".htm", ".tsx", ".jsx", ".vue", ".svelte", ".xib", ".storyboard"}
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "bin", "obj", "dist", "build", "out",
             "venv", ".venv", "env", "__pycache__", ".idea", ".vs", ".vscode", "target",
             "coverage", ".pytest_cache", ".mypy_cache", "packages", "wwwroot/lib"}
BINARY_EXT = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".tar", ".7z",
              ".dll", ".exe", ".so", ".dylib", ".woff", ".woff2", ".ttf", ".eot", ".mp4",
              ".mp3", ".wav", ".sqlite", ".db", ".bin", ".class", ".jar", ".pyc", ".snap"}
MAX_FILE_BYTES = 2 * 1024 * 1024

TIER_WEIGHT = {1: 3, 2: 2, 3: 1}

ITEMS = [
    (1, "Requirement coverage", 1, "human", "Needs a human: does the change cover every requirement in the request?"),
    (2, "Diff-scoped review", 1, "diff", "Run with --diff <ref> to scope the review to the changed lines."),
    (3, "Agent-generated code failure modes", 1, "human", "Needs a human: invented API, stub on the delivered path, plausible but wrong logic."),
    (4, "Logic and edge cases", 1, "human", "Needs a human: null, empty, boundary and ordering cases."),
    (5, "Input validation", 1, "human", "Needs a human: server-side validation and field constraints."),
    (6, "Authentication and authorization", 1, "human", "Needs a human: who may call this, checked on the server."),
    (7, "Data and input protection", 1, "scan", ""),
    (8, "Secrets and sensitive data", 1, "scan", ""),
    (9, "Secrets in git history", 1, "git", "Not a git repository, so the history could not be scanned."),
    (10, "Exceptions and user messages", 1, "scan", ""),
    (11, "Type and interface correctness", 1, "build", "No build command was run; compile errors are not detected by this scan."),
    (12, "async/await and cancellation", 1, "scan", ""),
    (13, "DI service lifetimes", 1, "human", "Needs a human: service lifetimes and captured dependencies."),
    (14, "Dependencies", 1, "human", "Needs a human: whether a new package was approved and fits."),
    (15, "Database and migrations", 1, "human", "Needs a human: migration applied to existing data, rollback executed."),
    (16, "Transaction and concurrency integrity", 1, "human", "Needs a human: transaction boundaries and concurrent callers."),
    (17, "Compatibility with consumers and existing data", 1, "human", "Needs a human: contract and data compatibility."),
    (18, "Integrations and network", 1, "human", "Needs a human: timeouts, retries and failure handling."),
    (19, "Tests", 1, "tests", "No test command was run, so test coverage is unknown."),
    (20, "Build verification", 1, "build", "No build command was run."),
    (21, "Logging and monitoring", 1, "human", "Needs a human: enough context, no secrets in logs."),
    (22, "Environment settings and deployment", 1, "human", "Needs a human: environment differences and deployment steps."),
    (23, "Near-duplicate code", 1, "scan", ""),
    (24, "Automated quality scan", 1, "scan", ""),
    (25, "UI and Arabic text", 2, "cond_ui", "No UI files found, so this does not apply."),
    (26, "Accessibility, RTL and i18n", 2, "cond_ui", "No UI files found, so this does not apply."),
    (27, "Arabic text processing", 2, "cond_arabic", "No Arabic text found, so this does not apply."),
    (28, "Financial numbers", 2, "cond_money", "No money handling found, so this does not apply."),
    (29, "Notifications, cards and states", 2, "cond_notify", "No notification code found, so this does not apply."),
    (30, "Change boundaries", 3, "human", "Needs a human: whether the edit stayed in scope."),
    (31, "Consistency with the project architecture", 3, "fail_only", "No import cycle found, but consistency with the architecture still needs a human."),
    (32, "No duplicated implementation", 3, "human", "Needs a human: was existing code reused."),
    (33, "Resource disposal", 3, "human", "Needs a human: disposal of owned resources."),
    (34, "Constants and configuration", 3, "human", "Needs a human: values that should move to configuration."),
    (35, "LINQ and collection quality", 3, "human", "Needs a human: enumeration and operator choice."),
    (36, ".NET best practices", 3, "human", "Needs a human: analyzer output and project rules."),
    (37, "Comments and documentation", 3, "human", "Needs a human: comments explain the reason, not the code."),
    (38, "Database performance", 3, "human", "Needs a human: query shape and N+1."),
    (39, "Performance and resources", 3, "human", "Needs a human: measured cost against expected usage."),
    (40, "Clean delivery", 3, "scan", ""),
]

SECRET_PATTERNS = [
    ("password", re.compile(r"""(?i)[a-z_]*password[a-z_]*\s*[=:]\s*['"][^'"\s]{4,}['"]""")),
    ("api key", re.compile(r"""(?i)[a-z_]*api[_-]?key[a-z_]*\s*[=:]\s*['"][^'"\s]{8,}['"]""")),
    ("secret", re.compile(r"""(?i)[a-z_]*secret[a-z_]*\s*[=:]\s*['"][^'"\s]{8,}['"]""")),
    ("token", re.compile(r"""(?i)[a-z_]*token[a-z_]*\s*[=:]\s*['"][^'"\s]{12,}['"]""")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("azure key", re.compile(r"(?i)(AccountKey|SharedAccessKey)=[A-Za-z0-9+/=]{20,}")),
    ("connection string", re.compile(r"(?i)(Server|Data Source)=[^;'\"\n]+;[^'\"\n]*(Password|Pwd)=[^;'\"\n]+")),
    ("mongo uri", re.compile(r"mongodb(\+srv)?://[^\s:'\"]+:[^\s@'\"]+@")),
]
PLACEHOLDER = re.compile(r"(?i)(example|sample|dummy|placeholder|changeme|your[_-]|xxx+|<[A-Z_]+>|\$\{)")
# Every SECRET_PATTERN needs one of these words on the line, so this cheap test
# keeps the patterns off the lines that cannot match. It has to stay a superset:
# a word missing here would hide a finding.
SECRET_WORDS = ("password", "key", "secret", "token", "private", "akia",
                "server=", "data source=", "mongodb")
SECRET_WORDS_BYTES = re.compile(rb"(?i)password|key|secret|token|private|akia|server=|data source=|mongodb")
# A line with no quoted value and none of the unquoted secret shapes cannot match.
SECRET_LINE_SHAPE = re.compile(r"""['"]|AKIA|AccountKey|SharedAccessKey|Server=|Data Source=|mongodb|BEGIN [A-Z ]*PRIVATE KEY""")


def could_hold_secret(text):
    low = text.lower()
    for word in SECRET_WORDS:
        if word in low:
            return True
    return False

SQL_CONCAT = [
    re.compile(r"""(?i)["'](SELECT|INSERT|UPDATE|DELETE|MERGE)\b[^"']*["']\s*\+"""),
    re.compile(r"""(?i)FromSqlRaw\(\s*\$"""),
    re.compile(r"""(?i)ExecuteSqlRaw\(\s*\$"""),
    re.compile(r"""(?i)string\.Format\(\s*["'][^"']*(SELECT|INSERT|UPDATE|DELETE)"""),
    re.compile(r"""(?i)CommandText\s*=\s*[^;]*\+"""),
    re.compile(r"""(?i)execute\(\s*["'][^"']*(SELECT|INSERT|UPDATE|DELETE)[^"']*["']\s*%"""),
    re.compile(r"""(?i)cursor\.execute\(\s*f["']"""),
]
EMPTY_CATCH = [
    re.compile(r"catch\s*(\([^)]*\))?\s*\{\s*\}"),
    re.compile(r"except[^\n:]*:\s*\n\s*pass\b"),
]
ASYNC_BLOCK = [
    re.compile(r"\.Result\b"), re.compile(r"\.Wait\(\)"), re.compile(r"GetAwaiter\(\)\.GetResult\(\)"),
]


def rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


# Where each phase sits on the progress line, in percent of the whole scan.
PHASE_WALK = (0.0, 5.0)
PHASE_SOURCE = (5.0, 15.0)
PHASE_CHECKS = (15.0, 88.0)
PHASE_NOTES = (88.0, 91.0)
PHASE_DIFF = (91.0, 92.0)
PHASE_BUILD = (92.0, 93.0)
PHASE_TESTS = (93.0, 95.0)
PHASE_HISTORY = (95.0, 99.0)
PHASE_REPORTS = (99.0, 100.0)


class Progress:
    """One status line on stderr: overall percent, files done, current phase.

    In a console the line updates in place. When stderr is redirected (a log file
    or a pipe) it prints a new line every 5% instead, so a log still shows
    movement without thousands of carriage returns. stdout is never touched, so
    the summary and the report paths stay exactly as they were. Plain ASCII, no
    colour, standard library only.
    """

    def __init__(self, stream=None):
        self.stream = stream if stream is not None else sys.stderr
        self.enabled = False
        self.live = False
        self.started = 0.0
        self._from = 0.0
        self._to = 0.0
        self._pct = 0.0
        self._label = "starting"
        self._files = "counting files"
        self._shown = ""
        self._shown_pct = -1
        self._width = 0
        self._last = 0.0
        self._open = False

    def begin(self):
        self.enabled = True
        try:
            self.live = bool(self.stream.isatty())
        except (AttributeError, OSError, ValueError):
            self.live = False
        self.started = self._last = time.monotonic()
        self._from, self._to = PHASE_WALK
        self._pct = self._from
        self._label = "walking files"
        self._files = "counting files"
        self._render(True)

    def phase(self, label, start, end, files=""):
        self._from, self._to = float(start), float(end)
        self._pct = self._from
        self._label = label
        self._files = files
        self._render(True)

    def slice(self, label, start, end):
        """A part of the current phase, such as one check of the checks phase.

        The count appears on the first step of the part, once its size is known.
        """
        self._from, self._to = float(start), float(end)
        self._pct = self._from
        self._label = label
        self._files = ""
        self._render(True)

    def step(self, done, total, unit="files"):
        if not self.enabled:
            return
        if total:
            self._pct = self._from + (self._to - self._from) * (float(done) / total)
            self._files = "%s/%s %s" % (format(done, ","), format(total, ","), unit)
            # A console gets at least ten frames per pass, so the count visibly moves
            # even when the pass is quick. A log keeps to the 5% rule.
            stride = max(1, total // 10)
            self._render((self.live or self._to == self._from) and done % stride == 0)
        else:
            # No total yet (the tree walk), so only a console gets the running count.
            self._files = "%s %s" % (format(done, ","), unit)
            if self.live:
                self._render(False)

    def done(self):
        if not self.enabled:
            return
        self._pct = 100.0
        self._label = "done"
        self._render(True)
        self.close()

    def close(self):
        """End the in-place line, so the summary does not land on top of it."""
        if self._open:
            self._write("\n")
            self._open = False

    def elapsed(self):
        return time.monotonic() - self.started

    def _text(self):
        pct = int(max(0.0, min(100.0, self._pct)))
        if not self._files:
            return "scanning... %3d%%  %s" % (pct, self._label)
        return "scanning... %3d%%  (%s)  %s" % (pct, self._files, self._label)

    def _render(self, force):
        if not self.enabled:
            return
        text = self._text()
        if text == self._shown:
            return
        now = time.monotonic()
        if self.live:
            if not force and now - self._last < 0.1:
                return
            self._last = now
            self._shown = text
            self._write("\r" + text + " " * max(0, self._width - len(text)))
            self._width = len(text)
            self._open = True
            return
        pct = int(max(0.0, min(100.0, self._pct)))
        if not force and pct // 5 == self._shown_pct // 5:
            return
        self._last = now
        self._shown_pct = pct
        self._shown = text
        self._write(text + "\n")

    def _write(self, text):
        if not self.enabled:
            return
        try:
            self.stream.write(text)
            self.stream.flush()
        except (OSError, ValueError):
            # A closed or broken console must never take the scan down.
            self.enabled = False


PROGRESS = Progress()


def counting(files, unit="files"):
    """Iterate a file list, ticking the progress line once per file."""
    total = len(files)
    for index, path in enumerate(files, 1):
        PROGRESS.step(index, total, unit)
        yield path


def walk(root):
    found = 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for name in files:
            path = os.path.join(base, name)
            ext = os.path.splitext(name)[1].lower()
            if ext in BINARY_EXT:
                continue
            try:
                if os.path.getsize(path) > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            found += 1
            if found % 100 == 0:
                PROGRESS.step(found, 0, "files found")
            yield path


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read()
    except OSError:
        return ""


def detect_project(root):
    names = set()
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for name in files:
            names.add(name)
        if base.count(os.sep) - root.count(os.sep) > 3:
            dirs[:] = []
    evidence = []
    kind = "generic"
    if any(n.endswith(".sln") for n in names) or any(n.endswith(".csproj") for n in names):
        kind = "dotnet"
        evidence = [n for n in sorted(names) if n.endswith(".sln") or n.endswith(".csproj")][:3]
    elif "package.json" in names:
        kind = "node"
        evidence = ["package.json"]
    elif "pyproject.toml" in names or "requirements.txt" in names or "setup.py" in names:
        kind = "python"
        evidence = [n for n in ("pyproject.toml", "requirements.txt", "setup.py") if n in names]
    elif "go.mod" in names:
        kind = "go"
        evidence = ["go.mod"]
    elif "Gemfile" in names or any(n.endswith(".gemspec") for n in names):
        kind = "ruby"
        evidence = ["Gemfile" if "Gemfile" in names else "*.gemspec"]
    elif "Cargo.toml" in names:
        kind = "rust"
        evidence = ["Cargo.toml"]
    elif "pom.xml" in names or "build.gradle" in names or "build.gradle.kts" in names:
        kind = "java"
        evidence = [n for n in ("pom.xml", "build.gradle", "build.gradle.kts") if n in names]
    elif "composer.json" in names:
        kind = "php"
        evidence = ["composer.json"]
    elif any(n.endswith(".py") for n in names):
        kind = "python"
        evidence = ["python sources, no project file"]
    return kind, evidence


def source_files(root):
    return [p for p in walk(root) if os.path.splitext(p)[1].lower() in SOURCE_EXT]


def is_ui_file(path):
    return os.path.splitext(path)[1].lower() in UI_EXT


def strip_strings(text):
    text = re.sub(r'"(?:[^"\\]|\\.)*"', ' "S" ', text)
    text = re.sub(r"'(?:[^'\\]|\\.)*'", " 'S' ", text)
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"#[^\n]*", "", text)
    return text


SAMELINE_FUNC = re.compile(
    r"^(?:(?:public|private|protected|internal|static|final|async|export)\s+)*"
    r"(?:func|function|def|fun|sub|task)\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)[^{;]*\{\s*$")


def find_functions(path, text):
    """Return [{name, line, end, body}] for the functions in a source file."""
    ext = os.path.splitext(path)[1].lower()
    out = []
    if ext == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return out
        lines = text.splitlines()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = getattr(node, "lineno", 1)
                end = getattr(node, "end_lineno", start)
                out.append({"name": node.name, "line": start, "end": end,
                            "body": "\n".join(lines[start - 1:end])})
        return out
    lines = text.splitlines()
    prev = ""
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if SAMELINE_FUNC.match(s) and s.endswith("{"):
            depth, j, start = 1, i + 1, i
            while j < len(lines) and depth > 0:
                depth += lines[j].count("{") - lines[j].count("}")
                j += 1
            name = SAMELINE_FUNC.match(s)
            out.append({"name": name.group(1) if name else "?",
                        "line": start + 1, "end": j, "body": "\n".join(lines[start:j])})
            i = j
            prev = ""
            continue
        if s == "{" and "(" in prev and not prev.strip().startswith(
                ("if", "for", "foreach", "while", "switch", "catch", "using", "lock", "try", "else")):
            depth, j, start = 1, i + 1, i
            while j < len(lines) and depth > 0:
                depth += lines[j].count("{") - lines[j].count("}")
                j += 1
            name = re.search(r"([A-Za-z_$][\w$]*)\s*\(", prev)
            out.append({"name": name.group(1) if name else "?",
                        "line": start + 1, "end": j, "body": "\n".join(lines[start:j])})
            i = j
            prev = ""
            continue
        if s:
            prev = lines[i]
        i += 1
    return out


def tokens(text):
    text = strip_strings(text)
    text = re.sub(r"\b\d+(\.\d+)?\b", " N ", text)
    text = re.sub(r"\b[A-Za-z_$][\w$]*\b", " I ", text)
    return text.split()


def shingles(text, k=5):
    words = tokens(text)
    if len(words) < k:
        return set()
    return {tuple(words[i:i + k]) for i in range(len(words) - k + 1)}


def finding(check, item, severity, title, path, line, detail, fix):
    return {"check": check, "item": item, "severity": severity, "title": title,
            "file": path, "line": line, "detail": detail, "fix": fix}


class CheckResult(list):
    """Findings from a check, plus an optional note for the report.

    A note means the check could not finish its work (for example the git history
    scan hit its time limit), so the report can say so instead of passing it.
    """

    note = None
    summary = None


def check_secrets_files(root, files):
    out = []
    for path in counting(files):
        if os.path.splitext(path)[1].lower() in BINARY_EXT:
            continue
        text = read_text(path)
        if not text:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if PLACEHOLDER.search(line) or not could_hold_secret(line):
                continue
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    out.append(finding("secrets", 8, "critical", "Hardcoded " + label + " in a file",
                                       rel(root, path), lineno,
                                       "A literal credential is in the working tree.",
                                       "Move it to configuration or a secret store, and rotate it."))
                    break
    return out


def git_root(path):
    try:
        proc = subprocess.run(["git", "-C", path, "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, errors="ignore", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


HISTORY_SECONDS = 120
HISTORY_MAX_BLOB = 1024 * 1024
HISTORY_MAX_FINDINGS = 20


def history_objects(repo, deadline):
    """Every object reachable from every ref, as (sha, path)."""
    proc = subprocess.run(["git", "-C", repo, "rev-list", "--objects", "--all"],
                          capture_output=True, text=True, errors="ignore",
                          timeout=max(1.0, deadline - time.monotonic()))
    if proc.returncode != 0:
        return None
    out = []
    for line in proc.stdout.splitlines():
        parts = line.split(" ", 1)
        out.append((parts[0], parts[1] if len(parts) > 1 else ""))
    return out


def history_blob_sizes(repo, shas, deadline):
    """{sha: size} for the blobs among these objects, without reading their content."""
    if not shas:
        return {}
    proc = subprocess.run(["git", "-C", repo, "cat-file", "--batch-check=%(objecttype) %(objectname) %(objectsize)"],
                          input="\n".join(shas) + "\n", capture_output=True, text=True, errors="ignore",
                          timeout=max(1.0, deadline - time.monotonic()))
    sizes = {}
    if proc.returncode != 0:
        return sizes
    for line in proc.stdout.splitlines():
        parts = line.split(" ")
        if len(parts) == 3 and parts[0] == "blob":
            sizes[parts[1]] = int(parts[2])
    return sizes


def stream_blobs(repo, shas, deadline):
    """Yield (sha, bytes) for each blob, from one git cat-file --batch process.

    The sha list goes in as a file, so the child never blocks on a pipe we are
    not reading, and each blob is handed over as soon as git has produced it.
    """
    handle = tempfile.NamedTemporaryFile("wb", delete=False)
    try:
        handle.write(("\n".join(shas) + "\n").encode("ascii"))
        handle.close()
        stdin = open(handle.name, "rb")
        try:
            proc = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"],
                                    stdin=stdin, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL)
        except OSError:
            stdin.close()
            return
        try:
            while True:
                header = proc.stdout.readline()
                if not header:
                    break
                parts = header.decode("utf-8", "replace").split()
                if len(parts) < 3:
                    continue
                data = proc.stdout.read(int(parts[2]))
                proc.stdout.read(1)
                yield parts[0], data
                if time.monotonic() > deadline:
                    raise subprocess.TimeoutExpired("git cat-file", HISTORY_SECONDS)
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()
            stdin.close()
    finally:
        try:
            os.unlink(handle.name)
        except OSError:
            pass


def load_history_cache(path):
    """{sha: [[label, key, value], ...]} from an earlier run, so a blob is read once."""
    if not path:
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if data.get("version") == 2 and isinstance(data.get("scanned"), dict):
            return dict((sha, [list(entry) for entry in entries]) for sha, entries in data["scanned"].items())
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return {}


def save_history_cache(path, scanned):
    if not path:
        return
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"version": 2, "scanned": scanned}, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def head_blobs(repo, deadline):
    """The object ids of the files in HEAD, to say whether a secret is still there."""
    try:
        proc = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "HEAD"],
                              capture_output=True, text=True, errors="ignore",
                              timeout=max(1.0, deadline - time.monotonic()))
    except (OSError, subprocess.SubprocessError):
        return set()
    out = set()
    if proc.returncode == 0:
        for line in proc.stdout.splitlines():
            parts = line.split("\t", 1)[0].split(" ")
            if len(parts) >= 3 and parts[1] == "blob":
                out.add(parts[2])
    return out


def redacted(value):
    """A short form of a matched secret: enough to recognise it, not enough to use it."""
    value = " ".join(value.split())
    if len(value) <= 6:
        return value[:2] + "*" * max(0, len(value) - 2)
    if len(value) <= 12:
        return value[:4] + "*" * max(1, len(value) - 6) + value[-2:]
    return value[:6] + "******" + value[-2:]


def history_finding(entry):
    count = entry["count"]
    paths = sorted(entry["paths"])
    shown = ", ".join(paths[:3]) + (", and %d more" % (len(paths) - 3) if len(paths) > 3 else "")
    detail = ("The same value appears in %s place(s) of the history, in %s file(s): %s. "
              "Still in HEAD: %s. Redacted: %s"
              % (format(count, ","), format(len(paths), ","), shown,
                 "yes" if entry["in_head"] else "no", entry["preview"]))
    return finding("secrets_history", 9, "critical",
                   "Secret in the git history: %s x%s %s#%s" % (entry["label"], format(count, ","),
                                                               entry["preview"][:6], entry["key"][:4]),
                   "(git history)", 0, detail,
                   "Rotate it. Deleting the line does not un-leak it.")


def check_secrets_history(root, deadline=None, cache_path=None):
    """Scan every version of every file in the history, once each, and group the hits.

    Reading the patches commit by commit reads the same line again for every
    commit it survives in, and on a long history that is the whole cost of the
    check. This walks the objects instead: every distinct blob is read exactly
    once, through one git cat-file stream, and the patterns are the ones the
    working tree is scanned with. Blobs over HISTORY_MAX_BLOB and binary files
    are skipped, and the report says how many.

    One secret is usually the same secret in every commit that carried it, so
    the hits are grouped by the matched value and reported once with a count.
    """
    repo = git_root(root)
    if not repo:
        return None
    if deadline is None:
        deadline = time.monotonic() + HISTORY_SECONDS
    out = CheckResult()
    hits = {}
    head = set()

    def record(label, value, sha, path):
        key = hashlib.sha1(value.encode("utf-8", "ignore")).hexdigest()[:16]
        entry = hits.get(key)
        if entry is None:
            entry = hits[key] = {"key": key, "label": label, "preview": redacted(value),
                                 "count": 0, "paths": set(), "in_head": False}
        entry["count"] += 1
        entry["paths"].add(path)
        if sha in head:
            entry["in_head"] = True

    try:
        objects = history_objects(repo, deadline)
        if objects is None:
            return None
        head = head_blobs(repo, deadline)
        sizes = history_blob_sizes(repo, [sha for sha, _ in objects], deadline)
        paths = {}
        for sha, path in objects:
            if path and sha not in paths:
                paths[sha] = path
        wanted, skipped_big, skipped_binary = [], 0, 0
        for sha, size in sizes.items():
            if size > HISTORY_MAX_BLOB:
                skipped_big += 1
                continue
            if os.path.splitext(paths.get(sha, ""))[1].lower() in BINARY_EXT:
                skipped_binary += 1
                continue
            wanted.append(sha)
        wanted.sort()
        cache = load_history_cache(cache_path)
        known = [sha for sha in wanted if sha in cache]
        todo = [sha for sha in wanted if sha not in cache]
        for sha in known:
            for entry in cache[sha]:
                if len(entry) >= 3:
                    record(entry[0], entry[2], sha, paths.get(sha, ""))
        scanned = {}
        total = len(todo)
        done = 0
        if total:
            for sha, data in stream_blobs(repo, todo, deadline):
                done += 1
                PROGRESS.step(done, total, "file versions")
                found = []
                if b"\0" not in data[:8192]:
                    # Only a line holding one of the keywords can match, so the scan
                    # jumps between those lines instead of walking every line.
                    lines_done = set()
                    for match in SECRET_WORDS_BYTES.finditer(data):
                        start = data.rfind(b"\n", 0, match.start()) + 1
                        if start in lines_done:
                            continue
                        lines_done.add(start)
                        end = data.find(b"\n", match.end())
                        line = data[start:end if end >= 0 else len(data)].decode("utf-8", "ignore")
                        if not SECRET_LINE_SHAPE.search(line) or PLACEHOLDER.search(line):
                            continue
                        for label, pattern in SECRET_PATTERNS:
                            hit = pattern.search(line)
                            if hit:
                                value = " ".join(hit.group(0).split())
                                found.append([label, hashlib.sha1(value.encode("utf-8", "ignore")).hexdigest()[:16], value])
                                break
                for label, key, value in found:
                    record(label, value, sha, paths.get(sha, ""))
                scanned[sha] = found
        merged = dict((sha, cache[sha]) for sha in known)
        merged.update(scanned)
        save_history_cache(cache_path, merged)
        ordered = sorted(hits.values(), key=lambda e: (-e["count"], e["label"], e["preview"]))
        for entry in ordered[:HISTORY_MAX_FINDINGS]:
            out.append(history_finding(entry))
        places = sum(e["count"] for e in hits.values())
        out.summary = ("%s place(s) with a secret in the history, %s distinct secret(s); "
                       "%s file version(s) in the history, %s read this run, %s already known, "
                       "%s over the 1 MB limit skipped, %s binary skipped"
                       % (format(places, ","), format(len(hits), ","), format(len(wanted), ","),
                          format(len(scanned), ","), format(len(known), ","),
                          format(skipped_big, ","), format(skipped_binary, ",")))
    except (OSError, subprocess.SubprocessError):
        out.note = "the git history scan hit its %d second limit, so part of the history was not read" % HISTORY_SECONDS
    return out


def looks_private(name, prev, lang):
    if name.startswith("_") or "private " in prev or "private " in name[:1]:
        return True
    if lang == "go" and name[:1].islower():
        return True
    if lang == "ruby" and (name.startswith("_") or "private" in prev):
        return True
    return False


def check_dead_code(root, files, lang="python"):
    out = []
    corpus = {}
    for path in counting(files, "source files"):
        corpus[path] = read_text(path)
    all_text = "\n".join(corpus.values())
    for path, text in corpus.items():
        lines = text.splitlines()
        for fn in find_functions(path, text):
            name = fn["name"]
            if name in ("?", "main", "Main", "__init__", "constructor", "render"):
                continue
            prev = lines[fn["line"] - 2].strip() if fn["line"] >= 2 else ""
            if not looks_private(name, prev, lang):
                continue
            uses = len(re.findall(r"\b" + re.escape(name) + r"\b", all_text))
            if uses <= 1:
                out.append(finding("dead_code", 40, "medium", "Unreferenced private function: " + name,
                                   rel(root, path), fn["line"],
                                   "Declared once, never called.",
                                   "Remove it, or wire it up if it was meant to be used."))
        if path.endswith(".py"):
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    for alias in node.names:
                        local = (alias.asname or alias.name).split(".")[0]
                        if local == "*":
                            continue
                        uses = len(re.findall(r"\b" + re.escape(local) + r"\b", text))
                        if uses <= 1:
                            out.append(finding("dead_code", 40, "low", "Unused import: " + local,
                                               rel(root, path), node.lineno,
                                               "Imported and never used.", "Remove the import."))
    return out


def check_duplication(root, files):
    out = []
    funcs = []
    for path in counting(files, "source files"):
        text = read_text(path)
        for fn in find_functions(path, text):
            toks = tokens(fn["body"])
            if len(toks) < 30:
                continue
            funcs.append((path, fn, toks, shingles(fn["body"])))
    seen = set()
    for i in range(len(funcs)):
        for j in range(i + 1, len(funcs)):
            p1, f1, t1, s1 = funcs[i]
            p2, f2, t2, s2 = funcs[j]
            if p1 == p2:
                continue
            if min(len(t1), len(t2)) / max(len(t1), len(t2)) < 0.6:
                continue
            if not s1 or not s2:
                continue
            score = len(s1 & s2) / len(s1 | s2)
            if score >= 0.75:
                key = tuple(sorted([rel(root, p1) + str(f1["line"]), rel(root, p2) + str(f2["line"])]))
                if key in seen:
                    continue
                seen.add(key)
                out.append(finding("near_duplicate", 23, "high",
                                   "Near-duplicate: %s and %s (%.2f)" % (f1["name"], f2["name"], score),
                                   rel(root, p1), f1["line"],
                                   "Same logic in two places: %s:%d and %s:%d." % (rel(root, p1), f1["line"], rel(root, p2), f2["line"]),
                                   "Extract one copy, or keep both with a written reason."))
    return out


def check_complexity(root, files):
    out = []
    for path in counting(files, "source files"):
        text = read_text(path)
        lines = text.splitlines()
        for fn in find_functions(path, text):
            body = fn["body"].splitlines()
            length = fn["end"] - fn["line"] + 1
            if path.endswith(".py"):
                indents = [len(l) - len(l.lstrip()) for l in body if l.strip()]
                base = min(indents) if indents else 0
                nesting = max([(i - base) // 4 for i in indents], default=0)
            else:
                depth = mx = 0
                for line in body:
                    depth += line.count("{") - line.count("}")
                    mx = max(mx, depth)
                nesting = max(0, mx - 1)
            if length >= 40 or nesting >= 4:
                out.append(finding("complexity", 40, "low",
                                   "Long or deeply nested function: " + fn["name"],
                                   rel(root, path), fn["line"],
                                   "%d lines, nesting %d." % (length, nesting),
                                   "Split it, or record why it stays."))
    return out


def check_sql(root, files):
    out = []
    for path in counting(files, "source files"):
        text = read_text(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith(("//", "#")):
                continue
            for pattern in SQL_CONCAT:
                if pattern.search(line):
                    out.append(finding("sql_concat", 7, "critical", "SQL built by concatenation",
                                       rel(root, path), lineno,
                                       "A query is assembled from strings, so input can reach it.",
                                       "Use parameters, or an interpolated query that binds them."))
                    break
    return out


def check_exceptions(root, files):
    out = []
    for path in counting(files, "source files"):
        text = read_text(path)
        for pattern in EMPTY_CATCH:
            for m in pattern.finditer(text):
                line = text[:m.start()].count("\n") + 1
                out.append(finding("empty_catch", 10, "critical", "Empty catch block",
                                   rel(root, path), line,
                                   "The exception is swallowed: no log, no rethrow, no user result.",
                                   "Log or rethrow, and never both silently."))
    return out


def check_async(root, files):
    out = []
    for path in counting(files, "source files"):
        if not path.endswith((".cs", ".py")):
            continue
        text = read_text(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith(("//", "#")):
                continue
            for pattern in ASYNC_BLOCK:
                if pattern.search(line):
                    out.append(finding("async_block", 12, "high", "Blocking call on an async path",
                                       rel(root, path), lineno, "Synchronous wait on a task: deadlock and thread starvation.",
                                       "Await the task, and pass the token through."))
                    break
    return out


def module_name(root, path, text):
    r = rel(root, path)
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        name = r[:-3].replace("/", ".")
        return name[:-9] if name.endswith(".__init__") else name
    if ext == ".cs":
        m = re.search(r"^\s*namespace\s+([\w.]+)", text, re.M)
        return m.group(1) if m else r
    return r.rsplit(".", 1)[0]


def check_import_cycles(root, files):
    mods, edges = {}, {}
    for path in counting(files, "source files"):
        text = read_text(path)
        mods[path] = module_name(root, path, text)
        deps = set()
        ext = os.path.splitext(path)[1].lower()
        if ext == ".py":
            try:
                tree = ast.parse(text)
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        deps.update(a.name for a in node.names)
                    elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                        for alias in node.names:
                            deps.add(node.module + "." + alias.name)
                        deps.add(node.module)
            except SyntaxError:
                pass
        elif ext == ".cs":
            deps.update(re.findall(r"^\s*using\s+([\w.]+)\s*;", text, re.M))
        else:
            deps.update(re.findall(r"""from\s+['"](\.{1,2}/[^'"]+)['"]""", text))
            deps.update(re.findall(r"""require\(\s*['"](\.{1,2}/[^'"]+)['"]\s*\)""", text))
        edges[path] = deps
    by_name = {}
    for path, name in mods.items():
        by_name.setdefault(name, path)
    graph = {}
    for path, deps in edges.items():
        targets = set()
        for dep in deps:
            if dep.startswith("."):
                base = os.path.dirname(path)
                cand = os.path.normpath(os.path.join(base, dep))
                for ext in ("", ".py", ".js", ".ts", ".tsx", ".jsx"):
                    for p in (cand + ext, os.path.join(cand, "index" + ext)):
                        if p in mods:
                            targets.add(p)
                continue
            if dep in by_name:
                targets.add(by_name[dep])
                continue
            prefix = dep + "."
            matches = [p for name, p in by_name.items() if name.startswith(prefix)]
            if len(matches) == 1:
                targets.add(matches[0])
        graph[path] = targets
    cycles, seen = [], set()
    def walk_cycle(start, node, path_stack):
        for nxt in graph.get(node, ()):
            if nxt == start and len(path_stack) > 1:
                key = tuple(sorted(path_stack))
                if key not in seen:
                    seen.add(key)
                    cycles.append(list(path_stack))
            elif nxt not in path_stack and len(path_stack) < 6:
                walk_cycle(start, nxt, path_stack + [nxt])
    for path in graph:
        walk_cycle(path, path, [path])
    out = []
    for cycle in cycles[:20]:
        out.append(finding("import_cycle", 31, "medium", "Import cycle: " + " <-> ".join(os.path.basename(p) for p in cycle),
                           rel(root, cycle[0]), 0,
                           "Modules depend on each other in both directions.",
                           "Move the shared type down a layer, or invert the dependency."))
    return out


ENTRY_NAMES = {"__init__", "main", "program", "startup", "index", "app", "manage", "conftest",
               "setup", "wsgi", "asgi", "test", "tests", "vite.config", "next.config", "jest.config"}


def check_unused_files(root, files):
    out = []
    texts = {p: read_text(p) for p in files}
    # One pass counts the files that contain each word, so the loop below does a
    # dictionary lookup instead of a regex over every other file.
    word_files = {}
    for text in texts.values():
        for word in set(re.findall(r"\w+", text)):
            word_files[word] = word_files.get(word, 0) + 1
    for path, text in texts.items():
        stem = os.path.splitext(os.path.basename(path))[0]
        if stem.lower() in ENTRY_NAMES or stem.startswith("test_") or stem.endswith("Test"):
            continue
        if stem.endswith(".designer") or stem.endswith(".g"):
            continue
        has_code = bool(re.search(r"(?m)^\s*(def |class |function |func |public |private |internal |sub |module |type )", text))
        if not has_code:
            continue
        if re.match(r"^\w+$", stem):
            hits = word_files.get(stem, 0)
            if hits and re.search(r"\b" + re.escape(stem) + r"\b", text):
                hits -= 1
        else:
            hits = 0
            for other, other_text in texts.items():
                if other == path:
                    continue
                if re.search(r"\b" + re.escape(stem) + r"\b", other_text):
                    hits += 1
        if hits == 0:
            out.append(finding("unused_file", 40, "low", "File nothing references: " + rel(root, path),
                               rel(root, path), 0,
                               "No other source file mentions this file or its type.",
                               "Remove it, or wire it in."))
    return out


def check_clean_delivery(root, files):
    out = []
    temp = re.compile(r"(\.orig|\.rej|\.bak|~|\.swp|\.tmp)$|(^|/)(\.DS_Store|Thumbs\.db)$")
    for path in files:
        r = rel(root, path)
        if temp.search(r):
            out.append(finding("temp_file", 40, "low", "Temporary file in the tree: " + r, r, 0,
                               "An editor or merge leftover is committed.", "Delete it."))
    for path in counting(files):
        if os.path.splitext(path)[1].lower() not in SOURCE_EXT:
            continue
        text = read_text(path)
        run = 0
        start = 0
        for lineno, line in enumerate(text.splitlines(), 1):
            s = line.strip()
            commented = s.startswith("//") or (s.startswith("#") and not s.startswith("#!"))
            codeish = any(tok in s for tok in (";", "()", " = ", "return ", "if ", "for "))
            if commented and codeish:
                if run == 0:
                    start = lineno
                run += 1
            else:
                if run >= 3:
                    out.append(finding("commented_code", 40, "low", "Commented-out code block",
                                       rel(root, path), start, "%d consecutive commented code lines." % run,
                                       "Delete it; the history keeps it."))
                run = 0
        if run >= 3:
            out.append(finding("commented_code", 40, "low", "Commented-out code block",
                               rel(root, path), start, "%d consecutive commented code lines." % run,
                               "Delete it; the history keeps it."))
    return out


TODO_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b[: ]*(.{0,80})")


def check_todos(root, files):
    notes = []
    for path in counting(files):
        if os.path.splitext(path)[1].lower() not in SOURCE_EXT:
            continue
        for lineno, line in enumerate(read_text(path).splitlines(), 1):
            m = TODO_RE.search(line)
            if m:
                notes.append({"file": rel(root, path), "line": lineno,
                              "text": (m.group(1) + ": " + m.group(2)).strip()[:100]})
    return notes


def changed_lines(root, ref):
    try:
        proc = subprocess.run(["git", "-C", root, "diff", "--unified=0", ref + "...HEAD"],
                              capture_output=True, text=True, errors="ignore", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    files, current, line = {}, None, 0
    for raw in proc.stdout.splitlines():
        if raw.startswith("+++ b/"):
            current = raw[6:]
            files[current] = set()
        elif raw.startswith("@@"):
            m = re.search(r"\+(\d+)(?:,(\d+))?", raw)
            if m and current:
                start = int(m.group(1))
                count = int(m.group(2) or 1)
                files[current].update(range(start, start + count))
    return {k: v for k, v in files.items() if v}


def has_arabic(text):
    return bool(re.search(r"[\u0600-\u06FF]", text))


def scan_conditions(root, files):
    ui_files = [p for p in files if is_ui_file(p)]
    arabic = False
    for path in (ui_files or files):
        if has_arabic(read_text(path)[:20000]):
            arabic = True
            break
    money = notify = False
    for path in counting(files, "source files"):
        if os.path.splitext(path)[1].lower() not in SOURCE_EXT:
            continue
        text = read_text(path)[:200000]
        if re.search(r"(?i)\b(decimal|currency|money)\b|\bamount\b", text):
            money = True
        if re.search(r"(?i)\b(notification|notify|toast|snackbar|badge)\b", text):
            notify = True
    return {"ui": bool(ui_files), "arabic": arabic, "money": money, "notify": notify}


def run_command(cmd, cwd, timeout=600):
    try:
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="ignore", timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except FileNotFoundError:
        return None, "command not found: " + cmd[0]
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)


def run_scan(root, diff_ref=None, do_build=False, do_tests=False, do_history=True, history_cache=None):
    PROGRESS.phase("walking files", *PHASE_WALK, files="counting files")
    project, evidence = detect_project(root)
    all_files = list(walk(root))
    files = [p for p in all_files if os.path.splitext(p)[1].lower() in SOURCE_EXT]
    PROGRESS.phase("source scan", *PHASE_SOURCE,
                   files="%s source files" % format(len(files), ","))
    conditions = scan_conditions(root, files)
    findings, skipped = [], []

    full = project in ("python", "dotnet", "node")
    checks = [
        ("secrets", lambda: check_secrets_files(root, all_files)),
        ("near_duplicate", lambda: check_duplication(root, files)),
        ("complexity", lambda: check_complexity(root, files)),
        ("sql_concat", lambda: check_sql(root, files)),
        ("empty_catch", lambda: check_exceptions(root, files)),
        ("unused_file", lambda: check_unused_files(root, files)),
        ("clean", lambda: check_clean_delivery(root, all_files)),
    ]
    checks.insert(2, ("dead_code", lambda: check_dead_code(root, files, project)))
    if full:
        checks.append(("async_block", lambda: check_async(root, files)))
        checks.append(("import_cycle", lambda: check_import_cycles(root, files)))
    else:
        skipped.append({"check": "import_cycle",
                        "reason": "no %s resolver: import graphs are built for python, dotnet and node only" % project})
        skipped.append({"check": "async_block",
                        "reason": "blocking-call patterns are written for C# and Python only"})
    ran = []
    history_summary = None
    checks_from, checks_to = PHASE_CHECKS
    span = checks_to - checks_from
    for index, (name, fn) in enumerate(checks, 1):
        PROGRESS.slice("checks %d/%d: %s" % (index, len(checks), name),
                       checks_from + span * (index - 1) / float(len(checks)),
                       checks_from + span * index / float(len(checks)))
        try:
            result = fn()
        except Exception as exc:  # a check must never take the scan down
            skipped.append({"check": name, "reason": "check failed: %s" % exc})
            continue
        if result is None:
            skipped.append({"check": name, "reason": "not available"})
            continue
        findings.extend(result)
        ran.append(name)
        if getattr(result, "note", None):
            skipped.append({"check": name, "reason": result.note})

    PROGRESS.phase("todos", *PHASE_NOTES)
    notes = check_todos(root, all_files)

    diff_files = None
    empty_diff = False
    if diff_ref:
        PROGRESS.phase("diff against %s" % diff_ref, *PHASE_DIFF)
        changed = changed_lines(root, diff_ref)
        if changed == {}:
            empty_diff = True
        elif changed is None:
            skipped.append({"check": "diff", "reason": "git diff against %s failed; the whole tree was scanned" % diff_ref})
        else:
            diff_files = changed
            findings = [f for f in findings
                        if f["file"] in diff_files and (not f["line"] or f["line"] in diff_files[f["file"]])]

    build_state = None
    if do_build:
        PROGRESS.phase("build", *PHASE_BUILD)
        if project == "dotnet" and shutil_which("dotnet"):
            code, out = run_command(["dotnet", "build", "-c", "Release", "--nologo", "-v", "q"], root)
            build_state = (code, out)
        elif project == "node" and shutil_which("npm"):
            code, out = run_command(["npm", "run", "build", "--silent"], root)
            build_state = (code, out)
        elif project == "python":
            code, out = run_command([sys.executable, "-m", "compileall", "-q", "."], root)
            build_state = (code, out)
        else:
            skipped.append({"check": "build", "reason": "no build command for this project type"})

    test_state = None
    if do_tests:
        PROGRESS.phase("tests", *PHASE_TESTS)
        if project == "dotnet" and shutil_which("dotnet"):
            test_state = run_command(["dotnet", "test", "--nologo", "-v", "q"], root)
        elif project == "python" and shutil_which("pytest"):
            test_state = run_command(["pytest", "-q"], root)
        elif project == "node" and shutil_which("npm"):
            test_state = run_command(["npm", "test", "--silent"], root)
        else:
            skipped.append({"check": "tests", "reason": "no test command available"})

    # The history scan is the slow one, so it runs last: everything else is
    # already done and the line sits at 99% until it finishes.
    if do_history:
        PROGRESS.phase("git history (last step)", *PHASE_HISTORY)
        try:
            result = check_secrets_history(root, cache_path=history_cache)
        except Exception as exc:  # a check must never take the scan down
            result = None
            skipped.append({"check": "secrets_history", "reason": "check failed: %s" % exc})
        if result is None:
            skipped.append({"check": "secrets_history", "reason": "not a git repository"})
        else:
            findings.extend(result)
            ran.append("secrets_history")
            if getattr(result, "note", None):
                skipped.append({"check": "secrets_history", "reason": result.note})
            history_summary = getattr(result, "summary", None)
    else:
        skipped.append({"check": "secrets_history", "reason": "skipped with --no-history"})

    sev_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda f: (sev_rank.get(f["severity"], 9), f["file"], f["line"] or 0))
    return {
        "notes": notes,
        "generic_only": not full,
        "empty_diff": empty_diff,
        "root": os.path.abspath(root),
        "project": {"type": project, "evidence": evidence},
        "files": len(all_files),
        "source_files": len(files),
        "conditions": conditions,
        "findings": findings,
        "skipped": skipped,
        "checks_run": ran,
        "history_summary": history_summary,
        "diff": diff_ref,
        "diff_files": len(diff_files) if diff_files else None,
        "build": build_state,
        "tests": test_state,
    }


def shutil_which(name):
    for base in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(base, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


STATUS_PASS, STATUS_FAIL, STATUS_NOTRUN, STATUS_NA = "PASS", "FAIL", "NOT RUN", "N/A"


def build_items(scan):
    by_item = {}
    for f in scan["findings"]:
        by_item.setdefault(f["item"], []).append(f)
    items = []
    skipped_checks = {s["check"] for s in scan["skipped"]}
    for n, title, tier, mode, note in ITEMS:
        found = by_item.get(n, [])
        if mode == "scan":
            if n == 24:
                if not scan["checks_run"]:
                    status, ev = STATUS_NOTRUN, "No check could run."
                else:
                    status = STATUS_PASS
                    ev = "%d checks ran, %d skipped." % (len(scan["checks_run"]), len(scan["skipped"]))
            elif n == 7 and scan["source_files"] == 0:
                status, ev = STATUS_NOTRUN, "No source files to inspect."
            elif found:
                status = STATUS_FAIL
                ev = "%d finding(s): %s" % (len(found), found[0]["title"])
            else:
                status, ev = STATUS_PASS, "0 findings."
        elif mode == "fail_only":
            if found:
                status = STATUS_FAIL
                ev = "%d finding(s): %s" % (len(found), found[0]["title"])
            else:
                status, ev = STATUS_NOTRUN, note
        elif mode == "diff":
            if scan["diff"] and scan["diff_files"] is not None:
                status, ev = STATUS_PASS, "Scoped to %d changed file(s) against %s." % (scan["diff_files"], scan["diff"])
            else:
                status, ev = STATUS_NOTRUN, note
        elif mode == "git":
            reason = ""
            for entry in scan["skipped"]:
                if entry["check"] == "secrets_history":
                    reason = entry["reason"]
            summary = scan.get("history_summary") or ""
            if found:
                status = STATUS_FAIL
                ev = "%d finding(s): %s" % (len(found), found[0]["title"])
                if summary:
                    ev += " | " + summary
            elif reason and reason != "not a git repository":
                status, ev = STATUS_NOTRUN, reason
            elif summary:
                status, ev = STATUS_PASS, "0 findings. " + summary
            else:
                status, ev = STATUS_NOTRUN, note
        elif mode == "build":
            if scan["build"] is None:
                status, ev = STATUS_NOTRUN, note
            elif scan["build"][0] == 0:
                status, ev = STATUS_PASS, "Build exit 0."
            elif scan["build"][0] is None:
                status, ev = STATUS_NOTRUN, scan["build"][1]
            else:
                status, ev = STATUS_FAIL, "Build exit %s." % scan["build"][0]
        elif mode == "tests":
            if scan["tests"] is None:
                status, ev = STATUS_NOTRUN, note
            elif scan["tests"][0] == 0:
                status, ev = STATUS_PASS, "Tests exit 0."
            elif scan["tests"][0] is None:
                status, ev = STATUS_NOTRUN, scan["tests"][1]
            else:
                status, ev = STATUS_FAIL, "Tests exit %s." % scan["tests"][0]
        elif mode.startswith("cond_"):
            key = mode.split("_", 1)[1]
            if not scan["conditions"].get(key, False):
                status, ev = STATUS_NA, note
            else:
                status, ev = STATUS_NOTRUN, "Needs a human: this project has the condition; review the item by hand."
        else:
            status, ev = STATUS_NOTRUN, note
        items.append({"n": n, "title": title, "tier": tier, "status": status, "evidence": ev})
    return items


def score_items(items):
    applicable = [i for i in items if i["status"] != STATUS_NA]
    checked = [i for i in items if i["status"] in (STATUS_PASS, STATUS_FAIL)]
    w_pass = sum(TIER_WEIGHT[i["tier"]] for i in checked if i["status"] == STATUS_PASS)
    w_checked = sum(TIER_WEIGHT[i["tier"]] for i in checked)
    crit = [i for i in checked if i["tier"] == 1]
    crit_pass = sum(3 for i in crit if i["status"] == STATUS_PASS)
    crit_total = sum(3 for i in crit)
    score = round(100 * w_pass / w_checked) if w_checked else 0
    return {
        "delivery": score,
        "weight_passed": w_pass,
        "weight_checked": w_checked,
        "checked": len(checked),
        "applicable": len(applicable),
        "coverage": round(100 * len(checked) / len(applicable)) if applicable else 0,
        "critical_pct": round(100 * crit_pass / crit_total) if crit_total else None,
    }


def report_type(scan):
    return scan["project"]["type"]


def build_report(scan, items, score, command):
    counts = {STATUS_PASS: 0, STATUS_FAIL: 0, STATUS_NOTRUN: 0, STATUS_NA: 0}
    for item in items:
        counts[item["status"]] += 1
    crit_notrun = [i for i in items if i["tier"] == 1 and i["status"] == STATUS_NOTRUN]
    verdict = "HOLD" if (counts[STATUS_FAIL] or crit_notrun) else "PASS"
    return {
        "tool": "delivery-gate",
        "version": VERSION,
        "command": command,
        "root": scan["root"],
        "project": scan["project"],
        "diff": scan["diff"],
        "score": score,
        "verdict": verdict,
        "counts": {"pass": counts[STATUS_PASS], "fail": counts[STATUS_FAIL],
                   "not_run": counts[STATUS_NOTRUN], "na": counts[STATUS_NA]},
        "language_note": ("language unknown: generic checks only" if scan.get("generic_only")
                          else "%s checks" % report_type(scan)),
        "notes": scan.get("notes", []),
        "checks_run": scan["checks_run"],
        "skipped": scan["skipped"],
        "findings": scan["findings"],
        "items": items,
        "note": "Mechanical scan only. The score covers the items this tool could check; "
                "items marked NOT RUN need a human and are not counted as passed.",
    }


MARK_IMG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAgJUlEQVR4nG16abBl11XeWmvvfYY7vqHf1LNas9qWrJZsWbbkGQvwgCcMTgUwIVQKF0NlYigKpwJJIBWoUE4CYfgBCYMLkrIpA5aNwZblSZYldVvqltStbvXw5uHO955h77VWfpz7Wm2H8+O9++47dc7ea61vr7W+9eEt97wDAAEE/pGLAECVAQCRVEFBlIyqVv9GQCAEVYMoAISIRMbZ0WgSymLl4BKX0t9eVxUykaiIiIro/tNVFRG/+52qqqKqAAiw/yLE6qWv/EQQBVS1iCjC+8+Z3rf/XAVQRASF6ltFAwCIBlERAZGuv8AaS86WzMMyf9Vr7njfh96L6aFvn7720pln1l58YtxdAyRjrCCqyNQE+8sCANxf/D9mx+n3IlMr6/5aARBvueft+3fgdLkA1T4Rp09WBAEEwP2NoUEEREAiQjBknA1EA18eOrL8kR9816tP3fe1py+d/urZnctXlayxtay/2V99Ph/tkrFIRitv6I3+AACQynw3rPy6o1R1uj1VfcU3YK/7EW+0B1bxgwDAqAhIQICAiHjd8saAs8bZgNBXXjyy+GPf99Y3PPT6s+uD3/nkl8ab/QQQCfJxV2TPxrXF2x4sBzvd9RfycYdoug3E69ZUucH8qnA9uKoQqNw0vUVfcYNFJNXK2JUTru+fBBABENSgQahWjkCEhsBajGwJMgJdOLz4Tx5589vf9MbtEv7ksXNXX9pIC23HdQAkY40xAOqzfjHuJens8u0PT3prvY3z+aiLaMhFRCgiIkA3RFC1etVpMCtMPSWo9AqGABDwlnu+p4p1VUU0NzoP0WAFVEAkBEIyBiMnBjNWH5njtxx619seeuiB+3fEfPHZy5cvbbmxN0GsmHGvv/bS2fGg02rPElFZ5sKBy1IBk/qstbVytDfavZQPd1kYjUMiBFCtIgsqf+h3YEO1coDsQ18VFOwNhuf9z6CIBEjXMWrIWKuEnjkvynS+df+9d33v2x686+Sda2P+i9MvX17dcxnXPRAmIUyuvHD6hW891t962RiTtpeXjtzenjtAaJSV2Y/6m6CU1toHTrxOykl/5+VRZz0UYzLOWGcMKIAwTEGiijo9RKbwqMICREEqD7wTFBUFpwhGQCQyhKZCBYdQ+FIQ6o364RPH7n7DqQcefu3CysrF3eHTL21sbQ5MVtoARpCLcuvKpRe/+dj25ecMSaMxa8gW2aRkrs2tHFg5VkvrHHzpCwjMIWPWKGmlrQORi/ykM+6sjvvbXBYKgMbKfpyrSuWE6zhGrFAsoIC3veaRaoPGkgqyiqoIiwRW1Shy7dnZw8eO3nbyzpvuOJkuLw9Q1vuDtc6gzHzkxXpAwVAUm5cvvfitr25ePE0hr9ebSX02TZvV/stiNB70gmhtdmVmYSWNUw3e+zxwkOCFg3Fx2jzQaMwRgc8H2XB3MtjOx31fliAKREQGAIEAgEAEERVUVAAA77j3EQLyApNsnMZxkqa1en12bm5xafngkSMLK4fTxowH0x0Vu+OsVxbegItdbK0FIqViMlm/fOmF09/YfPFpHnfraa3ZXoxrDWudsATvkUg4BM9lNhyPO4qmPrPUnFlyziEHZWZlEeHpTtKkMVtvzdZqdQIpJsNs2CmzQTkZFmXGXAgzoasSiKiAKJ489QgLpmnywR/6QHvxKENExgWBSe6Hg1G3N+gNR7lnG0VRq5626i5JrTEq0Bv1r125+PLZb+5efE7H/XpSq9XmoqQexQmDZlk+M9MC7wcbexQ7iAwH0eB9PsqyQani6nPNuaVaUqfgxXutsg0zh1KY0do4rqW1mSitx0ktjiJjTZlPNq++MOmuTzOggojgXfd9X5EXv/TxX0pnD/7dl54JInlelEWpKgDknHNpHCWpixOKYopsBmFjsHtl9fzGC9/OLr8UFVk9adaacy6pRVGsRP3RuN2uf+SH3vOqd73x62Xn249+/fL//vxwdcc0a2SMBA7Bl/mwzPpMiK2ZZOZAEtVtAApMqqDKqqoiwsDMgUXFGOOixFrHYP2ko0VP9497vOVVb1s6ePjHf+6XP/1Xn7ORc9YaY1wUE5EiCYCEUEoYldluPtgb73S76/nGKuztRF5qSStuzEZp3UYOAYdZHifRO972+g//yHv98fkvDzee2lmjJI062fYnH1v7zNeL3pjqCRrQICocykk+HrAGridYb7m4kVAcgSUFZAEAIlJQZQGRqkBSVa8R5ZvX05xVkcglm7sD52wURYhEhJurl0eD7ng8ysaDYTEYl+PCj7gYO+9r6OaTZtI+bOsNE0VkLIuO8rzWiN/x8IM/+OHvP3D3TY8PN1/avhDZyBfFsNM1cdL+2CMH3vO67f/z+PqjT2Z7A1NLTBw520AXq/dcTMrRtpeNwhnjYjKRAYdqnHXWRcZFVJ1CVc4ml2XjOHJkLYBaFJ2mMRZhjpPo2ae++uw3HgUpyKAx1jiTRLV6nEbxvJ2pu3ojilNjDKtkIZTsF5bn3vXAW77/kYfn7jjyVN753PYFQWxGtSqnkLVclJuXr0WN+uzPvHfhQ2/ufvbJzc8/Oby2I6CYWJPEJoksN7ksucil9Kojz56DnyggYNQ8MLtwDLkQ1irn+jJTzuKkSdZYFq5qDBUBxMl4dOml0/WEmnM3GRtbF7koslFCkSMkVgkCY+9FfHu2df8dN731Dfe97oG7zULrudD7YvdyxiG1UVWlKWFQEBZANM7mo/G1bt/V0/mPvunkhx8Kz7y8/fdPbT55drLTFyCKDToTRa3KmlEIELz3RShLKYYHFle622sieVUVK2DwuTGR0cjKfpoQUABgZhVNG7OtuWUiQ9YqQFaUHHJjKW3Ulhbmbr/9+H33nrz77tvmDi12KJzOumu9y0KQOGvI5MwMCqgKyqqMCqICgAYd2pBlay9fQWdbrzm0+IY7Du4M8ueuDE6/1D338mB1s+gN2Qe0xtRScimZyMQSyqI10+7tbogq7WdjBRBh5GCrVoarhVe1BBkkJTTG2oDQbNUfPPXalcOLh46trBxfaS/OuVYyRL1QTnbHa0HVGmq4REHzqq9AUFFWYJUgHFTNfhIVVUS0zkng3bW1bQCXJI37Ds4+fPsCk+4MiqtbxepO76VrO18+E3JP1lkQVHVRvG/hVypRUSYlCwhV/KuoMIsokiEDaEgUTYS/9h9+duXu28/57kT5YpkNyr1ij4lMzbq6cTGZqtZiFVARVUYQVVYRmJ6GqCA8PURQQUAF1FpDiMEXO6vDTVWD1sZxemImvXPZvPs18V1L4bf/BgAIEI11UQIAoCJTBwAqqIIoWFURDtX2VJVVqhOWiPIQDh8+5O46+Oeb54bBWyJnTGKjuo2J0CFNuwUFIGAGBgwgolICc2UxARQVwOrhoCosAioACJgzOIrS2JY+BFYeZ4PesMuChGEmLuscDZniWAAACRWn9lcFUNCqOWALiiIqIlC9kgCQVP20NTK0V+ZAthlZhKoDqyICBUAASFEAVNWLBGEvHKQqD5RRWVREEUBUpuWlStUsCdGDC624NumUo0Fe7u6Z/igykTMCgBQm3VDmUITIWVARYVFWnZb2gKCgCghKFgHYl8wsIsoCimQshBIUAYADA4BBDKqgiqIAqoSiIIhBwbAAIqvkwoWEIOoFWEFEAkBQEQUDqqKiqAoCiKiI9P5D83u0ema47ctAgNL0LrN5vkSWQLiqnlmCcImIviyERVUAAamKIgJQUCAk9MFXhhERVARLU6AohOCDCAKSQqPZbMy2XSNVQwwaVIJIqeKZs+BzDl7FCweRIBoURLRygbAoT7sVQp2IvH6uPYy2v9hZk4CgJiv19vpN9Tkfdi5yzqAKDMBa4VOEs9Fo2rVXXILuUwpVhRpCKSKEqIEBAK2rwKeqUjKLgkKSps9+5Ru//9F/9ccf/XmZ5AGh5FBIKNhPpMzEB5FSpNSqEhdW4arcBay6K2Wp0n9qXbuePzXYbKsblNkgz3745jd8aPlVk15J0PGrW6QIIqDXAx3yImNhUNCKdREWVQBRUEKk4L2KqKKKIAIZFzhU3EvwoSjKJI3XL1/51E/9x9EXL94eLRBgIcGLlMKFSMahUPGqokCKKsLChQ+T4EsJZWBVRVVAFARVjQA6PDSl/fk73300nv/QsdffWT/w8b/4nxPCKLLl+kaZFaQoUsWrgIL3hYgHEMWKuZApBaFqAZFDKcKAwMJWxBpbqooyInHhi7xwMzMb5y7hXvmuX/znt/zbD+zsdclLQEJGRZAq7QKo6lgDOVNPYouEiIGkn2Wj8XjcH3LJxhIazIowzMuBZn995ZlfuO8HtvZ2f/F/fWI4n87ONnvPXg0Dx1kBZQDPgCAiZIyyqDAAADhQARXAKqehRURflsJMBkvvrUYuinMREEWCUJRl4ZFMNhhZdPGhue18FMpA1iHIlO9AQKSJcjNyd6Xzru87F7Z2rmwOO/3Z4NuNWJebxcrhDcw3d3Yw92LcxWvj+hHz5cGVyZOfPX/mbH8mXjpyqBz1s3O7kB4R76HI1ZdoYlUlQyLCzESEiCpBhZEMAgKpRSL2ZfCFtVEBEyKMXdSToBzQGJ/7bDhumzTvDgxR0qwxg1clrsg8JIOGKKB5S2vxRJe/+Nmnn3ribGdjtxiOfTbxPogIEsSzjdq9R4++6fatGZn0Bv2i1T99Nj0WPWMQ71hcsKbod/uffTbrudpSDVS1CCRIFkHFkiVEESEEAELhim9RAFCyAMgh+GxikLgM3pRoE6VI0RBRmIyTON3pbJ776y+1G0232B6VXkQBhBCIUIAQ8Z/OHs7Obf7uX3919dLaZPVyd/NaPhkE9iEEQhunjaRoDz6zrX/3TOMHXgsPHh/JwOvRwaPftPHENmujwSR/sZ/30+joEtXrioS5BxG0EQjYpKkKiKRAiCb4QlH2+S7BE3c9LCG4pNXr9Yp8pApqCMi4KK23D9Rdcsv3nnzqK4/l39784E//WP1jj+wWhVEEVEQ0ZNjQR2ePXf7Cc3/xzbNhdWP1ma/t9rcKNOQiE0UIyEXBkwmWZaM5V28vhc4oedtdxftP5ZMMch6dfbG8tg4TT2k9WpjFdo1qNWjW4PT5yZ8+ivU2obHOcZGFsgRCIiecAedoHJExZKyqIlE+6hCw+AlzMIbiOPWDHtXqbnb+K7//ac7LU4+8sf2xRzbZE2sAARAydsj+vbNHnvzzxz/zldPY2br43DeiwytHbn/w+OGj7dbc1ZevXn35CiHmRZaNB4PO9mTtwvzSTaPPPROR0FvvDBqap07KHTfzMAt5hkBIRIjqLI8mKirFAIQzYYGq+FEkIAQiB1WirUAcvJ87sPiGt7xzpzsKzKPJ5NrVq/VGq1ZvrF164aEPfo+17uuf+sLeL/2PU//+J0thAQGATMo75g+UX7v0mb95nMe957/9+PyrX/WOh970Ix/4AWnMPH3mxd5Wz5KLo9iRs+isTYvBXmf7Wmt2JX/06XihlS/VtSHGGFtPKLLsQ0VYkTU8GAFo1FhAihdn50C4LAtm4VBMemugglAlNLAIKBxq7QPQPDLYOJukdW9xfWd1Ydyc1NKs35NW+tBv/IvLnZ2dv3lGP7Ie7jrIowkhKsHNY/PoJ78g2fji2SfSI0ff++a3/PrP/8zG7uA3fu/Pvv7k6WFvACpZURACkXFktTbn0eRZz5io+Ptvu/fdn4+ydOWAqKIhAivMVaXJez0BBSnZZ7XWiVF325djRALXBLAKJVHFMwNVB213d6vbGwz6g72d7TKbAGh351o+Gbsk3nj6/GCUtx84UYZStgYAKixj71cazbXHnlu7vL577XwRuzvvuOunfuInzl689tF/+e/+9stf885EMy1jI0IjAt4HVgLAqDaHUUKJK6/t2vWudPqhMwQWZVEEQFRQEJadHrkImAkUmIe9HV/mwZfe58w5Imk1/kAlVUEy2biv4uOkBoiRi2qNuSBehMmY/vpuudGrL8xl+STrDAgRVEvlBYzOf+uFbDzqDXddvf36+1+/NZj8m1/9b1d6/QOHltA5ZVFAMITGIFkbRTZJ0TjTaMVJjMxwedsCFms7khUqAiwoqsbqKAudoYkdgCS1BhrDEowxaBMQBuV9frTiyhGJTJFPxv29OE19WSBLszUfBNSXaCjrjzvnLqXzLQbpXdtkVI9Alngw2bmymU/6hUotbZ779gv/5Td/5+K19Xq9kY+LMM6l8ACKQACEREDGOGcjZ6I0ShvWmnJjz1ob+sMwmHBRKov6gLUYNnd5OEZj2JdpfZZ9WbHraGL1OVaVKE5HBwQKVXrr767V6y2RwByajbZGcZFnACAAL/3Dk4u3Hp89cejMn37+az/8KzwcoXNFdzjqDZgLRWtNtL6xde7ci6mL/DALw8nUqNNJEiIREKGxZIxxcVyrx7XUdweooGUuk4xzL545sKkleOEaAhCSiNSac5NRn4wBVUXny9F0zVBNqIAAQVSMjbpbV00UqYD3ZRLFtea8LybC4tJ47RtnExO/9RP/+tWPvP7upeN1MVkoR+OszHNVIbIiimisdSKqZQDPFfWnBECoREBkjEXj0EYmiqN6wzknoRQOUpaalVp69UFUrffZmfOUxMAQRWlzZjYb94hM1WphmBAaUK0odkSwqgKA1sX93Y1yMo7iJPgiMqY5s7Lb2WBfmjgabOxtfPGZ8Mir4198bwS0MRqGvBgbqEpuAPBl6HS7Shb2Z0b7iEQkQ9X0jYiMVQEbuVoz7bAHaxBVQ5CidEUgBVqaM2vbk6vrUXvWl8WBlaNkXJlPXBSjiUE8cEE2nfaVFQimfBdRPhn1t1frzTn2nn3Zbs2CS32RISIrvPy3X2963NzdW+12AnNZlHnN2VqsjOADixRlISLMcp3FVyQgi8Ya64yNkSIbJS6KklajmcbZqG/adfYeWIFZfQh5mcw1iseeAgFjrLBfOnrrsLMtqqBiXD1kHUBB1Aq5qirKpAoioqLG2L2NC0laF2FmX3NR2lr0PpPAcaO++sS58MJqu91mzyzKRRilNj48h0pGlX0RVGXKkb0y3CVjyFqKIiATzc4kKwtxuzW/sgCTYa/TiY8uFYMhgEJgLTzVU9cb9B8/Y5tNCZzUmzMLh3c3LkcuIqLIOMn3jCFEtgYdYTU2pX3SVFyUdLeulNnIxbXAgUM5M3+wVCyLDAiLvLz05184MjPvQwghEENnMoruOw7MaVrnyVDBMLOqKqgAKFSQdUjGkKkfWWrdd1vj9qOzNx++ab519flzbAkPtcNu11gHKpwV8Xyr+PwTPMpsFJX56NDNJ7PxIB/1jTGJq9V0In5syUQGUYWZLRJWs/iKmUNjfJHtXHsxqc0G75lDq1aPW0vFZCAhxK3Gxc99U89cWVhY8HmBhOPeMNx1MDo0C8FZDuozJcshTA83IiRCQzaJ0xMHF99+6sCp29pLc/fcdXx08cKLzz3XeM0tk2KiWYmGNCg2arS+0/27J0yjpiJE9tCJV6+dPxPFiYocrDvMNxE1MRoBH52Njh9IQhD3yqgdUFVNlOxee94gGuMCBxA/t3hMyEooAJAFznzik0txE8gEZgNmtyjq739QitzYRPt7KN7EqShWzSwAmCSyrVq0OGOjZNnatx9b1mfPff4zn3ELM3jbcnZpnWKHIgCa1JPRZx7zk4JcVOaTgydOZuNhZ2vVuqjh6LZ61h3sNhOXavmaQ8lf/fabvvyrt772cDQq5HpKAAAxNiqyYW/ncpS2gy+LsqhFNpk/UmRDZXaN2tqTL6z/yaMrh4/kk1wRuQz95Xr7fQ+E/hgYpLNlQxHX6yapo4vJOXTWWpfkcmBYnBwXL/zl3/7R7/1Blg3jmuRXNkS8IgFD1Kzrs+fH5y6aWqosxtjjt9976dknXBQVPjyw5Px4Z1SG2YQOufKXf/aBI+1h3fiPv38pVn8dA9MxvnHRzpVnVRTJqKiEYmbuoEQtXwxVNJmZPf8Hn5KnLrQPHCiyzKWxL/zw1sXmu+8DH4puP1u/jLsbNS5atXRmdubA7OxSu33Ae/7W6T/7td/649//g1CMGu2kOfM62j2caEohSK1mesPxl75JUURkynx07PZTg+7uoLOJNpqN8LZmeGKt10yczcfve+cdD37fyq/95pmf/t31h+5u/Ohrm3j45tdeh0EVTeW43165s7lwvMj2kAjRDAvtXj2duBhNFPJJ1I5O/Nef6zgoByNVGF9e571u2s3Dkxeyi6vKnDTqtWY7TmtEJN6Pu7vd3R0Pmp44GCZ9E5bnX/NDy3CJX/6/V70Z33Gnf/I53u1RWucQklrj5P3vuHDmqwgQBF63GFGx+/i1zkLNHYrlU3/0nrULq196vBsAbjoQP3RLQq9Yf9qliYmS/taFcjJCikWUg68ntr54iy8z4WCSJNsdX/n4HyYlq3PsOV6Zx0Zjtxjlp44k77o/etWxzMHe3ubayxcunz93dfVSh0J0762td95fLNeyWpwlkV769INzT8cJ1PLx7Okz3O2LdQCi4g/ffM/qpXPBl4pYszjOim+sdVpJNBiV73jw2ELZ++X/fq3Wqs/E8Oufn1iDeOjE/XCjIEdEVX05cens3KF7RMeqoMJgG529NemtUVQHwrLTiW9bmP2FH/XGhNEk+DBZ3ZycewmyPEoTS8YKgA+qqpENzOV4zL2B5oWA2OF4ubdpI7OyvACqnX6eBdzaK0rvD990klxt69qFJK2J6lzshnurhXiDZrHpvvALdz7+9OY/+7T8+BtntRj+4dP4W+9O7b6+ZuqE6pd1aTHa6W9faiwcVc0VEMvhzPyRvoTQ3yRXc7Oz5YWd7n/6o9pPf4ibNfA+Wpqn2JXXtosra9l4QoigAiLIIkEAACOHceRYgKgzGSaTsd3rryzMzjRjGOdHDtheOWujxtbaSy6KmYOz6XA0GBWTNElHuf/xNyyX/fGvPDrJQztnQaVQ6n/+h8nUA9cvFkZFUAihDGXWXD6ZttvAQUQJkNO53vrzMto1UR0IfK8nbZP+5Hvo1uM6mnBRSl5ybxB2uzKcaFbqcKSiaBD3hQyAKkS4vhW/dCmJcK6ZLs43AXR9s7ubNT1ECIKAZCJQKAaXLVlAigj+8kcPrszFj10zAW1sRFhKNar6HRu4rkdAQBEO5USEWgdPprWUOagIAkJzebR1vuisoaspQhj1FcrkAw/T214LBetgqKplUUDuNS/Dxp7mBRKCAoqCsxATn385PPUc+lCvuzSm5bm6Kj5/uSemHiV1RAOEhHE5vEbqjYkQsWT80G3mg3emjdRGFquJQUX8TjfwXaooVQVhVvX5EE2ttXRHnEQqMqXE2geHO1ezzfMYJWQMl7nv7ZlTJ9KPPKJL87K1x1mOZAAgbHZkkoNnZdVmYgLDN05nz56v6nmVshZrmrj+UMSkziVIhMahqYfRBvDI2kRVK3VU6X0UMhAGxOvFKCDgwZvu+85jFBBRRFBAVFi8zwdk263F2+IkkooyF3azR8tJd3jtOQEEa1SC73WgbtIPvy1+98MhL8uL61bV7/T8OId2I5lpyAsvTT77lbDZhTQ2ZIVZfB6n9RC4kkYRWUQyUTPkXck7ZGNEJDRElggJQQBYgqog3CAuWzl+777Ib/8ggv2RkKpI4FCW+Zhcq7F4S62WMDOzV+Ha/HElu3vxiZD3MaoBkmSTsrcb3XV45mM/aB549ejKenZpI16aMes7xaf+PvvW84xkohjB+DI31i4dPOF9GPX2REPVmlvXlHIQ8g6ZSBFRwRpLVCkN0RBVKolqRDZd6srxU6qK1aBr3w+ICNU8SIMosw8+H6qpNRZuqdcbIpUkp3C1A7Z1cLz1wmj7oqIj50RK3+uqz9pvvc994M1F6fXxZ4af/Vo5mthGw7q40m3NLR6cWTzW290c9fcMGQVlETIN8R0pOoRxVfIbRAQCNFAJCBCrteMrDRPgweP3VaPiqqIjoOsDTQCQavAkXjyX5VAxSmdvajZnkZSFNZRArnbgJvZZ99rZIusbFyuRcCG9voaCIXAIVG+YKBJmn2f1RvvILa9G49Yvv1jkE3IxKCNZwJofrGvoGRMj2unwxVgCVAAkRKLrh00V/VPoVh6oggj3ZY3XwVCNQ1iCCjP7UEyEwTYPteaWrENhYWbhMm4uxI3FrLc12rnofQHGkrXAPvhclSGEopzEcbpy9M72/MGdzSs7G1eMtYaIRdCmCCYM1yUMACNAYwCQDKABQ1OlJxIAEO6rAfeDXlVx+fgp3Ndior6ysxvPVhFmZZUggbnMfMgxWWjMHqqliVQyPV8qYn3uoEvq487acPtqGXJjLfuQTwZR7I7fes/ykdt2t9YvXzhTllkUpQAMaJTq7HMer6EGpEiq0AAkcopIleERCOm6ZPVGJ6gqLh+7d/rVd4pmb1CngYiIMGtQYQnMoWA/UapFrcO1ZssZAlEvrKGwLqnNrBjrxt2NUW/dINx8x93LR27dWL9y6flnhoOOczERqjDYFG3Nj7bCaJuMJXKKgIQIWAU9ABDR/hqQplo/vNH8AIArR++F77xuTAjXPyuoCKsKVzqx4MVPWBXjhXprMa2lCiIiEFjEmziuNZfipHbs+NFiMnj2W1/udjatS6y1oILkwNSYfRivqp8gRlPWCBHREJqpBHO/vUYg3PdAla+qq5Jm4vLheyp83GjyGxPzd/45HZpKCBy8hoI5F0qi+nKtMWcdIaqocggaPBLlk142Hrk4cc6psAKCrasiZzuc7QIAmWRKk4OpOEKkSjY5haywIhLdgODv8oAVVfrHVOSqopWkfTrqrIBOSGAU0QEiMiKQwZD5wcuDvBuli1Fac85YIrYRKBNRrdGc6lltjTDyWSdMtkBKMhGC21+QQaDqoKzeI6rTkEe63vf+/xEOlXZaRL5rixXx+4pydl+8rgAEpKgoRBYUdCoBF5EwzPuDYtKKa0txmhpTKW+NaAmmhpRy3isnVzRkiAZNQmgqoR+hrSKkwitUA3jdlw5PJaKv2Pe7YuT/Aen1zaoaQRMjAAAAAElFTkSuQmCC"

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{background:#eef2f7;font-family:"Noto Sans","DejaVu Sans",Arial,sans-serif;color:#0f172a;width:1000px}
.mono{font-family:"DejaVu Sans Mono",monospace;font-size:11.5px;color:#475569}
.v{font-weight:800;font-size:11px;letter-spacing:.4px}
.vpass{color:#15803d}.vfail{color:#b91c1c}.vnotrun{color:#b45309}.vna{color:#94a3b8}
.sev{display:inline-block;border-radius:6px;padding:3px 8px;font-size:10px;font-weight:800;letter-spacing:.3px}
.s-critical{background:#fee2e2;color:#991b1b}.s-high{background:#ffedd5;color:#9a3412}
.s-medium{background:#fef9c3;color:#854d0e}.s-low{background:#e2e8f0;color:#475569}
table{width:100%;border-collapse:collapse;font-size:12.5px}
th{text-align:left;font-size:10px;text-transform:uppercase;letter-spacing:.8px;color:#64748b;font-weight:800;padding:0 10px 7px;border-bottom:1px solid #e2e8f0}
td{padding:10px;border-bottom:1px solid #f1f5f9;vertical-align:top}
tr.grp td{background:#f8fafc;font-size:10.5px;font-weight:800;letter-spacing:.8px;color:#475569;text-transform:uppercase;padding:7px 10px}
.h-row{display:none}.h-panel{display:none}
.fbtn{all:unset;cursor:pointer;display:inline;font:inherit;color:inherit}
.fbtn:hover{text-decoration:underline;text-underline-offset:3px}
.fbtn:focus-visible{outline:2px solid #2563eb;outline-offset:3px}
.caret{display:inline-block;margin-left:7px;color:#94a3b8;font-size:10px}
.fbtn[aria-expanded="true"] .caret{transform:rotate(180deg)}
.detail td{background:#f8fafc;border-bottom:1px solid #e2e8f0;padding:0}
.dgrid{display:grid;grid-template-columns:1fr 1fr;gap:10px 26px;padding:14px 16px;font-size:12px}
.dgrid b{display:block;font-size:9.5px;text-transform:uppercase;letter-spacing:.8px;color:#64748b;margin-bottom:3px}
.dgrid span{color:#334155;line-height:1.5}
h2{font-size:11px;text-transform:uppercase;letter-spacing:1.1px;color:#64748b;font-weight:800;margin:26px 0 10px}
.panelhead{display:flex;align-items:baseline;gap:10px;margin:6px 0 8px}
.panelhead .t{font-size:12.5px;font-weight:800}
.panelhead .hint{font-size:11px;color:#94a3b8}
.page{background:#fff}
.band{height:6px;background:linear-gradient(90deg,#f59e0b,#fbbf24)}
.head{padding:30px 44px 22px;display:flex;align-items:center;gap:16px;border-bottom:1px solid #eef2f7}
.mark{width:46px;height:46px;border-radius:13px;overflow:hidden;background:#0b1220}
.mark img{width:46px;height:46px;display:block}
h1{font-size:21px;font-weight:800;letter-spacing:-.3px}
.sub{font-size:12.5px;color:#64748b;margin-top:3px}
.body{padding:24px 44px 32px}
.hero{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:30px;align-items:center;padding:24px 0 20px;border-bottom:1px solid #eef2f7;margin-bottom:18px}
.pct{font-size:64px;line-height:.95;font-weight:800;letter-spacing:-3px;color:#0b1220}
.pct small{font-size:22px;color:#64748b;margin-left:2px}
.pctlabel{font-size:10.5px;text-transform:uppercase;letter-spacing:1px;color:#64748b;font-weight:800;margin-top:8px}
.formula{font-size:11.5px;color:#475569;line-height:1.55;margin-top:10px;max-width:540px}
.formula code{font-family:"DejaVu Sans Mono",monospace;font-size:11px;background:#f1f5f9;padding:1px 5px;border-radius:4px}
.substats{display:flex;gap:26px}
.substats div b{display:block;font-size:22px;font-weight:800;letter-spacing:-.8px}
.substats div span{display:block;font-size:9.5px;text-transform:uppercase;letter-spacing:.8px;color:#64748b;font-weight:800;margin-top:4px;white-space:nowrap}
.verdictbig{background:#fff7ed;border:1.5px solid #fdba74;color:#9a3412;border-radius:12px;padding:12px 20px;font-weight:800;font-size:17px;letter-spacing:.8px}
.verdictbig .why{display:block;font-size:9.5px;letter-spacing:.6px;color:#b45309;font-weight:700;margin-top:2px}
.verdictbig.ok{background:#ecfdf5;border-color:#6ee7b7;color:#065f46}
.verdictbig.ok .why{color:#047857}
.nums{display:grid;grid-template-columns:repeat(5,1fr) auto;gap:10px;margin:18px 0 0}
.num{all:unset;cursor:pointer;border:1px solid #e2e8f0;border-radius:12px;padding:12px 14px;background:#f8fafc;display:block}
.num:hover{border-color:#cbd5e1;background:#fff}
.num.on{border-color:#0b1220;background:#fff;box-shadow:0 0 0 2px #0b1220 inset}
.num b{display:block;font-size:26px;line-height:1;letter-spacing:-1px}
.num span{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.7px;color:#64748b;margin-top:6px;font-weight:800}
.num.ok b{color:#15803d}.num.bad b{color:#b91c1c}.num.warn b{color:#b45309}.num.crit b{color:#7f1d1d}.num.na b{color:#64748b}
.score{border:1px dashed #cbd5e1;border-radius:12px;padding:12px 16px;display:flex;flex-direction:column;justify-content:center}
.score b{font-size:22px;line-height:1;letter-spacing:-.6px}
.score span{font-size:10px;text-transform:uppercase;letter-spacing:.7px;color:#64748b;margin-top:6px;font-weight:800}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
.card{border:1px solid #e2e8f0;border-radius:12px;padding:13px 15px}
.card .k{font-size:10px;text-transform:uppercase;letter-spacing:.8px;color:#64748b;font-weight:800;margin-bottom:7px}
.card .ev{font-family:"DejaVu Sans Mono",monospace;font-size:12px;line-height:1.7;color:#1e293b}
.card .ev div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.reason{display:flex;gap:12px;align-items:flex-start;background:#fffbeb;border-left:4px solid #f59e0b;border-radius:0 10px 10px 0;padding:13px 16px;font-size:13px;line-height:1.5;margin-bottom:18px}
.reason b{white-space:nowrap}
.foot{margin-top:22px;padding-top:16px;border-top:1px solid #e2e8f0;display:flex;justify-content:space-between;align-items:center;font-size:11.5px;color:#94a3b8}
.next{background:#0b1220;color:#e2e8f0;border-radius:9px;padding:9px 13px;font-size:12px}
.backbar{position:sticky;top:0;z-index:30;background:#0b1220;color:#fff;display:flex;align-items:center;gap:14px;padding:9px 16px;font-size:12.5px}
.backbar[hidden]{display:none}
.backbtn{background:transparent;color:#fff;border:1.5px solid rgba(255,255,255,.35);border-radius:999px;padding:6px 14px;font:inherit;font-size:12.5px;font-weight:700;cursor:pointer}
.backbtn:hover{background:rgba(255,255,255,.12)}
.backlabel{color:#cbd5e1}
@media print{
  @page{size:A4;margin:10mm}
  body{width:auto;background:#fff}
  .h-row{display:table-row !important}
  .h-panel{display:block !important}
  .backbar{display:none !important}
  tr{break-inside:avoid}
}

"""


JS = """
(function(){
  var panel=document.getElementById('items-panel'), body=document.getElementById('items-body'),
      title=document.getElementById('items-title'), nums=document.querySelectorAll('.num'), open=null,
      back=document.getElementById('backbtn'), bar=document.getElementById('backbar'),
      label=document.getElementById('backlabel'), lastFocus=null;
  function anyDetail(){return !!document.querySelector('.fbtn[aria-expanded="true"]');}
  function syncBack(){var show=!panel.hidden||anyDetail(); bar.hidden=!show;
    if(show){var d=document.querySelector('.fbtn[aria-expanded="true"]');
      label.textContent=!panel.hidden?(title.textContent||''):(d?'Finding detail':'');}}
  function closeAll(){panel.classList.add('h-panel');panel.hidden=true;
    nums.forEach(function(b){b.setAttribute('aria-expanded','false');b.classList.remove('on');});open=null;syncBack();}
  function closeEverything(){var f=lastFocus;closeAll();
    document.querySelectorAll('.fbtn[aria-expanded="true"]').forEach(function(b){
      b.setAttribute('aria-expanded','false');var d=document.getElementById(b.getAttribute('aria-controls'));
      if(d)d.classList.add('h-row');});syncBack();if(f&&f.focus)f.focus();}
  function apply(f){var n=0;
    document.querySelectorAll('#items-body tr[data-verdict]').forEach(function(r){
      var hit=f==='all'?true:(f==='critical'?(r.dataset.critical==='1'):r.dataset.verdict===f);
      r.classList.toggle('h-row',!hit);if(hit)n++;});
    document.querySelectorAll('#items-body tr.grp').forEach(function(g){g.classList.toggle('h-row',f!=='all');});
    return n;}
  nums.forEach(function(b){b.addEventListener('click',function(){var f=b.dataset.filter;
    if(open===f){closeAll();return;}
    var n=apply(f);title.textContent=b.dataset.label+' \\u00b7 '+n+' item'+(n===1?'':'s');
    panel.hidden=false;panel.classList.remove('h-panel');
    nums.forEach(function(x){x.setAttribute('aria-expanded','false');x.classList.remove('on');});
    b.setAttribute('aria-expanded','true');b.classList.add('on');open=f;lastFocus=b;syncBack();});});
  document.querySelectorAll('.fbtn').forEach(function(btn){btn.addEventListener('click',function(){
    var d=document.getElementById(btn.getAttribute('aria-controls'));
    var isOpen=btn.getAttribute('aria-expanded')==='true';
    btn.setAttribute('aria-expanded',isOpen?'false':'true');d.classList.toggle('h-row',isOpen);
    lastFocus=btn;syncBack();});});
  back.addEventListener('click',closeEverything);
  document.addEventListener('keydown',function(e){if(e.key==='Escape'){closeEverything();}});
})();
"""


def esc(value):
    return html.escape(str(value), quote=True)


def build_html(report):
    score = report["score"]
    counts = report["counts"]
    critical_open = sum(1 for f in report["findings"] if f["severity"] == "critical")
    crit_notrun = [i for i in report["items"] if i["tier"] == 1 and i["status"] == STATUS_NOTRUN]
    tests_pct = "n/a"
    verdict_cls = "ok" if report["verdict"] == "PASS" else ""
    if counts["fail"]:
        why = "%d failed item(s)." % counts["fail"]
    elif crit_notrun:
        why = "%d critical item(s) not run." % len(crit_notrun)
    else:
        why = "No failed item among the items this scan could check."
    rows_items, tier = [], None
    for item in [i for i in report["items"] if i["status"] in (STATUS_PASS, STATUS_FAIL)]:
        label = {1: "Critical", 2: "Conditional", 3: "Non-critical"}[item["tier"]]
        if label != tier:
            rows_items.append('<tr class="grp"><td colspan="5">%s</td></tr>' % label)
            tier = label
        verdict = item["status"]
        cls = {"PASS": "vpass", "FAIL": "vfail", "NOT RUN": "vnotrun", "N/A": "vna"}[verdict]
        crit = "1" if (item["tier"] == 1 and verdict == "FAIL") else "0"
        rows_items.append(
            '<tr data-verdict="%s" data-critical="%s"><td class="mono">%d</td><td>%s</td><td class="mono">%s</td>'
            '<td><span class="v %s">%s</span></td><td>%s</td></tr>'
            % ({"PASS": "pass", "FAIL": "fail", "NOT RUN": "notrun", "N/A": "na"}[verdict], crit,
               item["n"], esc(item["title"]), "C" if item["tier"] == 2 else "A", cls, verdict, esc(item["evidence"])))
    rows_findings = []
    for idx, f in enumerate(report["findings"], 1):
        fid = "F%d" % idx
        loc = esc(f["file"]) + ((":" + str(f["line"])) if f["line"] else "")
        rows_findings.append(
            '<tr><td class="mono">%s</td><td><span class="sev s-%s">%s</span></td><td class="mono">%d</td>'
            '<td><button class="fbtn" aria-expanded="false" aria-controls="d-%s">%s<span class="caret" aria-hidden="true">&#9662;</span></button></td>'
            '<td class="mono">%s</td><td class="st">open</td></tr>'
            '<tr class="detail h-row" id="d-%s"><td></td><td colspan="5"><div class="dgrid">'
            '<div><b>Location</b><span class="mono">%s</span></div>'
            '<div><b>What</b><span>%s</span></div>'
            '<div><b>Proposed fix</b><span>%s</span></div>'
            '<div><b>Check</b><span class="mono">%s</span></div></div></td></tr>'
            % (fid, f["severity"], f["severity"].upper(), f["item"], fid, esc(f["title"]), loc, fid,
               loc, esc(f["detail"]), esc(f["fix"]), esc(f["check"])))
    not_run = [i for i in report["items"] if i["status"] == "NOT RUN"]
    rows_notrun = "".join(
        '<tr><td class="mono">%d</td><td>%s</td><td>%s</td></tr>' % (i["n"], esc(i["title"]), esc(i["evidence"]))
        for i in not_run[:40]) or '<tr><td colspan="3">Nothing left unverified.</td></tr>'
    skipped = report["skipped"]
    skipped_txt = "; ".join("%s (%s)" % (s["check"], s["reason"]) for s in skipped) or "none"
    project = report["project"]
    crit_txt = ("%s%%" % score["critical_pct"]) if score["critical_pct"] is not None else "n/a"
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>delivery-gate: %(root)s</title>
<style>%(css)s</style></head><body>
<div class="backbar" id="backbar" hidden><button class="backbtn" id="backbtn">&#8592; Back to report</button><span class="backlabel" id="backlabel"></span></div>
<div class="page"><div class="band"></div>
<div class="head">
 <div class="mark"><img alt="" src="%(mark)s"></div>
 <div><h1>Delivery gate: %(name)s</h1><div class="sub">%(type)s project &#183; %(files)d files scanned &#183; %(diff)s &#183; %(langnote)s</div></div>
</div>
<div class="body">
<div class="hero">
 <div>
   <div class="pct">%(pct)s<small>%%</small></div>
   <div class="pctlabel">Delivery score</div>
   <div class="formula">%(wp)s of %(wc)s weight = %(pct)s%%</div>
 </div>
 <div class="substats">
   <div><b>%(crit)s</b><span>Critical only</span></div>
   <div><b>%(cov)s%%</b><span>Coverage</span></div>
 </div>
 <div class="verdictbig %(vcls)s"><span>%(verdict)s</span></div>
</div>
<div class="reason"><b>%(verdict)s</b><div>%(why)s %(checked)d of %(applicable)d checked</div></div>
<div class="nums">
 <button class="num ok" data-filter="pass" data-label="Passed" aria-expanded="false" aria-controls="items-panel"><b>%(npass)d</b><span>Passed</span></button>
 <button class="num bad" data-filter="fail" data-label="Failed" aria-expanded="false" aria-controls="items-panel"><b>%(nfail)d</b><span>Failed</span></button>
 <button class="num crit" data-filter="critical" data-label="Critical open" aria-expanded="false" aria-controls="items-panel"><b>%(critopen)d</b><span>Critical open</span></button>
 <div class="score"><b>%(findings)d</b><span>Findings</span></div>
</div>
<h2>Scan</h2>
<div class="cards">
 <div class="card"><div class="k">Project</div><div class="ev"><div>%(type)s</div><div>%(evidence)s</div><div>%(source)d source files</div></div></div>
 <div class="card"><div class="k">Checks run</div><div class="ev"><div>%(checks)d checks</div><div>%(skippedn)d skipped</div><div>local only</div></div></div>
 <div class="card"><div class="k">Diff scope</div><div class="ev"><div>%(diff)s</div><div>%(difffiles)s</div></div></div>
 <div class="card"><div class="k">Skipped</div><div class="ev"><div>%(skippedtxt)s</div></div></div>
</div>
<h2>Findings</h2>
<table><thead><tr><th style="width:44px">ID</th><th style="width:92px">Severity</th><th style="width:40px">Item</th><th>Finding</th><th style="width:220px">Location</th><th style="width:60px">Status</th></tr></thead>
<tbody>%(findrows)s</tbody></table>
<section id="items-panel" class="h-panel" role="region" aria-label="Filtered items">
 <div class="panelhead"><span class="t" id="items-title">Items</span><span class="hint">click the same number again to close</span></div>
 <table><thead><tr><th style="width:40px">#</th><th>Item</th><th style="width:40px">Type</th><th style="width:80px">Verdict</th><th>Evidence</th></tr></thead>
 <tbody id="items-body">%(itemrows)s</tbody></table>
</section>
<h2>Notes: TODO and FIXME</h2>
<table><thead><tr><th style="width:70px">Kind</th><th style="width:240px">Location</th><th>Text</th></tr></thead><tbody>%(noterows)s</tbody></table>
<div class="foot"><span>delivery-gate %(version)s &#183; mechanical scan only &#183; %(command)s</span><span class="next">%(next)s</span></div>
</div></div>
<script>%(js)s</script></body></html>""" % {
        "mark": MARK_IMG, "root": esc(report["root"]), "name": esc(os.path.basename(report["root"]) or report["root"]),
        "type": esc(project["type"]), "files": report.get("files", 0) if "files" in report else 0,
        "diff": ("diff " + esc(report["diff"])) if report["diff"] else "whole tree",
        "pct": score["delivery"], "wp": score["weight_passed"], "wc": score["weight_checked"],
        "checked": score["checked"], "applicable": score["applicable"], "crit": crit_txt,
        "cov": score["coverage"], "vcls": verdict_cls, "verdict": report["verdict"], "why": esc(why),
        "npass": counts["pass"], "nfail": counts["fail"], "nnotrun": counts["not_run"], "nna": counts["na"],
        "critopen": critical_open, "findings": len(report["findings"]), "evidence": esc(", ".join(project["evidence"]) or "none"),
        "source": report.get("source_files", 0), "checks": len(report["checks_run"]),
        "skippedn": len(skipped), "skippedtxt": esc(skipped_txt),
        "difffiles": ("%d changed file(s)" % report["diff_files"]) if report.get("diff_files") else "not scoped",
        "findrows": "".join(rows_findings) or '<tr><td colspan="6">No findings.</td></tr>',
        "itemrows": "".join(rows_items), "notrunrows": rows_notrun,
        "langnote": esc(report.get("language_note", "")),
        "noterows": "".join('<tr><td class="mono">%s</td><td class="mono">%s:%d</td><td>%s</td></tr>'
                            % (esc(n["text"].split(":")[0]), esc(n["file"]), n["line"], esc(n["text"]))
                            for n in report.get("notes", [])[:15])
                    or '<tr><td colspan="3">None found.</td></tr>',
        "version": VERSION, "command": esc(report["command"]),
        "next": "Fix the failed items, then run the same command again" if counts["fail"] else "Record the human items before delivery",
        "css": CSS, "js": JS,
    }


def ascii_only(text):
    table = {"\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
             "\u00f7": "/", "\u00d7": "x", "\u2026": "...", "\u00b7": "-", "\u2022": "*"}
    out = []
    for ch in str(text):
        if ch in table:
            out.append(table[ch])
        elif ord(ch) < 128:
            out.append(ch)
        else:
            out.append("?")
    return "".join(out)


def pdf_escape(text):
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


class PDF:
    """A very small PDF 1.4 writer: Helvetica text, rules and filled rectangles."""

    WIDTH, HEIGHT = 595, 842
    MARGIN = 48

    def __init__(self):
        self.pages = []
        self.new_page()

    def new_page(self):
        self.pages.append([])

    def text(self, x, y, value, size=10, bold=False, color=(0.06, 0.09, 0.16)):
        value = pdf_escape(ascii_only(value))
        if not value:
            return
        font = "F2" if bold else "F1"
        r, g, b = color
        self.pages[-1].append(
            "BT /%s %.2f Tf %.3f %.3f %.3f rg 1 0 0 1 %.2f %.2f Tm (%s) Tj ET"
            % (font, size, r, g, b, x, y, value))

    def line(self, x1, y1, x2, y2, width=0.5, color=(0.85, 0.88, 0.92)):
        r, g, b = color
        self.pages[-1].append("%.2f w %.3f %.3f %.3f RG %.2f %.2f m %.2f %.2f l S"
                              % (width, r, g, b, x1, y1, x2, y2))

    def rect(self, x, y, w, h, color=(0.96, 0.97, 0.98)):
        r, g, b = color
        self.pages[-1].append("%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (r, g, b, x, y, w, h))

    def width(self, value, size=10, bold=False):
        return len(ascii_only(value)) * size * (0.55 if bold else 0.5)

    def wrap(self, value, max_width, size=10, bold=False):
        words = ascii_only(value).split()
        lines, current = [], ""
        for word in words:
            candidate = (current + " " + word).strip()
            if self.width(candidate, size, bold) <= max_width or not current:
                current = candidate
            else:
                lines.append(current)
                current = word
        if current:
            lines.append(current)
        return lines or [""]

    def build(self):
        objects = []
        page_ids = []
        content_ids = []
        first_page = 5
        for idx in range(len(self.pages)):
            page_ids.append(first_page + idx * 2)
            content_ids.append(first_page + idx * 2 + 1)
        objects.append("<< /Type /Catalog /Pages 2 0 R >>")
        kids = " ".join("%d 0 R" % pid for pid in page_ids)
        objects.append("<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_ids)))
        objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        for idx, commands in enumerate(self.pages):
            stream = "\n".join(commands).encode("latin-1", "replace")
            objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] "
                           "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>"
                           % (self.WIDTH, self.HEIGHT, content_ids[idx]))
            objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for number, body in enumerate(objects, 1):
            offsets.append(len(out))
            out += ("%d 0 obj\n" % number).encode("latin-1")
            out += body if isinstance(body, bytes) else body.encode("latin-1", "replace")
            out += b"\nendobj\n"
        xref = len(out)
        out += ("xref\n0 %d\n" % (len(objects) + 1)).encode("latin-1")
        out += b"0000000000 65535 f \n"
        for offset in offsets[1:]:
            out += ("%010d 00000 n \n" % offset).encode("latin-1")
        out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
                % (len(objects) + 1, xref)).encode("latin-1")
        return bytes(out)


GREEN = (0.08, 0.5, 0.24)
RED = (0.72, 0.11, 0.11)
AMBER = (0.7, 0.36, 0.04)
GREY = (0.42, 0.45, 0.5)
INK = (0.06, 0.09, 0.16)


def build_pdf(report):
    pdf = PDF()
    margin = pdf.MARGIN
    top = pdf.HEIGHT - margin
    y = top

    def ensure(space):
        nonlocal y
        if y - space < margin + 24:
            pdf.new_page()
            y = top

    pdf.text(margin, y, "Delivery gate: " + (os.path.basename(report["root"]) or report["root"]), 18, True, INK)
    y -= 14
    subtitle = "%s project  |  %d files scanned  |  %s" % (
        report["project"]["type"], report.get("files", 0),
        ("diff " + report["diff"]) if report["diff"] else "whole tree")
    pdf.text(margin, y, subtitle, 9, False, GREY)
    y -= 26

    score = report["score"]
    pdf.text(margin, y - 26, "%d%%" % score["delivery"], 40, True, INK)
    pdf.text(margin, y - 40, "DELIVERY SCORE", 8, True, GREY)
    verdict = report["verdict"]
    box_w, box_h = 104, 34
    pdf.rect(pdf.WIDTH - margin - box_w, y - 26, box_w, box_h,
             (1.0, 0.97, 0.93) if verdict != "PASS" else (0.93, 0.99, 0.96))
    pdf.text(pdf.WIDTH - margin - box_w + 18, y - 6, verdict, 15, True, AMBER if verdict != "PASS" else GREEN)
    y -= 56

    crit = ("%d%%" % score["critical_pct"]) if score["critical_pct"] is not None else "n/a"
    pdf.text(margin, y, "critical only %s   |   coverage %d%%   |   %d of %d items checked"
             % (crit, score["coverage"], score["checked"], score["applicable"]), 9, True, INK)
    y -= 14
    pdf.text(margin, y, "%d of %d weight = %d%%" % (score["weight_passed"], score["weight_checked"], score["delivery"]),
             9, False, GREY)
    y -= 16
    pdf.line(margin, y, pdf.WIDTH - margin, y)
    y -= 16

    counts = report["counts"]
    pdf.text(margin, y, "%d passed   %d failed   %d findings"
             % (counts["pass"], counts["fail"], len(report["findings"])), 10, True, INK)
    y -= 22

    def section(title):
        nonlocal y
        ensure(70)
        y -= 8
        pdf.text(margin, y, title, 9, True, GREY)
        y -= 6
        pdf.line(margin, y, pdf.WIDTH - margin, y)
        y -= 14

    section("FINDINGS")
    if not report["findings"]:
        pdf.text(margin, y, "No findings.", 9, False, INK)
        y -= 14
    for idx, f in enumerate(report["findings"][:30], 1):
        ensure(34)
        sev = f["severity"].upper()
        color = {"CRITICAL": RED, "HIGH": (0.6, 0.2, 0.07), "MEDIUM": AMBER, "LOW": GREY}.get(sev, GREY)
        pdf.text(margin, y, "F%d" % idx, 8, True, GREY)
        pdf.text(margin + 26, y, sev, 8, True, color)
        pdf.text(margin + 92, y, "item %d" % f["item"], 8, False, GREY)
        title_lines = pdf.wrap(f["title"], pdf.WIDTH - margin - (margin + 150) - 60, 9, True)
        pdf.text(margin + 150, y, title_lines[0], 9, True, INK)
        y -= 11
        loc = f["file"] + ((":" + str(f["line"])) if f["line"] else "")
        for line in pdf.wrap(loc + "  |  " + f["detail"], pdf.WIDTH - 2 * margin - 20, 8)[:2]:
            pdf.text(margin + 20, y, line, 8, False, GREY)
            y -= 10
        y -= 3
    if len(report["findings"]) > 30:
        pdf.text(margin, y, "... %d more in report.json" % (len(report["findings"]) - 30), 8, False, GREY)
        y -= 12

    ensure(30)
    y -= 6
    pdf.line(margin, y, pdf.WIDTH - margin, y)
    y -= 12
    pdf.text(margin, y, "delivery-gate %s  |  mechanical scan only  |  %s" % (VERSION, report["command"]), 7, False, GREY)
    return pdf.build()


def print_summary(report, paths, pdf_note):
    score = report["score"]
    print("delivery-gate %s" % VERSION)
    print("project : %s (%s)" % (report["project"]["type"], ", ".join(report["project"]["evidence"]) or "no project file"))
    print("path    : %s" % report["root"])
    print("files   : %d scanned, %d source" % (report.get("files", 0), report.get("source_files", 0)))
    if report.get("language_note"):
        print("checks  : %s" % report["language_note"])
    if report.get("notes"):
        print("todos   : %d TODO/FIXME note(s)" % len(report["notes"]))
    if report["diff"]:
        print("diff    : %s, %s changed file(s)" % (report["diff"], report.get("diff_files") or 0))
    print("")
    print("score   : %d%%   verdict: %s" % (score["delivery"], report["verdict"]))
    print("          %d passed / %d checked (weights %d of %d), %d of %d items checked"
          % (report["counts"]["pass"], score["checked"], score["weight_passed"], score["weight_checked"],
             score["checked"], score["applicable"]))
    if score["critical_pct"] is not None:
        print("          critical only: %d%%" % score["critical_pct"])
    if report["findings"]:
        print("")
        print("findings (%d):" % len(report["findings"]))
        for idx, f in enumerate(report["findings"][:20], 1):
            loc = f["file"] + ((":" + str(f["line"])) if f["line"] else "")
            print("  F%-2d %-8s item %-2d %-52s %s" % (idx, f["severity"].upper(), f["item"], f["title"][:52], loc))
        if len(report["findings"]) > 20:
            print("  ... %d more in report.json" % (len(report["findings"]) - 20))
    print("")
    print("not run (%d): items this scan cannot decide, see the report" % report["counts"]["not_run"])
    print("")
    print("written:")
    for label, path in paths:
        print("  %-12s %s" % (label, path))
    if pdf_note:
        print("pdf: %s" % pdf_note)


FORMATS = ("JSON", "HTML", "PDF")


def run_dirs(base, flat=False):
    """Where this run writes its reports, one folder per format.

    scan/JSON/2026-12-12/report.json, scan/HTML/2026-12-12/report.html and
    scan/PDF/2026-12-12/report.pdf by default. The date folder is the run key: a
    second scan on the same day takes the next free key, 2026-12-12_2, in all
    three format folders at once, so one scan never overwrites another.

    With flat=True the three files go straight into base, as before.
    """
    if flat:
        return dict((fmt, base) for fmt in FORMATS)
    day = time.strftime("%Y-%m-%d")
    suffix = 1
    while True:
        key = day if suffix == 1 else "%s_%d" % (day, suffix)
        dirs = dict((fmt, os.path.join(base, fmt, key)) for fmt in FORMATS)
        if not any(os.path.exists(path) for path in dirs.values()):
            return dirs
        suffix += 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog="delivery_gate.py",
                                     description="Local delivery gate. Standard library only, no network.")
    parser.add_argument("--version", action="version", version="delivery-gate " + VERSION)
    sub = parser.add_subparsers(dest="command")
    scan = sub.add_parser("scan", help="scan a project and write report.json and report.html")
    scan.add_argument("path", nargs="?", default=".", help="project root (default: current directory)")
    scan.add_argument("--diff", metavar="REF", help="only review lines changed against this git ref, e.g. main")
    scan.add_argument("--out", metavar="DIR", default="scan",
                      help="base output directory, with a folder per format and a dated run folder inside it")
    scan.add_argument("--no-date", action="store_true",
                      help="write the three files straight into the output directory, without format or date folders")
    scan.add_argument("--fail-under", type=int, metavar="N", help="exit with code 1 if the score is below N")
    scan.add_argument("--build", action="store_true", help="also run the build command when one is available")
    scan.add_argument("--test", action="store_true", help="also run the test command when one is available")
    scan.add_argument("--no-history", action="store_true",
                      help="skip the git history scan")
    scan.add_argument("--pdf", action="store_true", help="write report.pdf (on by default)")
    scan.add_argument("--no-pdf", action="store_true", help="skip report.pdf")
    scan.add_argument("--no-progress", action="store_true", help="do not print the progress line on stderr")
    args = parser.parse_args(argv)

    if args.command != "scan":
        parser.print_help()
        return 2

    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        print("error: not a directory: %s" % root, file=sys.stderr)
        return 2

    if not args.no_progress:
        PROGRESS.begin()

    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    command = " ".join(["delivery-gate", "scan", args.path] + (["--diff", args.diff] if args.diff else []))
    scan_result = run_scan(root, diff_ref=args.diff, do_build=args.build, do_tests=args.test,
                           do_history=not args.no_history,
                           history_cache=os.path.join(out_dir, ".history-cache.json"))
    if scan_result.get("empty_diff"):
        PROGRESS.done()
        print("delivery-gate %s" % VERSION)
        print("no changed files against %s, so there is nothing to review." % args.diff)
        print("run without --diff to scan the whole tree.")
        return 0
    items = build_items(scan_result)
    score = score_items(items)
    report = build_report(scan_result, items, score, command)
    report["files"] = scan_result["files"]
    report["source_files"] = scan_result["source_files"]
    report["diff_files"] = scan_result["diff_files"]

    dirs = run_dirs(out_dir, args.no_date)
    scanned = scan_result["files"]
    PROGRESS.phase("writing reports", *PHASE_REPORTS,
                   files="%s/%s files" % (format(scanned, ","), format(scanned, ",")))
    json_path = os.path.join(dirs["JSON"], "report.json")
    html_path = os.path.join(dirs["HTML"], "report.html")
    pdf_path = os.path.join(dirs["PDF"], "report.pdf")
    for path in (json_path, html_path) + (() if args.no_pdf else (pdf_path,)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(build_html(report))

    paths = [("report.json", json_path), ("report.html", html_path)]
    pdf_note = None
    if not args.no_pdf:
        try:
            with open(pdf_path, "wb") as fh:
                fh.write(build_pdf(report))
            paths.append(("report.pdf", pdf_path))
        except Exception as exc:
            pdf_note = "not written (%s); report.html can still be printed from a browser" % exc

    PROGRESS.done()
    print_summary(report, paths, pdf_note)

    if args.fail_under is not None and score["delivery"] < args.fail_under:
        print("")
        print("FAIL: score %d%% is below --fail-under %d" % (score["delivery"], args.fail_under))
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        PROGRESS.close()
