// ANCHOR site behaviour. Vanilla JS, no dependencies, no eval, no inline handlers.
(() => {
  "use strict";

  const cfg = window.ANCHOR_CONFIG || { repo: "OWNER/anchor-aitoolz", version: "0.1.0" };
  const lang = (document.documentElement.lang || "en").slice(0, 2);
  const T = {
    en: { copy: "Copy", copied: "Copied", copyFail: "Press Ctrl+C", announce: "Copied to clipboard", stars: "stars on GitHub" },
    es: { copy: "Copiar", copied: "Copiado", copyFail: "Pulsa Ctrl+C", announce: "Copiado al portapapeles", stars: "estrellas en GitHub" },
  }[lang] || {};
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const live = $("#live");
  const say = (msg) => { if (live) { live.textContent = ""; setTimeout(() => { live.textContent = msg; }, 30); } };

  /* ---------- config into the page ---------- */
  const repoIsReal = typeof cfg.repo === "string" && /^[\w.-]+\/[\w.-]+$/.test(cfg.repo) && !cfg.repo.startsWith("OWNER/");
  // Static markup already names a repo (for crawlers and no-JS visitors); config.js wins if it differs.
  if (repoIsReal) {
    const GH = /github\.com\/[\w.-]+\/[\w.-]+/g;
    const to = `github.com/${cfg.repo}`;
    $$("[data-repo]").forEach((el) => {
      if (el.hasAttribute("href")) el.setAttribute("href", el.getAttribute("href").replace(GH, to));
      el.childNodes.forEach((n) => { if (n.nodeType === 3) n.nodeValue = n.nodeValue.replace(GH, to); });
      if (el.dataset.copyText) el.dataset.copyText = el.dataset.copyText.replace(GH, to);
    });
  }
  const setVersion = (v) => $$("[data-version]").forEach((el) => { el.textContent = v; });
  if (cfg.version) setVersion(cfg.version);
  if (cfg.pythonRange) $$("[data-python]").forEach((el) => { el.textContent = cfg.pythonRange; });
  if (cfg.tests) $$("[data-tests]").forEach((el) => { el.textContent = String(cfg.tests); });

  /* ---------- live GitHub data (stars, latest release) ---------- */
  const fmt = new Intl.NumberFormat(lang === "es" ? "es-ES" : "en-US");
  const short = (n) => (n >= 10000 ? (n / 1000).toFixed(n >= 100000 ? 0 : 1).replace(/\.0$/, "") + "k" : fmt.format(n));
  function showStars(n) {
    $$("[data-stars]").forEach((el) => {
      el.hidden = false;
      el.textContent = short(n);
      el.setAttribute("aria-label", `${fmt.format(n)} ${T.stars || "stars"}`);
    });
  }
  async function loadGitHub() {
    if (!repoIsReal || !("fetch" in window)) return;
    const key = `anchor:gh:${cfg.repo}`;
    try {
      const cached = JSON.parse(localStorage.getItem(key) || "null");
      if (cached && Date.now() - cached.t < 3600e3) {
        if (typeof cached.stars === "number") showStars(cached.stars);
        if (cached.version) setVersion(cached.version);
        return;
      }
    } catch (_) { /* storage unavailable: just fetch */ }
    const data = { t: Date.now(), stars: null, version: null };
    const get = (path) => fetch(`https://api.github.com/repos/${cfg.repo}${path}`, {
      headers: { Accept: "application/vnd.github+json" }, credentials: "omit", referrerPolicy: "no-referrer",
    }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    const repo = await get("");
    if (repo && typeof repo.stargazers_count === "number") {
      data.stars = repo.stargazers_count; showStars(data.stars);
      // /releases/latest skips pre-releases, so read the newest release of any kind.
      const rels = await get("/releases?per_page=1");
      const rel = Array.isArray(rels) ? rels[0] : null;
      if (rel && typeof rel.tag_name === "string" && /^v?\d+\.\d+\.\d+/.test(rel.tag_name)) {
        data.version = rel.tag_name.replace(/^v/i, "").slice(0, 20);
        setVersion(data.version);
      }
    }
    // Cache misses too (repo private, rate-limited): at most one call an hour.
    try { localStorage.setItem(key, JSON.stringify(data)); } catch (_) { /* ignore */ }
  }
  loadGitHub();

  /* ---------- copy buttons ---------- */
  const ICON_COPY = '<svg class="i-copy" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>';
  const ICON_CHECK = '<svg class="i-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';
  async function writeClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return true; }
    const ta = document.createElement("textarea");
    ta.value = text; ta.setAttribute("readonly", ""); ta.className = "sr-only";
    document.body.appendChild(ta); ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
    ta.remove();
    return ok;
  }
  $$(".cmd").forEach((block) => {
    const code = $("code", block);
    if (!code || $(".copy", block)) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "copy";
    btn.innerHTML = `${ICON_COPY}${ICON_CHECK}<span>${T.copy || "Copy"}</span>`;
    btn.setAttribute("aria-label", `${T.copy || "Copy"}: ${code.textContent.trim()}`);
    const label = $("span", btn);
    let timer;
    btn.addEventListener("click", async () => {
      const text = (block.dataset.copyText || code.textContent).trim();
      let ok = false;
      try { ok = await writeClipboard(text); } catch (_) { ok = false; }
      clearTimeout(timer);
      if (ok) {
        btn.classList.add("is-copied"); label.textContent = T.copied || "Copied"; say(T.announce || "Copied");
      } else {
        const r = document.createRange(); r.selectNodeContents(code);
        const s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
        label.textContent = T.copyFail || "Ctrl+C";
      }
      timer = setTimeout(() => { btn.classList.remove("is-copied"); label.textContent = T.copy || "Copy"; }, 1800);
    });
    block.appendChild(btn);
  });

  /* ---------- nav: stuck state and mobile menu ---------- */
  const nav = $(".nav"), sentinel = $("#top-sentinel");
  if (nav && sentinel && "IntersectionObserver" in window) {
    new IntersectionObserver(([e]) => nav.classList.toggle("is-stuck", !e.isIntersecting)).observe(sentinel);
  }
  const menuBtn = $(".menu-btn"), menu = $("#nav-menu");
  if (nav && menuBtn && menu) {
    menuBtn.hidden = false;
    const setOpen = (open, { focus = false } = {}) => {
      nav.classList.toggle("is-open", open);
      menuBtn.setAttribute("aria-expanded", String(open));
      if (!open && focus) menuBtn.focus();
    };
    menuBtn.addEventListener("click", () => setOpen(menuBtn.getAttribute("aria-expanded") !== "true"));
    $$("a", menu).forEach((a) => a.addEventListener("click", () => setOpen(false)));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && nav.classList.contains("is-open")) setOpen(false, { focus: true });
    });
    document.addEventListener("click", (e) => { if (nav.classList.contains("is-open") && !nav.contains(e.target)) setOpen(false); });
    window.matchMedia("(min-width: 900px)").addEventListener("change", (m) => { if (m.matches) setOpen(false); });
  }

  /* ---------- reveals ---------- */
  const revealEls = $$("[data-reveal]");
  if ("IntersectionObserver" in window && !reduced.matches) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("is-in"); io.unobserve(e.target); } });
    }, { rootMargin: "0px 0px -6% 0px", threshold: .06 });
    revealEls.forEach((el) => io.observe(el));
  } else {
    revealEls.forEach((el) => el.classList.add("is-in"));
  }
})();
