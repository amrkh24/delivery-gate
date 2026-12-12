---
name: delivery-gate
description: "Run a fixed pre-delivery review gate on a code change and produce a report that says, item by item, what was checked and what the evidence was. USE FOR: handing code to a human, opening a pull request, finishing a task that changes code, or any moment an agent is about to say the work is done. DO NOT USE FOR: exploratory reading of unfamiliar code, architecture discussions with no deliverable, or reviewing someone else's repository as research. INVOKES: repository inspection, build and test commands, the configured quality scanner, and writing the gate report."
compatibility: "Any language for the core items; a .NET section covers async, DI, EF Core, ASP.NET Core and Blazor. Suited to application code, class libraries, test projects, build tooling and infrastructure changes."
---

# Delivery Gate

A gate is not a review habit. It is a stop condition: a fixed list, a fixed report, and a rule about what may leave the machine.

The failure this exists to prevent is specific and common. An agent reads its own diff, decides it looks right, writes "done, tested", and hands over code that does not build or does not do what was asked. Everything below exists to make that outcome impossible to reach accidentally.

## Trigger On

- finishing any task that changes code, before the handoff
- before opening a pull request or pushing to a shared branch
- before sending a build, a zip or a link to a human
- when a previous delivery was rejected and the fix is being re-delivered
- when the user says "review it", "check it", "run our reviews", or asks whether something is really done

## Gate Rules

Delivery passes only when all six hold. Anything else is `HOLD`.

1. **The build ran in this session.** Command and output are in the report. A previous session's build is not this build.
2. **The tests ran in this session.** Passed, failed and skipped counts are in the report.
3. **Every item has a verdict and evidence.** No blank cells. No "looks fine".
4. **No open critical finding, and no critical item in `NOT RUN`.**
5. **The quality scan ran, by path A or path B.** Score or per-check counts are in the report.
6. **Every claim was run and read.** No "done", "tested" or "verified" that is not backed by a command whose output is in the report. If the command could not run, the sentence is "not run", not "should be fine".

`HOLD` is a normal, acceptable outcome. It means the report says what is missing instead of the code shipping with a guess inside it.

## The delivery score

Every report opens with one percentage: weight passed ÷ weight applicable × 100.

- critical item: weight 3
- conditional item, in scope: weight 2
- non-critical item: weight 1
- `N/A` with a written reason: leaves the denominator

Show it with the verdict beside it, the formula under it, and two sub-scores: critical only, and the test run.

The score explains the state of the change. The verdict decides delivery. A change can score 86% and still be `HOLD`, and that is the point: one failed or not-run critical item blocks, whatever the percentage. Never let a high score soften a `HOLD`, and never raise a score by marking items `N/A` without a reason.

## Severity and verdicts

Verdicts, one per item: `PASS`, `FAIL`, `NOT RUN`, `N/A`. `N/A` needs a one-line reason.

Severity, from the checklist: `Critical`, `Critical when applicable`, `Non-critical`.

- An open `Critical` finding blocks delivery.
- A `Critical` item in `NOT RUN` blocks delivery.
- A `Critical when applicable` item that does not apply is `N/A` with the reason, not `PASS`.
- Non-critical findings are recorded and may ship, with the note in the report.

**Conditional items.** A `C` item that does not apply gets `N/A` with a written reason: "no Arabic UI", "no notifications in this module". That is a complete, passing answer. It is not a `FAIL`, it is not counted as a gap, and it does not block delivery. An `N/A` without a reason is not a verdict: the item stays open and the gate is `HOLD` until the reason is written. A conditional item that *does* apply is reviewed at its stated severity, like any other.

Evidence has a floor. Accepted: command output, a test name and its result, a measured number, a screenshot, a file:line **together with** a behavioural proof. Not accepted: a file:line on its own, an assertion that something was reviewed, or a restatement of what the code is meant to do.

## Without an agent

`cli/delivery_gate.py` runs the mechanical half of this gate from a terminal, with no agent and no install:

```bash
python3 cli/delivery_gate.py scan . --diff main --fail-under 80 --pdf
```

It writes `report.html` (the interactive report), `report.json` and, where a local browser allows it, `report.pdf`, into one folder per format under the scan date (`scan/HTML/2026-12-12/report.html`, and the same for JSON and PDF), so one scan never overwrites another (`--no-date` for the flat layout). While it runs it keeps one progress line on stderr, with the percent and the files done; the summary stays on stdout. It scans the working tree and, by default, every version of every file in the git history, once each, reporting one line per distinct secret with the number of versions it appears in (`--no-history` skips it, and item 9 then stays `NOT RUN` with that reason). Items it cannot decide are `NOT RUN` with the reason. Use it when you are the one writing the code, and use this skill when an agent is.

