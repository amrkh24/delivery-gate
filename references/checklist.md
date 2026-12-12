# Delivery Gate: the checklist

Forty items, ordered by severity: critical first, then conditional, then non-critical. Within each tier the items stay grouped by subject, so the list reads as sections.

| Tier | Items | What a verdict means |
| --- | --- | --- |
| Critical | 1-24 | Reviewed on every change. An open finding, or an item left `NOT RUN`, blocks delivery. |
| Conditional | 25-29 | Active only when the project has the thing the item is about. Otherwise `N/A` with a written reason: never a failure, never a blocker. |
| Non-critical | 30-40 | Reviewed and recorded. May ship with a note. |

A few critical items say "when applicable" (async, dependencies, migrations, consumers, external calls, logging). They stay in tier 1, because when they apply they block. The five conditional items are different: their whole subject is optional for a project.

Each item has the same shape:

- **Severity**: what it is when it applies.
- **Check**: what to look at.
- **Evidence**: what must appear in the report. Evidence is an artifact, not a sentence: command output, a test name and its result, a file:line for location *plus* a behavioural proof, a screenshot, a measured number.

A file:line proves where code lives. It never proves the code works. Behaviour needs a passing test or a repeatable run step with its result.

---

# Tier 1: Critical

## Scope and requirements

### 1. Requirement coverage (Critical)
**Check**: Does the change cover every requirement and acceptance criterion in the request? Name any part that is missing and where it belongs.
**Evidence**: The requirement coverage table, complete: requirement number, implementation location, triggering state, test or run step with its result.

---

### 2. Diff-scoped review (Critical)
**Check**: The review covers the lines this change touches: the diff against the merge base, not the whole repository. Read the surrounding file where a changed line depends on it, but record findings against changed lines. Pre-existing problems found on the way go into a separate out-of-scope list, not into the verdicts. An unbounded review is how the critical items get skipped at the end.
**Evidence**: The diff command and range (`git diff --stat <base>...HEAD`), the changed file list, and the out-of-scope notes kept apart from the verdicts.

### 3. Agent-generated code failure modes (Critical)
**Check**: Read the change as something a model wrote, and check the four shapes that fail most often.
- **A catch-all that swallows.** `catch (Exception) { }`, `except: pass`, `catch {}` with no log, no rethrow and no user-facing result.
- **An invented API.** A method, option, parameter, package or version that does not exist in the installed version. Verify each new call against the package actually restored or the current documentation, never against memory.
- **Success declared over a stub.** A mock, a hardcoded return, a fallback branch, a `TODO` or a disabled feature still on the path the change claims to deliver.
- **Plausible but wrong.** Code that reads well and computes the wrong thing. Trace one real input through it by hand and compare with the expected result.
**Evidence**: For each of the four: the location checked, what was found, and the test or run step showing the real path executes rather than the fallback.

---

## Correctness and security

### 4. Logic and edge cases (Critical)
**Check**: Empty values and `null`, duplicates, ordering, unexpected input. Errors are handled, not silently swallowed.
**Evidence**: Named tests or run steps per edge case, with results.

### 5. Input validation (Critical)
**Check**: Type, length, range and format are validated; field constraints match the database. UI validation alone is not validation.
**Evidence**: The server-side validation location, and a test showing bad input is rejected.

### 6. Authentication and authorization (Critical)
**Check**: Identity and permission are checked on the server; no privilege bypass; no route that exposes another user's data.
**Evidence**: For each new endpoint or action: where the check runs, and a test showing an unauthorized caller is refused.

### 7. Data and input protection (Critical)
**Check**: Parameterized queries instead of string-built SQL. Command, HTML and path injection prevented for the context. File paths kept inside allowed directories.
**Evidence**: The query or validation location, and a test showing the hostile input fails.

### 8. Secrets and sensitive data (Critical)
**Check**: No passwords, keys or connection strings in code or logs. Passwords stored with a dedicated, secure hash. Tokens and personal data not logged without need and controls.
**Evidence**: The scan or grep result over the working tree, and the configuration source the value comes from. Local only: nothing is uploaded to a scanning service. Item 9 covers the same question for the commits, not the files.

