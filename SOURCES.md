# Sources

Everything this pack used from outside, and what exactly was taken. If you redistribute the pack, keep this file with it.

| # | Source | Link | License | What was taken | What was not taken |
| --- | --- | --- | --- | --- | --- |
| 1 | `managedcode/dotnet-skills`, the `code-review` skill | https://github.com/managedcode/dotnet-skills | MIT | Structure only: the frontmatter fields (`name`, `description` with USE FOR / DO NOT USE FOR / INVOKES, `compatibility`), a trigger section, a numbered workflow, separate Deliver and Validate sections, and references split out from the main file. Its risk-first ordering (critical before style) shaped the severity column here. | No prose, no checklist wording, no code samples. Checked mechanically: no shared sequence of seven consecutive words between this pack and their `SKILL.md`, `references/checklist.md` or `references/patterns.md`. |
| 2 | `desloppify` | https://pypi.org/project/desloppify/ · https://github.com/peteromallet/desloppify | OSNL-0.2 | Its name and the three commands the pack owner specified: `pip install "desloppify[full]"`, `desloppify scan --path .`, `desloppify next`. | No source code, no output, no bundled binary. It is not a dependency: item 24 runs without it through `references/scan-fallback.md`. Its license is source-available, not OSI open source; check it before depending on the tool commercially. |
| 3 | The pack owner's delivery checklist | Private; supplied by its author as `Code_Review_Checklist_DotNet_v34.md` | The author's | The 34 numbered items, their severities and the report rules, translated and restructured into `references/checklist.md`; the Arabic text is preserved verbatim in `references/checklist.ar.md` with his permission. | Nothing removed and nothing renumbered. The pack adds one item (35, the quality scan) and the gate rules around the list. |
| 4 | Standard tools | `git`, `rg`/`grep`, `python3` | Their own | Commands used in `references/scan-fallback.md`. | No third-party libraries; the scripts use only the Python standard library. |

| 5 | CPython, the Windows embeddable build | https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip | PSF-2.0 | The interpreter and standard library in `python/`, unmodified, so `run.cmd` works on a machine with no Python. sha256 of the downloaded archive: `4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3`. Its licence ships with it as `python/LICENSE.txt`. | Nothing added, nothing removed. It is only a fallback: `run.cmd` prefers a system Python, and `cli/delivery_gate.py` never imports anything outside the standard library. |

| 6 | CPython, the Linux x86_64 standalone build | https://github.com/astral-sh/python-build-standalone/releases/download/20261211/cpython-3.12.16%2B20261211-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz | PSF-2.0 | The interpreter and standard library in `python-linux/`, with the test suites, Tk/Tcl, `idlelib`, `ensurepip` and `site-packages` removed so the folder stays small. sha256 of the downloaded archive: `cd332a11067f6b347839bc5f88a350b0bc00437a1e1db7629d66e03a7d4fba56`. Its licence ships with it as `python-linux/LICENSE`. | Nothing else added. It is only a fallback: `run.sh` prefers a system `python3`. |

No other external source was used. Nothing here is copied from a blog post, a book, a course or another skill catalog.

## Provenance of the numbers

- The 34 source items and their severities come from the owner's file, not from this pack.
- The quality scan item and the gate rules around the list come from the owner's instruction of 12 December 2026.
- The gate rules, the evidence standard, the report template and the built-in scan are original to this pack.