## Local by default

Everything here runs on the machine that has the code. No upload, no account, no network. The checklist is reading and running commands locally; the built-in scan is `git`, `grep`/`rg` and `python3` over the clone; the report is a file on disk.

Remote checks are optional and off by default: a hosted scanner, a GitHub repository scan, a CI run. If you use one, say so in the report and say what left the machine and where it went. Never make a remote step the only path to a verdict.

The one step in this skill that needs the network is path A of item 24, the `pip install` of the external scanner. It is optional. Path B needs nothing.

## Workflow

1. **Write the requirements down first.** Turn the request into numbered requirements with acceptance criteria. Without this, item 1 has nothing to measure against and the review drifts into style.
2. **Read the diff before the code.** What changed, and why each file changed. Note anything out of scope.
3. **Build.** Run it. Record the command, exit code, and new warnings. If it cannot run, stop pretending and record `NOT RUN` with the error.
4. **Test.** Run the suite. Record counts and any skipped test by name. A test disabled in this change is a finding.
5. **Work the checklist in order**, tier by tier. Fill each verdict as you go, not at the end from memory. `references/checklist.md` is the full list; `references/dotnet.md` is the stack detail.
6. **Run the quality scan** (item 24). Record the score or the per-check results.
7. **Write findings.** Each one: severity, item, location or reproduction, impact, status.
8. **Fill the report** from `references/report-template.md`, including what was *not* verified.
9. **Decide.** `PASS` or `HOLD`. If `HOLD`, the report is the delivery: it says what is missing and what would clear it.

Do not reorder steps to make the report look better. The build comes before the review because a review of code that does not compile is wasted work, and because "the review passed but it does not build" is the exact sentence that destroys trust in the next delivery.

## The items

Full text, severity and evidence requirements are in `references/checklist.md`. The Arabic original is in `references/checklist.ar.md`.

Ordered by severity: critical first, then conditional, then non-critical, with each subject group kept together inside its tier.

`A` = always-run: reviewed on every change in every project.
`C` = conditional: active only when its stated condition holds, Arabic UI or Arabic text (21, 22), money or decimal quantities (23), notifications or status states (24).

| # | Item | البند | Type |
| ---: | --- | --- | :--: |
| 1 | Requirement coverage | تلبية المتطلبات | A |
| 2 | Diff-scoped review | نطاق المراجعة (السطور المتغيرة) | A |
| 3 | Agent-generated code failure modes | أخطاء الكود المولّد بالذكاء الاصطناعي | A |
| 4 | Logic and edge cases | المنطق والحالات الحدية | A |
| 5 | Input validation | التحقق من المدخلات | A |
| 6 | Authentication and authorization | المصادقة والصلاحيات | A |
| 7 | Data and input protection | حماية البيانات والمدخلات | A |
| 8 | Secrets and sensitive data | الأسرار والبيانات الحساسة | A |
| 9 | Secrets in git history | الأسرار في تاريخ Git | A |
| 10 | Exceptions and user messages | الاستثناءات ورسائل المستخدم | A |
| 11 | Type and interface correctness | صحة الأنواع والواجهات | A |
| 12 | async/await and cancellation | async/await والإلغاء | A |
| 13 | DI service lifetimes | أعمار خدمات DI | A |
| 14 | Dependencies | الاعتماديات | A |
| 15 | Database and migrations | قاعدة البيانات والترحيلات | A |
| 16 | Transaction and concurrency integrity | سلامة العمليات والتزامن | A |
| 17 | Compatibility with consumers and existing data | التوافق مع المستهلكين والبيانات القديمة | A |
| 18 | Integrations and network | التكاملات والشبكة | A |
| 19 | Tests | الاختبارات | A |
| 20 | Build verification | التحقق من البناء | A |
| 21 | Logging and monitoring | Logging والمراقبة | A |
| 22 | Environment settings and deployment | إعدادات البيئات والنشر | A |
| 23 | Near-duplicate code | التكرار القريب | A |
| 24 | Automated quality scan | فحص جودة الكود الآلي | A |
| 25 | UI and Arabic text | الواجهة والنص العربي | C |
| 26 | Accessibility, RTL and i18n | إتاحة الوصول وRTL والتوطين | C |
| 27 | Arabic text processing | معالجة العربية | C |
| 28 | Financial numbers | الأرقام المالية | C |
| 29 | Notifications, cards and states | الإشعارات والبطاقات والحالات | C |
| 30 | Change boundaries | حدود التغيير | A |
| 31 | Consistency with project architecture | التوافق مع بنية المشروع | A |
| 32 | No duplicated implementation | عدم تكرار التنفيذ | A |
| 33 | Resource disposal | التخلص من الموارد | A |
| 34 | Constants and configuration | الثوابت والإعدادات | A |
| 35 | LINQ and collection quality | جودة LINQ والمجموعات | A |
| 36 | .NET best practices | أفضل ممارسات .NET | A |
| 37 | Comments and documentation | التعليقات والتوثيق | A |
| 38 | Database performance | أداء قاعدة البيانات | A |
| 39 | Performance and resources | الأداء والموارد | A |
| 40 | Clean delivery | خلو التسليم من البقايا | A |