### 9. Secrets in git history (Critical)
**Check**: A secret deleted from the working tree is still in the history, and still valid. Search the whole history, not only the current files. A key that was committed and pushed is leaked from that moment; deleting the line does not un-leak it.
**Evidence**: The history scan command and its output, run against the local clone: `git log -p` reads local objects and contacts no remote. For each hit: the commit, the file, the kind of secret, whether it is still valid, and the rotation status. "Removed from the file" is not a resolution; rotation is. Item 8 is the working tree, this is the history, and both are local.

### 10. Exceptions and user-facing messages (Critical)
**Check**: No `throw ex;` where the stack trace must survive; no empty `catch`. The user gets a clear message in the project's language; technical detail stays in a protected log.
**Evidence**: Locations, plus one test or run showing the user message and the matching log entry.

---

The stack-specific reasoning for this section is in `dotnet.md`.

---

---

## .NET, design and implementation

### 11. Type and interface correctness (Critical)
**Check**: Types, signatures, namespaces, overrides, nullability. No compile error visible from reading the code.
**Evidence**: Build output. A code read is not evidence for this item.

### 12. async/await and cancellation (Critical when applicable)
**Check**: No `.Result` or `.Wait()` on async paths. `async void` only for event handlers that need it. `CancellationToken` passed through long operations where the interfaces support it.
**Evidence**: Each async entry point and the cancellation path it exposes; a test where feasible.

### 13. DI service lifetimes (Critical)
**Check**: `Singleton` / `Scoped` / `Transient` chosen correctly; no scoped service captured by a singleton without a correct fix; no `DbContext` shared across concurrent tasks.
**Evidence**: Registration locations and the consumption path that proves the lifetime holds.

### 14. Dependencies (Critical when applicable)
**Check**: No package or external service added without approval. Existence, version compatibility with the project, and effect on size, security and offline operation.
**Evidence**: Package and version with the approval, or an explicit statement that nothing was added.

---

---

## Data and integration

### 15. Database and migrations (Critical when data changes)
**Check**: The migration is reviewed and applies to existing data; seed and lookup data updated where needed.
**Evidence**: The migration name; a run against representative data; and either a rollback that was actually executed or a written repair plan for the rows it touches. "The migration exists" is not evidence.

### 16. Transaction and concurrency integrity (Critical)
**Check**: Changes that must succeed or fail together sit in one transaction. Concurrency, conflicts and repeated requests reviewed wherever users or retries can overlap.
**Evidence**: The transaction boundary, and the concurrency test or run step with its result.

### 17. Compatibility with consumers and existing data (Critical when consumers exist)
**Check**: Effect on existing data, current callers, API contracts and response shapes. Any breaking change documented with a migration plan.
**Evidence**: The consumer list and the compatibility decision for each.

### 18. Integrations and network (Critical when an external dependency exists)
**Check**: Timeouts, retries and failure handling for a new external call. If the project must work offline, the change adds no unintended external connection or dependency.
**Evidence**: Timeout and retry settings, and the offline test result where offline operation is required.

---

---

---

## Tests and operations

### 19. Tests (Critical)
**Check**: Tests added or updated for the change. No test deleted or disabled just to make the build pass. State whether each is unit, integration or regression.
**Evidence**: Test names, type, and results.

### 20. Build verification (Critical)
**Check**: The build ran with the right configuration and SDK where available. Record the command, the result and any new warnings. Never claim a build that did not run.
**Evidence**: Command, exit code, warning count, and the output for any new warning.

### 21. Logging and monitoring (Critical when sensitive data is logged)
**Check**: Enough context to diagnose a failure, with no secrets or sensitive data. No duplicate or excessive logging. Important errors have a handler.
**Evidence**: The log call sites and one sample output line.

### 22. Environment settings and deployment (Critical)
**Check**: `Development` / `Production` differences, the source of configuration and secrets, and the deployment or migration steps. The default must neither leak nor break the app.
**Evidence**: The settings diff and the deployment step list.

---

---

## Code health

### 23. Near-duplicate code (Critical)
**Check**: Duplication that is not character-identical: the same logic with a renamed variable, a reordered block, an added null check. Exact-match tools miss it, and it is what agent-generated code produces most. Compare changed functions against each other and against existing helpers with a similarity measure, not a hash. This is the mechanical counterpart of item 32, which covers the judgement call about reuse.
**Evidence**: The similarity run, the pairs above the threshold with their scores, and for each pair: extracted to one place, or kept with the reason.

