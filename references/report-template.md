# Delivery gate report

Copy this file, fill every field, and deliver it with the code. An unfilled field is `NOT RUN`, not blank.

Verdicts: `PASS`, `FAIL`, `NOT RUN`, `N/A`. A `PASS` needs evidence next to it. `N/A` needs a one-line reason.

---

## 1. Review information

| Field | Value |
| --- | --- |
| Project / module | |
| Request, ticket or issue | |
| Reviewer | |
| Date | |
| Commit or diff reviewed | |
| Branch | |
| Files in the change | |
| Target framework / stack | |
| SDK or toolchain version | |
| Environment the evidence was produced in | |

## 2. Gate decision

**Verdict:** `PASS` / `HOLD`

**One line on why:**

Gate rule, `PASS` only when all of these hold. Otherwise `HOLD`.

1. The build ran in this session, and the output is recorded here.
2. The test suite ran in this session, and the result is recorded here.
3. Every item below has a verdict and evidence; none is blank.
4. No open critical finding, and no critical item in `NOT RUN`.
5. The quality scan (item 24) ran by one of its two paths, with its score or per-check results recorded.
6. The delivery score is computed and shown, and it does not contradict the verdict.

A `HOLD` is a valid delivery. State what is missing and what would clear it.

## 2b. Delivery score

The number a reader sees first. Fill it before the verdict.

| | |
| --- | --- |
| Delivery score | __ % |
| Weight passed / weight applicable | __ / __ |
| Critical only | __ % |
| Tests (passed / run) | __ % |

Under the percentage, one line and nothing else: `71 of 83 weight = 86%`.

**The verdict decides delivery.** Any failed or `NOT RUN` critical item is `HOLD`, whatever the percentage. The full scoring method is in the repository README, section "How the score is calculated"; it does not appear in the report.

## 3. Requirement coverage

One row per requirement or acceptance criterion from the request. The behavioural proof column needs a test name and result, or a repeatable run step and its result.

| # | Requirement / acceptance criterion | Implementation (file:line) | State that triggers it | Test or run step, and result |
| --- | --- | --- | --- | --- |
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |

## 4. Build and test evidence

**Build**

```
command:
exit code:
warnings (new / total):
output excerpt:
```

**Tests**

```
command:
passed / failed / skipped:
skipped test names, if any:
output excerpt:
```

**Quality scan (item 24)**

Path used: `A` (desloppify) / `B` (built-in) / `A then B`

Reason path B was used, if it was: `<tool unavailable / install failed / offline>`

Path A, if run:

```
pip install "desloppify[full]"
desloppify scan --path .
desloppify next
```

```
score:
open findings:
commit / date scanned:
```

Path B, always run (`references/scan-fallback.md`):

| Check | Hits | Fixed | Kept, with reason |
| --- | ---: | ---: | --- |
| 1. Dead code | | | |
| 2. Duplication | | | |
| 3. Complexity | | | |
| 4. Secrets in code | | | |
| 5. String-built SQL | | | |
| 6. Import cycles | | | |
| 7. Unused functions and files | | | |

Command output for each check is attached, not summarised. A count with no output is a claim, not a scan.

## 5. Item verdicts

| # | Item | Type | Verdict | Evidence or note |
| ---: | --- | :--: | --- | --- |
| 1 | Requirement coverage | A | | |
| 2 | Diff-scoped review | A | | |
| 3 | Agent-generated code failure modes | A | | |
| 4 | Logic and edge cases | A | | |
| 5 | Input validation | A | | |
| 6 | Authentication and authorization | A | | |
| 7 | Data and input protection | A | | |
| 8 | Secrets and sensitive data | A | | |
| 9 | Secrets in git history | A | | |
| 10 | Exceptions and user messages | A | | |
| 11 | Type and interface correctness | A | | |
| 12 | async/await and cancellation | A | | |
| 13 | DI service lifetimes | A | | |
| 14 | Dependencies | A | | |
| 15 | Database and migrations | A | | |
| 16 | Transaction and concurrency integrity | A | | |
| 17 | Compatibility with consumers and existing data | A | | |
| 18 | Integrations and network | A | | |
| 19 | Tests | A | | |
| 20 | Build verification | A | | |
| 21 | Logging and monitoring | A | | |
| 22 | Environment settings and deployment | A | | |
| 23 | Near-duplicate code | A | | |
| 24 | Automated quality scan | A | | |
| 25 | UI and Arabic text | C | | |
| 26 | Accessibility, RTL and i18n | C | | |
| 27 | Arabic text processing | C | | |
| 28 | Financial numbers | C | | |
| 29 | Notifications, cards and states | C | | |
| 30 | Change boundaries | A | | |
| 31 | Consistency with project architecture | A | | |
| 32 | No duplicated implementation | A | | |
| 33 | Resource disposal | A | | |
| 34 | Constants and configuration | A | | |
| 35 | LINQ and collection quality | A | | |
| 36 | .NET best practices | A | | |
| 37 | Comments and documentation | A | | |
| 38 | Database performance | A | | |
| 39 | Performance and resources | A | | |
| 40 | Clean delivery | A | | |

**Reading the table.** `A` items are always-run. `C` items are conditional: when the condition does not hold, the verdict is `N/A` and the note names it in one line. An `N/A` on a conditional item is a complete, passing answer; it is not a gap and it does not block the gate. An `N/A` with no reason leaves the item open and the gate at `HOLD`.

## 6. Notifications and cards

Only for item 29. One row per notification, card or status badge added or changed.

| Event / condition | When it shows | Recipient / audience | Text displayed | State or timing | Test or run step, and result |
| --- | --- | --- | --- | --- | --- |
| | | | | | |

## 7. Findings

Every finding carries all five fields. A finding without a location or a reproduction step is not a finding, it is a worry.

| ID | Severity | Item | Location or reproduction | Impact | Status |
| --- | --- | --- | --- | --- | --- |
| F1 | Critical / High / Medium / Low | | | | fixed / open / accepted |

## 8. Not verified, and residual risk

| What was not verified | Why | What would verify it |
| --- | --- | --- |
| | | |

Residual risk after this change:

## 9. Rules this report follows

1. A code review is not proof that the software runs. Only what was inspected is reported.
2. Every functional requirement is tied to its implementation, its triggering state and a behavioural proof.
3. A line number alone proves no build, no test and no runtime behaviour.
4. A build or test that could not run is stated plainly; when the item is critical, that blocks acceptance.
5. Every issue has a short description, an impact, and a location or reproduction step.
6. No refactoring outside the requested scope during the review without approval; record it as a separate proposal.

## 10. Sign-off

| Question | Answer |
| --- | --- |
| Did the build run here? | yes / no |
| Did the tests run here? | yes / no |
| Is every item verdicted? | yes / no |
| Every `N/A`, including each conditional item, has a written reason? | yes / no |
| Any critical item not run? | yes / no, which |
| Any open critical finding? | yes / no, which |
| Did the quality scan run? | yes / no |
| Delivery score | __ % |
| Verdict | PASS / HOLD |
