# Built-in quality scan (path B)

Item 24 has two paths.

- **Path A**: the external scanner (`desloppify`), when it is installed or can be installed.
- **Path B**: this file. Seven checks that run with the shell, `grep`/`rg` and `python3`, inside the repository, with no network and no third-party tool.

**Rule:** if path A is blocked, unavailable, or its install fails, path B is mandatory. It is not `N/A`, and the gate does not pass on "the tool was down". `N/A` is allowed only when both paths are impossible in the environment, and then the report carries the reason and the gate is `HOLD`.

Path B is not as deep as a real scanner. It is specific, repeatable, and it catches the failures that actually reach a human: dead code, copy-paste blocks, unreadable functions, a password in a config file, SQL built by concatenation, an import cycle, a file nobody uses.

Every check has the same three parts: **run**, **look at**, **record**.

## Offline

Every command below runs on the local clone: `git`, `grep`/`rg`, `python3`. Nothing installs a package, contacts a server or uploads code. That is the point of this path: it works on a plane, on a locked-down machine, and on a repository you are not allowed to send anywhere.

## Set up the changed-file list

The review scope is the change, not the repository. Every check below runs against the diff, and an issue that predates the change goes into an out-of-scope note rather than into a verdict (item 2).

```bash
CHANGED=$(git diff --name-only --diff-filter=ACMR HEAD~1 | grep -vE '(^|/)(bin|obj|node_modules|\.git)/')
git diff --stat HEAD~1
printf '%s\n' "$CHANGED"
```

If there is no history to diff against, list the changed files by hand and put that list in the report. The scripts below read `$CHANGED` from the environment, so export it in the same shell:

```bash
export CHANGED
```

## What the scripts assume

- Source extensions: `.cs .py .ts .tsx .js .jsx .java .go .php .rb`.
- `git ls-files` for the file inventory, so generated and ignored folders are skipped.
- `rg` (ripgrep) for text search. If it is not installed, replace `rg -n` with `grep -rn` and drop the `--glob` flags for `--include`.
- `python3` for the three structural checks.

Each check reports hits that involve a changed file. A duplicate that exists only between two untouched files is not this change's problem, though it is worth a note.

---

## 1. Dead code

Unreachable branches, members nobody calls, variables nobody reads.

**Run**

```bash
# compiler and analyzer warnings that mean "this does nothing"
dotnet build -c Release 2>&1 | grep -E "warning (CS0162|CS0164|CS0168|CS0169|CS0219|IDE0051|IDE0052|IDE0059|IDE0060)"

# symbols added by this change that appear exactly once in the repository
git diff -U0 HEAD~1 -- '*.cs' | grep -E '^\+' \
  | grep -oE '\b[A-Za-z_][A-Za-z0-9_]*[[:space:]]*\(' | tr -d ' (' | sort -u \
  | while read -r sym; do
      n=$(rg -o --fixed-strings "$sym" --glob '!**/bin/**' --glob '!**/obj/**' . 2>/dev/null | wc -l)
      [ "$n" -le 1 ] && echo "1 occurrence: $sym"
    done
true
```

**Look at**: a symbol with one occurrence is its own declaration: nothing calls it. Check whether it is an entry point, an interface implementation, a framework callback, a serialization member or part of the public API before calling it dead. A private method with one occurrence is dead.

**Record**: the warning lines, and for each dead symbol: name, file:line, and whether it was removed or kept with a reason.

---

## 2. Near-duplicate code

The same logic written twice without being character-identical: a renamed variable, a reordered block, an added null check. Exact-match tools miss it, and it is what agent-generated code produces most. This compares function bodies by token similarity instead.

**Run**