## The scan (item 24)

Two paths. At least one always runs.

**Path A, the external scanner, when it is available.** It needs the network once, to install, so it is optional.

```bash
pip install "desloppify[full]"
desloppify scan --path .
desloppify next
```

Record the score, the open findings, and the commit and date it ran against.

**Path B, the built-in scan, always available**

Seven checks with nothing but the shell, `grep`/`rg` and `python3`, run inside the repository: dead code, duplication, complexity, hardcoded secrets, string-built SQL, import cycles, unused functions and files. `references/scan-fallback.md` has the command and the evidence for each.

**The rule.** If path A is blocked, unavailable, or its install fails, path B is mandatory. Not `N/A`. The gate does not pass on "the tool was down". `N/A` is allowed only when both paths are impossible in the environment, with the reason written down, and then the gate is `HOLD`.

Run path A where you can, then path B anyway: they catch different things, and path B is the only one that works offline.

The scan is the last item, not the whole gate. A good score with a broken build is still a `HOLD`.

## .NET

`references/dotnet.md` covers what goes wrong in C#, how to see it, and what evidence to bring back: blocking on async, `async void`, cancelled work reported as success, captured scoped services, `DbContext` shared across tasks, undisposed resources, EF N+1 and client evaluation, migration defaults on populated tables, middleware order, authorization on the row rather than the controller, UI thread violations, `throw ex`, and the security shapes that matter (parameterized SQL, path traversal, secrets, hashing).

For another stack, keep items 11–19 and substitute the equivalent runtime facts. The item stays; the detail changes.

## Deliver

- the filled gate report, as a file the human can read, not a chat message
- the gate verdict first, then the evidence
- findings ranked by severity, each with location and impact
- an explicit list of what was not verified and what would verify it
- the exact commands run, so the human can repeat them

Do not summarise the change before the findings. The reader wants the verdict and the risk, not a tour of the diff.

## Validate

Before the report leaves:

- every item has a verdict, and every `PASS` has evidence beside it
- every `N/A` names the condition that does not hold, in one line
- the build and test output in the report came from this session, at this commit
- no critical item is `NOT RUN`, and no critical finding is open
- the scan block is filled, or the `NOT RUN` reason is there
- the "not verified" section is honest, including the parts that were skipped for time
- nothing in the report claims runtime success that no test or run step shows
- the report does not contradict itself: a `PASS` verdict cannot sit next to a finding that says the item failed
- every "done" or "verified" in the report is a sentence about a command whose output is attached, not about an intention

If any of those fail, the answer is `HOLD`, and the report says which one.

## What this gate is guarding against

These are the real failure modes, in the order they usually appear:

- **"Done, tested"** with no build output anywhere. The single most common false claim.
- **Review by reading.** The diff looks coherent, so the items get `PASS` without a single test being run.
- **Silent scope creep.** Extra refactoring, a renamed folder, a "small cleanup" that breaks something nobody looked at.
- **The optimistic `N/A`.** An item marked not-applicable because it was hard, not because it does not apply.
- **Green tests, broken behaviour.** The suite passes because the new path has no test, or because a test was disabled in the same commit.
- **The clean score.** The scanner is happy and the app does not start.
- **Summary before evidence.** A confident paragraph about what changed, with the risk buried at the end.

A gate is working when it produces `HOLD` sometimes. If it never does, it is a ritual, not a gate.
