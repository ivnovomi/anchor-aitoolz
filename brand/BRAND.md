# ANCHOR: Brand Guide

> v0.1 of the brand. December 2026. The product is in early development (v0.1.0, specification phase). Everything here describes how ANCHOR should look and speak. None of it claims that features exist.

See `preview.html` / `preview.png` for the whole system on one page.

---

## 1. Concept

**An anchor drawn as a graph.**

The symbol is built from the parts of a ship's anchor: the shackle ring, the shank and the curved arms. The ends of the arms are hollow rings, not flukes. With the shackle, that gives three nodes on one connected structure, the visual language of a knowledge graph or a commit graph.

The mark says three things at once:

- **Hold.** It is an anchor. It keeps the project steady while sessions, agents and vendors drift around it.
- **Link.** Every element is connected. The rings are nodes and the strokes are edges: memory, decisions and state, linked rather than piled up.
- **Open.** The nodes are hollow on purpose. The knowledge is plain text that anyone, human or agent, can read into. Nothing is a sealed black box.

The top ring sits at the head of the structure. It stands for the principle that the human is the final authority. The arms hang from it.

The wider visual world is a **nautical chart**: bathymetric contour lines, a graduated chart border (neatline), monospaced coordinates and labels. A chart is a calm, precise, trustworthy instrument, and that is the feeling ANCHOR wants. The look is infrastructure, not pirate kitsch: no rope, no wheels, no gulls.

**Distinctiveness.** The mark was shaped to stay clear of other "Anchor" brands, such as Spotify's former Anchor podcast app and the Anchor Protocol crypto project. It is a monoline anchor whose arm tips are hollow nodes, with no wave, no "A" monogram and no circle badge.

Two caveats. First, a formal lookalike or trademark image search (Google Lens, WIPO Global Brand Database) has **not** been run. Second, a loose resemblance to the USB "trident" symbol (a top circle with branching arms) is possible and should be checked. Have this checked properly before any registration.

## 2. Logo system

All logo files live in `logo/`. In every SVG the wordmark is outlined (converted to paths), so no font dependency ships with the logo.

| Asset | Files |
|---|---|
| Symbol | `logo/svg/anchor-symbol-{dark,light,ink,black,white}.svg` |
| Wordmark | `logo/svg/anchor-wordmark-{dark,light,ink,black,white}.svg` |
| Horizontal lockup (primary) | `logo/svg/anchor-lockup-horizontal-*.svg` |
| Stacked lockup | `logo/svg/anchor-lockup-stacked-*.svg` |
| PNG exports (transparent) | `logo/png/…` lockups at 512/1024/2048 w, stacked at 512/1024 w, symbol at 64–1024, wordmark at 1024 w |
| Favicon | `logo/favicon/favicon.svg`, `favicon-16/32/48.png`, `favicon.ico` (16+32+48), `apple-touch-icon-180.png` |
| App icon | `logo/app-icon/app-icon.svg`, `app-icon-512.png`, `app-icon-1024.png` |

**Variant names**
- `dark`: Signal symbol with a Chart wordmark. For dark grounds (Abyss or Hull). This is the hero version.
- `light`: Bronze symbol with an Ink wordmark. For light grounds (Chart, white).
- `ink`: all Ink. Single-colour, for light grounds.
- `black` / `white`: pure one-colour versions for print, embossing, overlays and partner pages.

**Construction.** The symbol sits on a 64-unit grid with a stroke of 6.5 units:
- shackle ring: Ø 12, centre-line;
- arms: radius 22;
- arm-tip nodes: Ø 10.

The wordmark is Archivo at weight 620 and width 112 %. It is tracked +130/1000, with A–N optically kerned (−28). In the horizontal lockup the cap height is 0.56 × the symbol height, and the gap between symbol and wordmark is 0.34 × the symbol height. The cap height is centred on the symbol's optical middle.

**Favicon hinting.** At 16 px the regular drawing turns to mush. `favicon.svg` is the same construction (ring, shank, arms, two nodes) refitted to a 16 px grid with heavier strokes. Use it only for favicons and other surfaces of 32 px or less.

**Clear space.** Keep a minimum clear space of **1 ring**, the outer diameter of the shackle ring (≈ 0.29 × the symbol height), on all sides. No text, edge or other graphic goes inside it.

**Minimum size**

| Asset | Screen | Print |
|---|---|---|
| Horizontal lockup | 96 px wide | 25 mm |
| Stacked lockup | 64 px wide | — |
| Symbol | 20 px (below that, use the favicon) | — |

**Don'ts**
- Don't recolour the logo outside the five named variants. Don't put the Signal symbol on light grounds; it fails 3:1.
- Don't rebuild the lockup, retype the wordmark in a live font, change the spacing or reorder the elements.
- Don't add a tagline inside the lockup.
- Don't stretch, skew, rotate, outline, bevel, add a glow or drop shadow, or fill with a gradient.
- Don't fill in the hollow nodes, and don't replace them with dots or flukes.
- Don't put the logo in a box or badge. The only exception is the app-icon tile, which is shipped as its own asset.
- Don't place it over busy photography without a dark scrim. Keep contrast at 4.5:1 or better behind the wordmark.
- Don't pair it with other companies' logos in a way that implies partnership or endorsement.