```bash
python3 - <<'PY'
import re, subprocess, itertools
files = [f for f in subprocess.run(['git','ls-files'], capture_output=True, text=True).stdout.split()
         if f.endswith(('.cs','.py','.ts','.tsx','.js','.jsx','.go','.java'))]
def funcs(path):
    try: lines = open(path, encoding='utf-8', errors='ignore').read().splitlines()
    except OSError: return []
    out, i, depth, prev = [], 0, 0, ''
    while i < len(lines):
        s = lines[i].strip()
        if s == '{' and '(' in prev and not prev.strip().startswith(('if','for','foreach','while','switch','catch','using','lock','try')):
            start, base, d, j = i, depth, depth + 1, i + 1
            while j < len(lines) and d > base:
                d += lines[j].count('{') - lines[j].count('}'); j += 1
            out.append((start + 1, ' '.join(lines[start:j])))
            i, depth, prev = j, d, ''
            continue
        depth += lines[i].count('{') - lines[i].count('}')
        if s: prev = lines[i]
        i += 1
    return out
def toks(t):
    t = re.sub(r'//.*', '', t)
    t = re.sub(r'"[^"]*"', ' LIT ', t); t = re.sub(r"'[^']*'", ' LIT ', t)
    t = re.sub(r'\b\d+(\.\d+)?\b', ' NUM ', t)
    t = re.sub(r'\b[A-Za-z_][A-Za-z0-9_]*\b', ' ID ', t)
    return t.split()
def shingles(t, k=5):
    w = toks(t)
    return {tuple(w[i:i+k]) for i in range(len(w) - k + 1)} if len(w) >= k else set()
allf = [(f, l, b) for f in files for l, b in funcs(f)]
print(f"functions: {len(allf)}")
hits = 0
for (f1, l1, b1), (f2, l2, b2) in itertools.combinations(allf, 2):
    if f1 == f2: continue
    n1, n2 = len(toks(b1)), len(toks(b2))
    if min(n1, n2) / max(n1, n2) < 0.6: continue
    s1, s2 = shingles(b1), shingles(b2)
    if not s1 or not s2: continue
    j = len(s1 & s2) / len(s1 | s2)
    if j >= 0.75: hits += 1; print(f"  {j:.2f}  {f1}:{l1}  ~  {f2}:{l2}")
print(f"near-duplicate pairs: {hits}")
PY
```

**Look at** every pair above 0.75. Two DTOs, two migrations and generated code are not duplication. Copied logic with one variable renamed, or two nested conditions merged into one, is. The threshold is a prompt to look, not a verdict.

**Record**: each pair with its score, both locations, and the decision: extracted to one place, or kept with the reason. A pair that has diverged, where one copy was fixed and the other was not, is a finding even when both are kept.

## 3. Complexity

Long functions and deep nesting, which is where the next bug lives.

**Run**

```bash
python3 - <<'PY'
import sys, os
CTRL = ('if','for','foreach','while','switch','catch','using','lock','try','else')
for path in os.environ.get('CHANGED', '').split():
    if not os.path.exists(path): continue
    lines = open(path, encoding='utf-8', errors='ignore').read().splitlines()
    depth, i, prev = 0, 0, ''
    while i < len(lines):
        line, s = lines[i], lines[i].strip()
        if s == '{' and '(' in prev and not prev.strip().startswith(CTRL):
            start, base, d, mx, j = i, depth, depth + 1, depth + 1, i + 1
            while j < len(lines) and d > base:
                d += lines[j].count('{') - lines[j].count('}')
                mx = max(mx, d); j += 1
            n = j - start
            if n >= 40 or (mx - base) >= 4:
                print(f"{path}:{start+1}-{j}  {n} lines, nesting {mx-base}")
            i, depth, prev = j, d, ''
            continue
        depth += line.count('{') - line.count('}')
        if s: prev = line
        i += 1
PY
```

**Look at**: blocks over 40 lines or nested deeper than 4 levels. Both are review prompts, not automatic failures: a 60-line switch over a fixed enum is fine, a 60-line method with four nested conditionals is not.

**Record**: each hit with file:line range, size and nesting, and the decision: split, left as is with a reason, or scheduled as a follow-up.

---

## 4. Secrets written into the code

The most expensive item on this list, and the cheapest to check.

**Run**