### 24. Automated quality scan (Critical)
The last item before the handoff, and the only one that looks at the whole change mechanically. Two paths, and at least one of them always runs.

**Path A, external scanner, when it is available.** It needs the network once, to install, so it is optional.

```bash
pip install "desloppify[full]"
desloppify scan --path .
desloppify next
```

Record the score, the open findings, and the commit and date it ran against. Fix each finding or record why it stands. Do not run it as a formality and do not report a score without the findings.

**Path B, built-in scan, always available**

Seven checks that need nothing but the shell, `grep`/`rg` and `python3`, run inside the repository: dead code, duplication, complexity, hardcoded secrets, string-built SQL, import cycles, unused functions and files. `references/scan-fallback.md` has the command and the evidence to record for each one.

**Rule**: if path A is blocked, unavailable, or its install fails, path B is mandatory. The item is not `N/A`, and the gate does not pass on "the tool was down". `N/A` is allowed only when both paths are impossible in the environment, with the reason written in the report, and then the gate is `HOLD`.

**Check**: Run path A where possible, then path B anyway for the seven items, because they catch different things. Read every finding. Fix it, or write down why it stands.

**Evidence**: Which path ran and why; the commands; the output (the score for A, the per-check counts and hits for B); and the disposition of every finding (fixed / accepted with reason / out of scope with reason). A count with no output is a claim, not a scan.

---

---

---

# Tier 2: Conditional

## Conditional items

### 25. UI and Arabic text (Critical when applicable (conditional))
**Conditional**: active only when the project has an Arabic user interface or Arabic text on screen. Otherwise `N/A` with a written reason; the item does not block delivery.
**Check**: Message clarity, RTL direction, text rendering. Culture, dates and numbers, with the intended calendar and timezone stated.
**Evidence**: A screenshot or run step per screen, showing the date and number format in place.

### 26. Accessibility, RTL and i18n (Critical when it applies)
**Conditional**: active only when the project has a user interface. Otherwise `N/A` with a written reason.
**Check**: Keyboard reachability and focus order for every new control; labels tied to their inputs; contrast; images with alternative text; errors announced, not only shown in red. For RTL: mirrored layout, direction-aware icons, and numbers and punctuation that survive mixed text. For i18n: no concatenated sentences, no user-facing string hardcoded in the view, plural and date formats from the culture rather than from string building.
**Evidence**: For each new screen or control, a keyboard-only run step and a screenshot in the project's RTL locale where one exists; the resource file behind each new label.

### 27. Arabic text processing (Non-critical (conditional))
**Conditional**: active only when the project stores, searches, compares or displays Arabic text. Otherwise `N/A` with a written reason; the item does not block delivery.
**Check**: For Arabic search or comparison: the letter-normalization rules the product requires (أ/إ/آ, ى/ي, ة/ه), and the comparison or collation settings, changed without altering the intended meaning.
**Evidence**: The normalization rule applied, and a test case for each variant.

### 28. Financial numbers (Critical when applicable (conditional))
**Conditional**: active only when the project handles money, or quantities that need decimal precision. Otherwise `N/A` with a written reason; the item does not block delivery.
**Check**: `decimal` for money and for quantities that need decimal precision. Column precision and rounding rules explicit and consistent with the domain.
**Evidence**: Type and precision locations, plus a rounding test.

### 29. Notifications, cards and states (Critical when it affects workflow or permissions (conditional))
**Conditional**: active only when the project has notifications, cards or status badges. Otherwise `N/A` with a written reason; the item does not block delivery.
**Check**: For every notification, card or status badge added or changed: the event or condition that shows it, the recipient or audience, the text displayed, the timing or state, and the repeat or hide behaviour. Test that it appears, that it does not appear when it should not, that the right recipient receives it, and that the text is the expected text.
**Evidence**: The notification table filled in, one row per notification, with its test or run step.

---

---

---

# Tier 3: Non-critical

## Scope

### 30. Change boundaries (Non-critical)
**Check**: Is the edit confined to the requested scope? List the changed files with the reason each one changed, and call out any side edit.
**Evidence**: File list with a one-line reason per file; each out-of-scope edit flagged with whether it was approved.

### 31. Consistency with the project's architecture (Non-critical)
**Check**: Does the code follow the project's own patterns, naming and layout, rather than introducing an unrequested style or layer?
**Evidence**: The nearest existing example the new code follows; any deliberate deviation and why.

