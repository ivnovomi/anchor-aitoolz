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
      el.setAttribute("aria-label", `${fmt.format(n)} ${T.stars || "stars"}`);
      if (reduced.matches || n < 2) { el.textContent = short(n); return; }
      const t0 = performance.now(), dur = 1400;
      const tick = (t) => {
        const p = Math.min(1, (t - t0) / dur);
        const e = 1 - Math.pow(1 - p, 4);
        el.textContent = short(Math.round(n * e));
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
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
      const rel = await get("/releases/latest");
      if (rel && typeof rel.tag_name === "string") {
        data.version = rel.tag_name.replace(/^v/i, "").slice(0, 20);
        setVersion(data.version);
      }
    }
    // Cache misses too (repo private, not created yet, rate-limited): at most one call an hour.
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

  /* ---------- sticky nav state ---------- */
  const nav = $(".nav"), sentinel = $("#top-sentinel");
  if (nav && sentinel && "IntersectionObserver" in window) {
    new IntersectionObserver(([e]) => nav.classList.toggle("is-stuck", !e.isIntersecting)).observe(sentinel);
  }

  /* ---------- reveals ---------- */
  const revealEls = $$("[data-reveal]");
  if ("IntersectionObserver" in window && !reduced.matches) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => { if (e.isIntersecting) { e.target.classList.add("is-in"); io.unobserve(e.target); } });
    }, { rootMargin: "0px 0px -8% 0px", threshold: .08 });
    revealEls.forEach((el) => io.observe(el));
  } else {
    revealEls.forEach((el) => el.classList.add("is-in"));
  }

  /* ---------- hero terminal: replays a real session ---------- */
  const term = $("#hero-term");
  if (term && !reduced.matches) {
    const pre = $("pre", term);
    const lines = $$(".ln", pre);
    const replay = $(".term-replay", term);
    const cmds = lines.map((ln) => { const tx = $(".tx", ln); return tx ? tx.textContent : null; });
    let run = 0;
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const cursor = document.createElement("span");
    cursor.className = "cursor"; cursor.setAttribute("aria-hidden", "true");
    const lockHeight = () => {
      const hidden = lines.filter((ln) => ln.hidden);
      hidden.forEach((ln) => { ln.hidden = false; });
      const txs = lines.map((ln, i) => { const tx = $(".tx", ln); const old = tx ? tx.textContent : null; if (tx) tx.textContent = cmds[i]; return old; });
      pre.style.minHeight = "";
      pre.style.minHeight = `${pre.offsetHeight}px`;
      lines.forEach((ln, i) => { const tx = $(".tx", ln); if (tx) tx.textContent = txs[i]; });
      hidden.forEach((ln) => { ln.hidden = true; });
    };
    lockHeight();
    let rw = window.innerWidth;
    window.addEventListener("resize", () => { if (window.innerWidth !== rw) { rw = window.innerWidth; lockHeight(); } }, { passive: true });
    async function play() {
      const id = ++run;
      if (replay) replay.hidden = true;
      pre.setAttribute("aria-busy", "true");
      lines.forEach((ln) => { ln.hidden = true; const tx = $(".tx", ln); if (tx) tx.textContent = ""; });
      for (let i = 0; i < lines.length; i++) {
        if (id !== run) return;
        const ln = lines[i];
        ln.hidden = false;
        const tx = $(".tx", ln);
        if (tx) {
          tx.after(cursor);
          await wait(380);
          const full = cmds[i];
          for (let c = 1; c <= full.length; c++) {
            if (id !== run) return;
            tx.textContent = full.slice(0, c);
            await wait(full[c - 1] === " " ? 34 : 16 + Math.random() * 26);
          }
          await wait(260);
          cursor.remove();
        } else {
          await wait(ln.classList.contains("gap") ? 140 : 70);
        }
      }
      const end = lines[lines.length - 1];
      if (end) end.appendChild(cursor);
      pre.removeAttribute("aria-busy");
      if (replay) replay.hidden = false;
    }
    if (replay) replay.addEventListener("click", play);
    if ("IntersectionObserver" in window) {
      const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { io.disconnect(); play(); } }, { threshold: .35 });
      io.observe(term);
    } else { play(); }
  }

  /* ---------- sessions stage ---------- */
  const stage = $("#sessions");
  if (stage) {
    const btns = $$(".step-btn", stage);
    const caps = $$("[data-caption]", stage);
    const progress = $(".progress", stage);
    const vessel = $(".vessel", stage);
    const ctxBar = $("[data-meter='ctx']", stage), recBar = $("[data-meter='rec']", stage);
    const ctxLabel = $("[data-meter-label='ctx']", stage), recLabel = $("[data-meter-label='rec']", stage);
    // n1/n2 decisions, n3 research, n4 task, n5 policy. h = hidden, p = proposed, a = active.
    const STATES = {
      1: { n1: "p", n2: "p", n3: "p", n4: "h", n5: "h" },
      2: { n1: "p", n2: "p", n3: "p", n4: "h", n5: "h" },
      3: { n1: "p", n2: "p", n3: "p", n4: "p", n5: "h" },
      4: { n1: "a", n2: "a", n3: "a", n4: "a", n5: "a" },
    };
    const VESSEL = { 1: [0, 0], 2: [0, 0], 3: [-372, 6], 4: [-198, -180] };
    const name = { h: "hidden", p: "proposed", a: "active" };
    let current = 4, timer = null, userTook = false, inView = false;
    const DUR = 5600;

    function go(step, { focus = false, announce = false } = {}) {
      current = step;
      const st = STATES[step];
      Object.keys(st).forEach((k) => {
        $$(`[data-node='${k}'], [data-edge='${k}']`, stage).forEach((el) => el.setAttribute("data-state", name[st[k]]));
      });
      btns.forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.step) === step)));
      caps.forEach((c) => { c.hidden = Number(c.dataset.caption) !== step; });
      const b = btns[step - 1];
      if (b) {
        if (ctxBar) ctxBar.style.setProperty("--v", `${b.dataset.ctx}%`);
        if (recBar) recBar.style.setProperty("--v", `${b.dataset.rec}%`);
        if (ctxLabel) ctxLabel.textContent = b.dataset.ctxLabel;
        if (recLabel) recLabel.textContent = b.dataset.recLabel;
        if (focus) b.focus();
      }
      if (vessel) {
        const [x, y] = VESSEL[step];
        vessel.style.transform = `translate(${x}px, ${y}px)`;
        vessel.dataset.who = String(step);
        $$("[data-who-label]", vessel).forEach((t) => { t.hidden = Number(t.dataset.whoLabel) !== step; t.style.display = t.hidden ? "none" : ""; });
      }
      if (announce) { const c = caps[step - 1]; if (c) say($("h3", c) ? $("h3", c).textContent : ""); }
    }
    function schedule() {
      clearTimeout(timer);
      if (progress) { progress.classList.remove("run"); void progress.offsetWidth; }
      if (userTook || !inView || reduced.matches) return;
      if (progress) { progress.style.setProperty("--dur", `${DUR}ms`); progress.classList.add("run"); }
      timer = setTimeout(() => { go(current === 4 ? 1 : current + 1); schedule(); }, DUR);
    }
    function stop() { userTook = true; clearTimeout(timer); if (progress) progress.classList.remove("run"); }

    btns.forEach((b, i) => {
      b.addEventListener("click", () => { stop(); go(Number(b.dataset.step), { announce: true }); });
      b.addEventListener("keydown", (e) => {
        let n = null;
        if (e.key === "ArrowRight") n = (i + 1) % btns.length;
        else if (e.key === "ArrowLeft") n = (i - 1 + btns.length) % btns.length;
        else if (e.key === "Home") n = 0;
        else if (e.key === "End") n = btns.length - 1;
        if (n !== null) { e.preventDefault(); stop(); go(n + 1, { focus: true, announce: true }); }
      });
    });
    stage.addEventListener("focusin", () => { if (!userTook) { clearTimeout(timer); if (progress) progress.classList.remove("run"); } });

    if (!reduced.matches) go(1); else go(4);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(([e]) => {
        inView = e.isIntersecting;
        if (inView) schedule(); else { clearTimeout(timer); if (progress) progress.classList.remove("run"); }
      }, { threshold: .4 }).observe(stage);
    }
    reduced.addEventListener && reduced.addEventListener("change", () => { if (reduced.matches) stop(); });
  }

  /* ---------- tabs ---------- */
  $$(".tabs").forEach((root) => {
    const tabs = $$("[role='tab']", root);
    const select = (tab, focus) => {
      tabs.forEach((t) => {
        const on = t === tab;
        t.setAttribute("aria-selected", String(on));
        t.tabIndex = on ? 0 : -1;
        const panel = document.getElementById(t.getAttribute("aria-controls"));
        if (panel) panel.hidden = !on;
      });
      if (focus) tab.focus();
    };
    tabs.forEach((t, i) => {
      t.addEventListener("click", () => select(t, false));
      t.addEventListener("keydown", (e) => {
        let n = null;
        if (e.key === "ArrowRight") n = (i + 1) % tabs.length;
        else if (e.key === "ArrowLeft") n = (i - 1 + tabs.length) % tabs.length;
        else if (e.key === "Home") n = 0;
        else if (e.key === "End") n = tabs.length - 1;
        if (n !== null) { e.preventDefault(); select(tabs[n], true); }
      });
    });
  });
})();