```bash
rg -n -i --hidden \
  --glob '!**/bin/**' --glob '!**/obj/**' --glob '!**/node_modules/**' --glob '!.git/**' \
  -e 'password\s*[=:]' -e 'passwd\s*[=:]' -e 'pwd\s*[=:]' \
  -e 'api[_-]?key' -e 'apikey' -e 'secret' -e 'client[_-]?secret' \
  -e 'token\s*[=:]' -e 'bearer ' -e 'BEGIN [A-Z ]*PRIVATE KEY' \
  -e 'AccountKey=' -e 'SharedAccessKey=' -e 'AKIA[0-9A-Z]{16}' \
  -e 'Server=[^;]+;.*Password=' -e 'mongodb(\+srv)?://[^ ]+:[^ ]+@' \
  . | grep -vE '(example|sample|dummy|placeholder|YOUR_|<[A-Z_]+>)'

# the files secrets usually hide in, if they are tracked
git ls-files | grep -E '(^|/)(\.env|appsettings.*\.json|web\.config|secrets\.json|id_rsa|\.p12|\.pfx)$' || true
```

**Look at**: a hit is a finding when the value is real. Check whether the file is tracked by git: a committed secret is already leaked, and rotating it matters more than deleting the line. A variable reference instead of a literal is a note, not a finding.

**Record**: file:line, the kind of secret, whether it is tracked, and the action: removed and rotated, moved to configuration or user-secrets, or confirmed a placeholder. Never paste the secret into the report; record the location and the kind.

---

## 5. SQL built by string concatenation

**Run**

```bash
rg -n -i \
  -e '"(SELECT|INSERT|UPDATE|DELETE|MERGE)[^"]*"\s*\+' \
  -e 'FromSqlRaw\(\s*\$' -e 'ExecuteSqlRaw\(\s*\$' -e 'ExecuteSqlCommand\(\s*\$' \
  -e 'string\.Format\(\s*".*(SELECT|INSERT|UPDATE|DELETE)' \
  -e 'SqlCommand\(.*\+' -e 'CommandText\s*=.*\+' \
  .
```

**Look at**: interpolation or concatenation into a query is critical when any part comes from input, a route parameter, a header or a query string. Concatenating constants only is a note.

**Record**: file:line, what is concatenated (constant or input), and the fix: parameters, an interpolated `FromSql` with parameters, or a stored procedure.

---

## 6. Import cycles

A cycle means two modules that cannot be understood, tested or changed independently.

**Run**

```bash
python3 - <<'PY'
import re, os, subprocess
files = [f for f in subprocess.run(['git','ls-files'], capture_output=True, text=True).stdout.split()
         if f.endswith(('.cs','.py','.ts','.tsx','.js','.jsx','.go','.java'))]
unit, imports = {}, {}
for f in files:
    try: src = open(f, encoding='utf-8', errors='ignore').read()
    except OSError: continue
    m = re.search(r'^\s*namespace\s+([\w.]+)', src, re.M)
    if m: unit[f] = m.group(1)
    elif f.endswith('.py'): unit[f] = f[:-3].replace('/', '.').lstrip('.')
    else: unit[f] = os.path.splitext(f)[0]
    deps = set()
    for line in src.splitlines():
        m = re.match(r'^\s*using\s+([\w.]+)\s*;', line)
        if m: deps.add(m.group(1)); continue
        m = re.match(r'^\s*(?:from|import)\s+([\w.]+)', line)
        if m: deps.add(m.group(1)); continue
        m = re.search(r'from\s+[\'"](\.{1,2}/[^\'"]+)', line)
        if m:
            p = os.path.normpath(os.path.join(os.path.dirname(f), m.group(1)))
            for ext in ('', '.ts', '.tsx', '.js', '.jsx', '/index.ts', '/index.js'):
                if os.path.exists(p + ext): deps.add('@file:' + p + ext); break
    imports[f] = deps
byunit = {v: k for k, v in unit.items()}
graph = {}
for f, deps in imports.items():
    t = set()
    for d in deps:
        if d.startswith('@file:'):
            g = d[6:]
            if g in unit: t.add(g)
        else:
            for u, g in byunit.items():
                if u == d or u.startswith(d + '.') or d.startswith(u + '.'): t.add(g)
    graph[f] = t
cycles = set()
def dfs(start, node, path):
    for nxt in graph.get(node, ()):
        if nxt == start and len(path) > 1: cycles.add(tuple(sorted(path)))
        elif nxt not in path and len(path) < 8: dfs(start, nxt, path + [nxt])
for f in graph: dfs(f, f, [f])
print(f"cycles: {len(cycles)}")
for c in sorted(cycles):
    print("  " + " <-> ".join(f"{x} [{unit[x]}]" for x in c))
PY

# .NET: project reference graph, where a cycle does not build
for f in $(find . -name '*.csproj' -not -path '*/bin/*' -not -path '*/obj/*'); do
  echo "== $f"; grep -o 'ProjectReference Include="[^"]*"' "$f" | sed 's/.*Include="//;s/"//'
done
```

