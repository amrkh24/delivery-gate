# Repo metadata

## Name

`delivery-gate`

Alternatives if the name is taken: `delivery-gate-skill`, `review-gate`, `ship-gate`.

## Description (the "About" line)

> A pre-delivery review gate for AI coding agents: 40 checks, evidence per item, and a stop condition.

Character count: 100. Limit is 120.

## Topics

```
code-review
ai-agents
ai-coding
agent-skills
code-quality
pull-request
devtools
static-analysis
dotnet
engineering-standards
```

## Suggested extras

- **Website:** none needed. If a page is added later, point it at the checklist.
- **Social preview:** `assets/report-preview.png`, or `assets/logo-512.png` on a light background.
- **Default branch:** `main`.
- **Releases:** tag `v1.0.0` at the first published commit, and keep `version` in the README badge in step with it.
- **Issue labels:** `item-proposal`, `stack-section`, `scan-blind-spot`, `docs`.

## Icon and social preview

`assets/logo-512.png` is the README header mark (96 px on the page). The size set is `assets/logo-{512,128,32,16}.png`, the wordmark-free crop is `assets/logo-mark*.png`, and `assets/icon.ico` carries 16, 24, 32, 48, 64, 128 and 256 for Windows.

The repository social preview is `assets/social-preview-1280x640.png`. GitHub does not read it from the repo: upload it once under Settings, General, Social preview. `assets/favicon.ico` and `assets/favicon-{16,32}.png` are there for a Pages site; a browser asks for `/favicon.ico` at the site root, so that copy goes at the root of the published branch.
