<p align="center"><img src="assets/logo-512.png" width="96" height="96" alt="delivery-gate"></p>

# delivery-gate

A pre-delivery review gate for AI coding agents: 40 checks, evidence for every one, and a rule that blocks the handoff while anything is red or unverified.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-1.0.0-green.svg)](SKILL.md)
[![Dependencies](https://img.shields.io/badge/dependencies-none-lightgrey.svg)](#self-contained)

## The problem

An agent reads its own diff, decides it looks right, writes "done, tested", and hands over code that does not compile. It happens for three reasons, and none of them is laziness:

- **No artifact.** The build never ran, or ran in an earlier session, or ran on a different branch.
- **Review by reading.** The diff looks coherent, so each item gets a pass without a single test being executed.
- **The optimistic "not applicable".** An item is marked out of scope because it was hard, not because it does not apply.

Written instructions do not fix this. A fixed list, a fixed report and a stop condition do.

## What it does

- **A checklist of 40 items**, ordered by severity: 24 critical, 5 conditional, 11 non-critical.
- **One evidence standard**: a file:line shows where code lives, never that it works. Behaviour needs a passing test or a repeatable run step with its result.
- **A report template** where every item gets a verdict and a piece of evidence, and unfilled means `NOT RUN`.
- **A quality scan with two paths**: an optional external scanner, and a built-in one that needs only the shell, `grep`/`rg` and `python3`.
- **A delivery score**: one percentage at the top, weighted by severity (critical 3, conditional in scope 2, non-critical 1), with `N/A` items removed from the denominator.
- **A verdict**: `PASS` or `HOLD`. The score explains the state of the change; the verdict decides delivery. A change can score 86% and still be `HOLD`, because one failed or not-run critical item blocks. `HOLD` is a normal outcome. It means the report says what is missing instead of the code shipping with a guess in it.
- **No claim without a command.** "Done" or "tested" is only allowed next to a command whose output is in the report.

## Install

Copy the folder where your agent loads skills, and keep it in the repo so the gate travels with the code.

```bash
# Claude Code and compatible agents: project skills
mkdir -p .claude/skills
cp -r delivery-gate .claude/skills/
```

For other agents, drop the folder where your agent loads skills, or paste `SKILL.md` into the agent's instruction file and keep `references/` next to the repo's docs.

Then ask for the gate by name before a handoff: "run the delivery gate on this branch". It should come back with a filled report, not a sentence saying the code is fine.

## Running it on Windows or Linux with no install

The two release archives carry their own interpreter, one for Windows and one for Linux; the source zip has neither and uses the Python already on the machine. Copy the archive to the machine and run the launcher from the folder:

```
run.cmd scan C:\work\my-app        Windows
./run.sh scan ~/work/my-app        Linux x86_64
```

Both launchers use a system Python if one is installed and 3.8 or newer, and otherwise the bundled one: `python\` on Windows (the official python.org 3.12 embeddable build, 22 MB) and `python-linux\` on Linux (standalone CPython 3.12, 63 MB). No installer, no admin rights, no network. Each launcher runs `cli\delivery_gate.py` with the arguments you pass and prints exactly what the CLI prints.

If you already have Python, `python cli\delivery_gate.py scan .` works on its own on Windows, Linux or macOS. The bundled folders exist only for the launchers.

## How it works

1. **Requirements first.** The request becomes a numbered list with acceptance criteria, before anything is reviewed.
2. **Build and test in this session.** Command, exit code and counts go in the report. A build from yesterday is not a build.
3. **The checklist in order**, tier by tier. Each verdict is filled as the item is checked, not from memory at the end.
4. **The scan.** Path A where available, path B always.
5. **The report**, including what was not verified.

Delivery passes only when all six hold. Anything else is `HOLD`.

1. the build ran in this session, with its output recorded;
2. the test suite ran in this session, with passed, failed and skipped counts;
3. every item has a verdict and evidence;
4. no open critical finding, and no critical item left `NOT RUN`;
5. the quality scan (item 24) ran by one of its two paths;
6. every claim of "done" or "tested" sits next to the command that produced it.

## The 40 items

| Tier | Items | Groups |
| --- | --- | --- |
| Critical (1–24) | 24 | scope and requirements (3), correctness and security (7), .NET design (4), data and integration (4), tests and operations (4), code health (2) |
| Conditional (25–29) | 5 | Arabic UI and text (2), accessibility and RTL (1), money (1), notifications and states (1) |
| Non-critical (30–40) | 11 | scope (3), .NET design (5), data performance (1), quality (2) |

A conditional item that does not apply is `N/A` with a written reason. That is a complete answer: not a failure, not a gap, not a blocker. The pack fits a project in any language, and switches the Arabic items on only where there is Arabic UI or Arabic text.

`references/checklist.md` has every item with what to check, its severity and the evidence to record. `references/checklist.ar.md` is the same list in Arabic. `references/dotnet.md` covers what actually goes wrong in C#.

## The report

<p align="center"><img src="assets/report-preview.png" width="820" alt="Example delivery gate report"></p>

One design, three formats: `report.html`, `report.pdf` and `report.json`, all written by the same run.

The page opens with the delivery score and the verdict beside it, one line of weight arithmetic under the number, then four coloured counts: passed, failed, critical open and findings. An item the scan could not decide is not listed on the page at all: it stays `NOT RUN` in `report.json` and is never shown as a pass. Under them a row of scan cards (project, checks run, diff scope, skipped), then the findings table sorted strongest first, critical down to low, with severity chips and a status column. Colour marks the counts, the verdict and the severity; the rest is grey and white.

`references/report.html` is a filled example. It is interactive and self-contained: click a number to open the items behind it, click Back or press Escape to return, click a finding to expand its location, impact and proposed fix. Keyboard and mouse both work, there is no external script and no network. Printing expands everything.

`references/report-template.md` is the plain markdown version, for agents that cannot render HTML. All three carry the same rule: a review is not proof that the software runs.

## How the score is calculated

The report shows one percentage and one line of arithmetic under it: `6 of 19 weight = 32%`. The method behind that number lives here, not in the report.

Each item carries a weight by severity:

| Tier | Weight | Items |
| --- | --- | --- |
| Critical | 3 | 1-24 |
| Conditional, in scope | 2 | 25-29 |
| Non-critical | 1 | 30-40 |

- An item marked `N/A` with a written reason leaves the denominator entirely. It is a complete answer, not a gap.
- An item this tool cannot check is `NOT RUN`. It is not counted as passed and not counted as failed, so it does not move the percentage either way.
- Score = weight of passed items ÷ weight of checked items × 100.

Read the percentage next to the coverage line. A scan that checked 7 of 35 applicable items can show 100% and still be `HOLD`, because the items nobody ran include critical ones.

The verdict is separate from the score. `PASS` needs every gate rule to hold: no failed critical item, no critical item left `NOT RUN`, every `N/A` carrying its reason, and the verification commands recorded with their output. Any failed or not-run critical item is `HOLD`, whatever the percentage. A report showing 86% and `HOLD` is doing its job: the number says the change is mostly there, the verdict says it does not ship.

## Without an agent

If you write the code yourself and just want to see where the project stands, run the command line tool. Python 3.8 or newer, standard library only, no install, no network.

```bash
python3 cli/delivery_gate.py scan .
```

It writes three files, one folder per format, each under the date of the scan:

```
scan/
  JSON/2026-12-12/report.json
  HTML/2026-12-12/report.html
  PDF/2026-12-12/report.pdf
```

A second scan on the same day takes the next free key, `2026-12-12_2`, in all three format folders at once, so one scan never overwrites another.

| File | What it is |
| --- | --- |
| `report.html` | The interactive report in the same design: the delivery score, clickable numbers, findings that expand to location and fix, Back or Escape to return. Prints clean on A4 with everything open. |
| `report.json` | The same data, for CI or a script. |
| `report.pdf` | The same report as a PDF, written by the tool itself with no browser. On by default. |

Options:

| Flag | What it does |
| --- | --- |
| `--diff REF` | Review only the lines changed against a git ref, e.g. `--diff main`. |
| `--out DIR` | Base folder for the reports. Default `scan`, with `JSON/`, `HTML/` and `PDF/` folders and a dated run folder inside each. |
| `--no-date` | Write the three files straight into `--out`, with no format or date folders. The layout from before this option existed. |
| `--fail-under N` | Exit with code 1 when the score is below N, for a CI gate. |
| `--build` / `--test` | Also run the project's build or test command when one is available. |
| `--no-history` | Skip the git history scan. Item 9 in the report then says `NOT RUN`, never a pass. |
| `--pdf` | Write `report.pdf`. On by default. |
| `--no-pdf` | Skip `report.pdf`. |
| `--no-progress` | Do not print the progress line on stderr. |

The git history is read once per distinct file version, not once per commit. `git rev-list --objects --all` lists every object reachable from every ref, and one `git cat-file --batch` stream hands each version over to be scanned with the same patterns as the working tree: a line that survives a hundred commits is read once, not a hundred times. Binary files and versions over 1 MB are skipped, and the report says how many of each it skipped. Scanned versions are remembered by object id in `scan/.history-cache.json`, so a second run on the same history only reads what is new. One secret is usually the same secret in every commit that carried it, so the hits are grouped by the value: one finding per distinct secret with the number of versions it appears in, most repeated first, the files it is in, whether it is still in HEAD, and the value redacted. The 20 finding limit counts distinct secrets, not repetitions. The history is the last step of the scan, in the last 5% of the progress line, with a two minute limit: if the limit is reached the report says the history was only partly read, instead of calling it clean.

While it runs it keeps one status line on stderr, so a long scan is not a silent window:

```
scanning...  37%  (412/1,103 files)  checks 4/11: near_duplicate
```

In a console the line updates in place. When stderr goes to a file or a pipe it prints a new line every 5% instead, so a log still shows movement. The percent covers the whole scan, the count covers the pass running now, and the label is the phase: `walking files`, `source scan`, `checks n/m: <check>`, `todos`, `writing reports`. stdout is untouched: the summary is exactly what it was, so a script that reads it keeps working.

What it checks, by project type:

| Check | dotnet | node | python | generic |
| --- | :--: | :--: | :--: | :--: |
| Secrets in files | yes | yes | yes | yes |
| Secrets in the git history | yes | yes | yes | yes |
| Near-duplicate functions | yes | yes | yes | yes |
| Complexity (length, nesting) | yes | yes | yes | yes |
| String-built SQL | yes | yes | yes | yes |
| Empty catch blocks | yes | yes | yes | yes |
| Blocking calls on async paths | yes | | yes | |
| Import cycles | yes | yes | yes | yes |
| Unused files, dead private functions, unused imports | yes | yes | yes | yes |
| Commented-out code, temp files | yes | yes | yes | yes |

The project type comes from the files: `.sln`/`.csproj` for dotnet, `package.json` for node, `pyproject.toml`/`requirements.txt` for python, otherwise generic.

Three rules it follows:

1. **Items that need a human are `NOT RUN` with the reason, never `PASS`.** The tool cannot tell you whether the authorization check is right, so it says so.
2. **The score covers only what was checked.** It is printed with its coverage: `2 passed / 7 checked (weights 6 of 19), 7 of 35 items checked`. The 35 is the applicable count: 40 items minus the 5 conditional ones that came back `N/A`. A 100% score on a 20% coverage is not a clean bill of health, and the report says so.
3. **Nothing leaves the machine.** No network call anywhere in the tool. If a command it wants is missing (a build tool, a browser for the PDF), it says so and carries on.

Exit codes: `0` fine, `1` below `--fail-under`, `2` bad path.

The mechanical checks are heuristics. A module loaded by reflection, a query built through a helper, a secret split across two strings: all invisible to it. That is why the human items stay `NOT RUN` instead of turning into a pass.

## Local by default

Everything runs on the machine that has the code: no upload, no account, no network. The checklist is commands and reading. The built-in scan is `git`, `grep`/`rg` and `python3` over the local clone. The report is a file on disk.

Remote checks are optional and off by default: a hosted scanner, a GitHub repository scan, a CI run. If one is used, the report says what left the machine and where it went. No remote step is ever the only path to a verdict.

The single network-dependent step in the pack is the optional `pip install` of the external scanner in item 24. Path B needs nothing.

## Self-contained

The pack depends on nothing outside the repository: no service, no account, no API key, no network. It works offline. The built-in scan in `references/scan-fallback.md` runs seven checks (dead code, duplication, complexity, secrets in code, string-built SQL, import cycles, unused files) using only `git`, `grep`/`rg` and the Python standard library. The external scanner is an optional extra, never a prerequisite.

## Contributing

Issues and pull requests are welcome. Useful contributions:

- an item that caught a real bug the current 40 would have missed, with the case that proves it;
- a stack section next to `references/dotnet.md` (Java, Go, Python, TypeScript);
- a blind spot in `references/scan-fallback.md` with a command that closes it.

Keep the shape: an item states what to check and what evidence counts. A contribution that adds a rule without a way to verify it will be asked for one.

## License

MIT for the text of this pack. See `LICENSE`. `SOURCES.md` lists every outside source, its license and exactly what was taken from it.