**Look at**: a project reference cycle does not build, so it shows up as a build failure. The interesting case is a namespace-level cycle inside one assembly: a service that uses a controller that uses the service. The script finds both directions and reports each cycle once.

**Record**: the pair, the direction, and the decision: moved the shared type to a lower layer, inverted the dependency with an interface, or accepted with a reason.

---

## 7. Unused functions and files

**Run**

```bash
# files added by this change that nothing else references
for f in $(git diff --name-only --diff-filter=A HEAD~1); do
  base=$(basename "$f" | sed 's/\.[^.]*$//')
  n=$(rg -l --fixed-strings "$base" --glob "!$f" --glob '!**/bin/**' --glob '!**/obj/**' . 2>/dev/null | wc -l)
  echo "$n $f"
done
```

**Look at**: a new file with zero references is either an entry point (program, test, migration, config, partial, designer) or an orphan. A new file of two lines that duplicates an existing helper is both an orphan and a duplicate.

**Record**: file, reference count, classification (entry point / referenced / orphan), and the action taken.

---

## 8. Secrets in the git history

A secret deleted from the working tree is still in the history, and still valid. A key that was committed and pushed is leaked from that moment; deleting the line does not un-leak it.

**Run**

```bash
# added lines across the whole history, matched against secret shapes
git log -p --all --unified=0 \
  | grep -E '^\+' \
  | grep -iE 'password\s*[=:]|api[_-]?key|secret|token\s*[=:]|BEGIN [A-Z ]*PRIVATE KEY|AccountKey=|AKIA[0-9A-Z]{16}|mongodb(\+srv)?://[^ ]+:[^ ]+@' \
  | grep -vE '(example|sample|dummy|placeholder|YOUR_|<[A-Z_]+>)' \
  | head -50

# a specific string, with the commits that touched it
git log --all -S'<the string>' --oneline

# files that should never have been committed at all
git log --all --diff-filter=A --name-only --pretty=format: \
  | sort -u | grep -E '(^|/)(\.env|appsettings.*\.json|secrets\.json|id_rsa|\.p12|\.pfx)$' || true
```

**Look at**: each hit is a finding if the value was real. The output is capped: if it fills 50 lines, raise the cap and read further rather than stopping at it. For each hit, find the commit and whether it was ever pushed.

**Record**: commit hash, file, kind of secret, whether it is still valid, and the rotation status. Removing it from the current tree is not a resolution; rotation is. State the cost honestly: a full-history scan of a large repository takes minutes, so it runs once per release rather than on every change.

## Recording path B in the report

```
path used: A (desloppify) / B (built-in) / A then B
reason if B: <tool unavailable / install failed / offline>

B results
1 dead code          hits: N   removed: N   kept with reason: N
2 near-duplicates    pairs: N  extracted: N kept with reason: N   diverged: N
3 complexity         hits: N   split: N     accepted: N
4 secrets in files   hits: N   removed+rotated: N   placeholders: N
5 string-built SQL   hits: N   fixed: N     constants-only: N
6 import cycles      cycles: N fixed: N     accepted: N
7 unused files       orphans: N removed: N  entry points: N
8 secrets in history hits: N   rotated: N   already public: N
```

Attach the command output for each check. A count with no output is a claim, not a scan.

## Limits of path B, stated honestly

- It sees text, not semantics. A secret assembled from two strings, or a query built through a helper, will not match.
- The similarity check compares token shingles of function bodies. Two functions that do the same thing through different structure or different helpers are not found.
- The history scan reads every patch in the repository. It is slow on a large repo, and it matches text, so an encoded or split secret is invisible to it.
- The complexity numbers are proxies. They point at code worth reading, not at code that is wrong.
- The cycle check resolves namespaces and relative imports. A dependency through reflection, DI registration or a string name is invisible to it.
- It does not know your architecture, so an accepted cycle needs a human reason.

Say which of these limits applied. A scan that names its blind spots is worth more than a score that pretends to have none.