### 32. No duplicated implementation (Non-critical)
**Check**: Were existing services and functions reused? Look for accidental duplication (logging the same thing twice, saving twice, two helpers doing one job) and separate it from deliberate duplication.
**Evidence**: The existing member reused for each new need; for a genuine new duplicate, why reuse was not possible.

---

---

---

## .NET design

### 33. Resource disposal (Non-critical)
**Check**: Streams, connections and other `IDisposable` owned by the code are released with `using` or `await using`. Event subscriptions and long-lived resources reviewed.
**Evidence**: Disposal location per resource; the leak path if one remains.

### 34. Constants and configuration (Non-critical)
**Check**: Values that differ by environment, or repeat, move to configuration, constants or enums as fits. Not every constant becomes external configuration.
**Evidence**: Where each moved value now lives.

### 35. LINQ and collection quality (Non-critical)
**Check**: No repeated enumeration of an expensive source. `Any`/`Count` and `First`/`Single` chosen by the meaning required. An empty collection instead of `null` where the function's contract allows it.
**Evidence**: The changed query and the reason for the operator chosen.

### 36. .NET best practices (Non-critical)
**Check**: Project rules and available analyzers. Examples: `Equals` paired with `GetHashCode`; no exceptions for normal control flow; `StringBuilder` only where the build pattern and a measurement justify it.
**Evidence**: Analyzer or build warnings and how each was resolved.

### 37. Comments and documentation (Non-critical)
**Check**: Comments in the project's agreed language (English for technical comments where that is the rule). Comments explain the reason or the decision, not what the code already says.
**Evidence**: A sample of the new comments; confirmation that no commented-out code was left in place of removal.

---

---

---

## Data

### 38. Database performance (Non-critical)
**Check**: N+1 queries, over-fetching through `Include`, filtering or paging pulled into memory without need. `AsNoTracking` on read-only EF Core queries where it fits.
**Evidence**: The query shape before and after, or the measurement.

---

---

## Quality

### 39. Performance and resources (Non-critical)
**Check**: CPU, memory and query cost against expected usage. Measure where a performance risk is real; reading the code is not a measurement.
**Evidence**: The measurement, or an explicit "not measured, low risk because …" with the reasoning.

### 40. Clean delivery (Non-critical)
**Check**: Dead code, comments holding old code, unused usings removed. No secrets, temporary files or incidental changes left in the diff.
**Evidence**: The diff scan result and the final file list.

---

---

## Conditional items by project type

Fill these only where they apply. Where one does not apply, write `N/A` with a one-line reason.

| Area | Extra checks | Applies? / evidence |
| --- | --- | --- |
| Web API | DTOs instead of exposing entities; model validation; correct HTTP status codes; over-posting protection; contract changes documented. | |
| Desktop app | No heavy work on the UI thread; no control touched from a background thread; windows disposed and event handlers detached. | |
| Offline-capable app | Core functions tested with no network; no external API or service relied on without explicit approval. | |
| Multi-user service | Permissions checked on every operation; concurrency; repeated requests; data update integrity. | |
| Financial data | Precision, rounding, currency, conversions, display and storage rules reviewed. | |
| Database changes | Migration reviewed against representative data; rollback or restore plan where required. | |

## Result summary

- **Decision:** accept / accept with notes / needs changes.
- **Critical items not verified (these block delivery):**
- **Issues that block delivery:**
- **Non-blocking notes:**
- **Conditional items marked `N/A`, with the reason for each:**
- **Items not verified and why:**
- **Tests and commands run, with results:**
- **Residual risks and follow-ups:**

## Report-adoption rules

These rules govern the report itself. They are the difference between a review and a reassurance.

1. A code review is not proof that the software runs. State only what was actually inspected.
2. For each functional requirement, complete the requirement coverage table and tie the requirement to its implementation location, its triggering state and a behavioural proof.
3. A line number alone never proves a successful build, test or runtime behaviour.
4. If the build or the tests could not run, say so plainly. When the item is critical, that blocks acceptance of the delivery until it is verified.
5. Every recorded issue carries a short description, its impact, and its location or a reproduction step where possible.
6. Do not refactor outside the requested scope during a review without approval. Record it as a separate proposal.