## 3. Colour

| Name | HEX | Role |
|---|---|---|
| **Abyss** | `#07131F` | primary dark ground |
| **Hull** | `#0F2436` | raised surfaces, cards |
| **Current** | `#1B3A54` | rules, borders (decorative only) |
| **Fog** | `#8FA3B6` | muted text and labels on dark |
| **Chart** | `#F3EFE6` | light ground ("chart paper"), text on dark |
| **Ink** | `#0B1A28` | text on light |
| **Signal** | `#E9A23B` | brand accent on dark: symbol, key words, prompts |
| **Bronze** | `#9A5A08` | brand accent on light (Signal's light-ground twin) |
| **Tide** | `#46C2B0` | success / OK states on dark |
| **Tide Deep** | `#0E7266` | success on light |
| **Flare** | `#E5533D` | danger / Guardian L4 alerts, sparingly |
| **Slate** | `#4A5D70` | muted text on light |

**Contrast** (WCAG 2.x ratios, computed). AA requires 4.5:1 for body text, 3:1 for large text (≥ 24 px, or ≥ 18.7 px bold) and 3:1 for non-text UI or graphics.

| Pair | Ratio | Verdict |
|---|---|---|
| Chart on Abyss | 16.31 | AAA |
| Chart on Hull | 13.80 | AAA |
| Ink on Chart | 15.34 | AAA |
| Signal on Abyss | 8.64 | AAA (OK for any text size) |
| Signal on Hull | 7.31 | AAA |
| Tide on Abyss | 8.56 | AAA |
| Fog on Abyss | 7.20 | AAA |
| Fog on Hull | 6.10 | AA |
| Ink on Signal | 8.13 | AAA (dark text on Signal buttons) |
| Slate on Chart | 5.92 | AA |
| White on Bronze | 5.47 | AA |
| Tide Deep on Chart | 5.06 | AA |
| Flare on Abyss | 5.02 | AA |
| Bronze on Chart | 4.77 | AA (body text OK; also clears 3:1 for the symbol) |
| Bronze on Abyss | 3.42 | large text / graphics only |
| Flare on Chart | 3.25 | large text / graphics only; prefer Ink text with a Flare icon |
| **Signal on Chart** | **1.89** | **fails: never use Signal on light grounds; use Bronze** |
| **Fog on Chart** | **2.26** | **fails: use Slate for muted text on light** |
| Current on Abyss | 1.59 | decorative lines only, never for information |

Proportion guide for most layouts:
- about 80 % Abyss or Hull;
- about 15 % Chart or Fog type;
- at most 5 % Signal.

Signal is a lighthouse, not wallpaper.

## 4. Typography

| Face | Use | License |
|---|---|---|
| **Archivo** (variable, wght 100–900, wdth 62–125) | Wordmark (outlined); headlines at 600–640 weight, width 108 %, tracking −0.018 em; body at 400, width 100 % | SIL Open Font License 1.1 |
| **JetBrains Mono** (variable, wght 100–800) | CLI, code, labels, coordinates; uppercase labels tracked +0.14 em | SIL Open Font License 1.1 |

The font files are in `_vendor/fonts/` with their OFL texts. Both faces are free for commercial use, embedding and modification, under the OFL's terms. Don't sell the fonts on their own, and don't use the Reserved Font Names for modified versions.

**Fallbacks**
- Archivo → `system-ui, sans-serif`
- JetBrains Mono → `ui-monospace, monospace`

## 5. Graphic language

- **Bathymetric contours.** Procedurally generated depth lines (`src/assets/contours-*.svg`). Fog at 13 % (minor) and 30 % (major) opacity on dark; Slate on paper.
- **Chart neatline.** A thin double border with alternating graduated ticks, as on a nautical chart. Use it as a frame on posts and banners.
- **The constellation.** The symbol at the hub, with the subsystems as hollow ring nodes: memory, context, guardian, state, recovery, research, graph. Spokes are solid and peer links dashed. Use it to explain the architecture. Don't decorate with random node networks.
- **Terminal.** Dark Hull window, Signal `$` prompt, Tide `✓`, Signal `?` for "unverified". The `?` matters: ANCHOR flags what it cannot prove.
- **Photography.** Dark water textures only, desaturated and toned with Hull (`mix-blend-mode: color`) under an Abyss scrim. No ships, no anchors and no stock "developer at laptop" photos.
- **Icons.** Lucide (ISC) at 2 px stroke, round caps, in Fog or Chart. A few are vendored in `_vendor/lucide/` for future use.

## 6. Voice and tone

ANCHOR sounds like a good **harbour pilot**: calm, specific and never in a hurry. It knows the waters and says exactly what it knows.

- **Precise over hyped.** "Restores decisions from the last snapshot." Not "Never lose anything again!"
- **Honest about limits.** Say "designed to", "aims to" or "in development". Never "guaranteed", "bulletproof" or "100 %". If something can't be verified, say so, as the product will.
- **The human decides.** Address the developer as the authority: "flagged for you", "your call", "your repo".
- **Vendor-neutral.** Name agents as plain text ("Claude Code, Codex and others"). Never use their logos, and never imply endorsement.
- **Nautical, lightly.** One maritime word per piece at most (hold, anchor, drift, chart, heading). No puns stacked on puns. No "ahoy".
- **Short sentences.** Mono labels in UPPERCASE; headlines in sentence case.

Words we like:
- continuity
- hold
- drift
- local
- plain text
- snapshot
- handoff
- verify
- cite

Words we avoid:
- revolutionary
- magic
- seamless
- never forget
- AI-powered (as a boast)
- guarantee

## 7. Taglines

Primary (used across the assets): **"Agents change. The project holds."**

| # | English | Español |
|---|---|---|
| 1 | Agents change. The project holds. | Los agentes cambian. El proyecto se mantiene. |
| 2 | Your project’s memory, anchored. | La memoria de tu proyecto, anclada. |
| 3 | Context that stays put. | Contexto que no se mueve. |
| 4 | Hold your course between sessions. | Mantén el rumbo entre sesiones. |
| 5 | Continuity for AI-assisted projects. Local, plain text, yours. | Continuidad para proyectos con agentes de IA. Local, en texto plano, tuya. |

## 8. Launch copy (ready to paste)

These drafts are honest about status. Replace `<link>` with the real repository URL before posting.

### X / Twitter

```
AI coding agents forget everything between sessions. Context gets compacted, decisions drift, files get overwritten.

I'm building ANCHOR, a local-first continuity layer for projects that work with AI agents:
· memory + decisions in plain text, in your repo
· budgeted context packages with citations
· file protection levels
· snapshots + `anchor recover`

Early days. Spec phase, v0.1.0. Nothing to install yet.
Follow along: <link>
```

Short variant:

```
Agents change. The project holds.
ANCHOR: local-first continuity infrastructure for AI coding agents. Plain text, Git, any vendor.
In development (v0.1.0, spec phase) → <link>
```

### LinkedIn

```
If you work with AI coding agents every day, you know the pattern: a new session starts from zero, a long one gets compacted, and decisions made yesterday quietly disappear.

I've started building ANCHOR, an open-source, local-first "AI Project Continuity Infrastructure" written in Python. The goal is to keep a project's knowledge steady across sessions, agents and time, without a cloud backend and without locking into any single agent vendor.

What it is designed to do:
• Keep memory, decisions and state as plain text, versioned in Git
• Build budgeted context packages for agents, with citations back to sources
• Protect sensitive files with explicit levels (L0–L4)
• Snapshot and recover a project's working state (`anchor recover`)
• Expose all of this to agents through an MCP server

A principle I care about: ANCHOR should never claim a guarantee it can't prove, and the human stays the final authority.

Status, plainly: this is v0.1.0, in the specification phase. There's nothing to install yet. If this is a problem you live with, I'd value your feedback on the design.

Repository: <link>
```

### Reddit (r/LocalLLaMA, r/ChatGPTCoding, r/Python: check each subreddit's self-promotion rules first)

**Title:** I'm designing a local-first "continuity layer" so AI coding agents stop losing project context between sessions. Looking for feedback on the spec

```
Hi all. Upfront: this is early, spec-phase work (v0.1.0). Nothing is shipped and there's nothing to install yet. I'm posting to get feedback before I build too much.

**The problem:** coding agents (Claude Code, Codex, etc.) start each session cold, lose detail when context is compacted, sometimes overwrite work, and drift from earlier decisions.

**The idea, ANCHOR:** a Python tool that runs entirely on your machine and keeps a project's knowledge in plain text inside the repo (so it's diffable and versioned in Git). Planned pieces:

- Memory + decision log, linked as a small knowledge graph
- Context engine: builds a context package for an agent within a token budget, with citations
- Guardian: file protection levels L0–L4
- State tracker + recovery: snapshots and `anchor recover`
- CLI (`anchor context`, `anchor handoff`, `anchor doctor`) and an MCP server (`anchor-mcp`)
- Vendor-agnostic; no cloud backend

**Design rules I'm holding myself to:** it never claims a guarantee it can't prove (unverifiable items get flagged, not hidden), and the human is always the final authority.

What would you want from something like this? What would make you *not* trust it?

Repo / spec: <link>
```

## 9. Files

- **Sources.** The HTML sources for every social asset are in `src/`. They use `src/brand.css` and the vendored fonts.
- **Generator scripts.** Copies are in `src/tools/`. They run with `uv run --with playwright --with fonttools --with numpy --with contourpy …`, driving the installed Microsoft Edge in headless mode. The paths inside are absolute and point at the original working folders, so edit them before re-running.
- **Re-rendering.** Open a source in a browser at its exact viewport size, or use `src/tools/render.py`.
- **Credits.** Attribution for every external asset is in `CREDITS.md`.
