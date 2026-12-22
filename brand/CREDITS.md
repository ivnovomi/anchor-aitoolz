# Credits and licenses

Every external asset used in the ANCHOR brand files is listed here. Everything else is original work made for this project:

- the symbol;
- the lockups;
- the contour backgrounds, generated procedurally by `src/tools/contours.py`;
- the chart frames;
- the layouts.

## Fonts (vendored in `_vendor/fonts/`)

| Asset | Source | License |
|---|---|---|
| Archivo (variable, `Archivo-VF.ttf`) by Omnibus-Type / The Archivo Project Authors | https://github.com/google/fonts/tree/main/ofl/archivo (upstream: https://github.com/Omnibus-Type/Archivo) | SIL Open Font License 1.1; full text in `_vendor/fonts/Archivo-OFL.txt` |
| JetBrains Mono (variable, `JetBrainsMono-VF.ttf`) by The JetBrains Mono Project Authors | https://github.com/google/fonts/tree/main/ofl/jetbrainsmono (upstream: https://github.com/JetBrains/JetBrainsMono) | SIL Open Font License 1.1; full text in `_vendor/fonts/JetBrainsMono-OFL.txt` |

The ANCHOR wordmark is set in Archivo and converted to outlines. The OFL permits this, including in logos.

## Images (vendored in `_vendor/images/`)

| Asset | Source | License |
|---|---|---|
| "Ripples on dark water surface at dusk" by **H&CO** (@hngstrm), file `unsplash-hco-ripples-ET7HhIWd3SQ.jpg` | https://unsplash.com/photos/ripples-on-dark-water-surface-at-dusk-ET7HhIWd3SQ | Unsplash License (https://unsplash.com/license): free for commercial and non-commercial use; attribution appreciated, not required |

The photo is used, desaturated and colour-toned, in `social/story-1080x1920.png` and `social/thumbnail-1280x720.png`.

## Icons (vendored in `_vendor/lucide/`; not used in the current renders, kept for future layouts)

| Asset | Source | License |
|---|---|---|
| Lucide icons v1.95.0: waypoints, brain-circuit, telescope, layers, shield-check, activity, history, puzzle | https://lucide.dev · https://unpkg.com/lucide-static@1.95.0/ | ISC License; full text in `_vendor/lucide/LICENSE.txt` |

## Tooling (not redistributed)

| Tool | Use | License |
|---|---|---|
| Playwright for Python | headless rendering through the installed Microsoft Edge | Apache-2.0 |
| fontTools | outlining the wordmark from Archivo | MIT |
| NumPy, contourpy | generating the bathymetric contour backgrounds | BSD-3-Clause |

## Trademarks

Claude Code, Codex and other product names appear in the copy as plain text only, for description. No third-party logos are used. ANCHOR has no affiliation with Anthropic, OpenAI, GitHub, Spotify or the Anchor Protocol.
