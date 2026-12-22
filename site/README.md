# ANCHOR website

A static landing page with no framework and no build step. GitHub Pages serves this folder as it is.

## Preview locally

```sh
python -m http.server 8765 --directory site
# open http://127.0.0.1:8765/  (Spanish: /es/)
```

`404.html` uses absolute `/anchor-aitoolz/…` paths, because GitHub Pages serves it for any missing URL. It only renders fully when the site runs under that prefix.

## Repository owner

The site is set up for `ivnovomi/anchor-aitoolz`, published at `https://ivnovomi.github.io/anchor-aitoolz/`. To change it:

1. Set `repo` in `site/config.js`. The script rewrites GitHub links and install commands at runtime, and fetches the live star count and the latest release.
2. Crawlers don't run JavaScript, so also search and replace `ivnovomi` in `index.html`, `es/index.html`, `robots.txt` and `sitemap.xml`.

If the repository is private or doesn't exist yet, the API returns 404. The page then shows a plain "Star on GitHub" button with no number, and remembers the miss for an hour so it doesn't call the API on every visit. Setting `repo` to `"OWNER/anchor-aitoolz"` turns the API calls off completely.

## Enable GitHub Pages

Go to Settings → Pages → Build and deployment, and set the source to **GitHub Actions**. `.github/workflows/pages.yml` deploys `site/` on every push to `main` that touches `site/**`, and you can also run it by hand from the Actions tab.

## Notes

- The English and Spanish pages share `assets/css/site.css` and `assets/js/main.js`. Edit copy in both `index.html` and `es/index.html`, and keep them in parity.
- The design is light "chart paper": Chart/Ink/Slate from `brand/BRAND.md`, with Bronze as the only accent colour for text and Signal amber only for small decorative dots (Signal fails contrast on light grounds).
- Status labels must stay honest: "Available" only for what ships in the current release, "Landing next" for built-but-unreleased work, "Planned" for the roadmap.
- The fonts are subset WOFF2 builds of the brand's Archivo and JetBrains Mono (OFL). See `CREDITS.md`.
- The CSP allows network calls only to `https://api.github.com`. There are no cookies and no trackers.
- `_screenshots/` holds review captures and is git-ignored.
