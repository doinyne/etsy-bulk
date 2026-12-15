/* LeopardOS core (26 and the classic 97 theme): API client, window manager, dialogs, menus, taskbar, boot. */
(function () {
  "use strict";
  const LOS = (window.LOS = { apps: {}, state: null });

  // ---------------------------------------------------------------- helpers
  const h = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v == null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k === "html") e.innerHTML = v;
      else if (k === "style" && typeof v === "object") Object.assign(e.style, v);
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (v === true) e.setAttribute(k, "");
      else e.setAttribute(k, v);
    }
    for (const kid of kids.flat()) if (kid != null && kid !== false)
      e.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    return e;
  }
  const iconEl = (name, cls) => el("span", { class: cls || "ico", html: icon(name), style: { display: "inline-flex" } });
  const money = (n) => "£" + Number(n).toFixed(2);
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + "s"}`;
  const when = (iso) => {
    if (!iso) return "never";
    const d = new Date(iso);
    const mins = Math.round((Date.now() - d) / 60000);
    const date = d.toLocaleDateString(undefined, { day: "numeric", month: "short" }) + " " +
      d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins} min ago`;
    return date;
  };
  Object.assign(LOS, { h, el, iconEl, money, plural, when });

  // ---------------------------------------------------------------- events
  const handlers = {};
  LOS.on = (evt, fn) => (handlers[evt] = handlers[evt] || []).push(fn);
  LOS.emit = (evt, data) => (handlers[evt] || []).forEach((fn) => { try { fn(data); } catch (e) { console.error(e); } });

  // ---------------------------------------------------------------- API
  LOS.api = async function (path, body) {
    const opts = { headers: { "X-Token": window.LOS_TOKEN } };
    if (body !== undefined) {
      opts.method = "POST";
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    let r;
    try { r = await fetch(path, opts); }
    catch (e) {
      throw new Error("LeopardOS can't reach its helper program on your computer. " +
        "Is the LeopardOS window (the one with the text) still open?");
    }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const err = new Error(data.error || `Something went wrong (error ${r.status}).`);
      err.status = r.status;
      throw err;
    }
    return data;
  };

  // ---------------------------------------------------------------- preferences
  const saved = JSON.parse(localStorage.getItem("leopardos-prefs") || "{}");
  // theme: "97" (classic, the default) or "26" (modern). mode: "auto" (follow the device), "light" or "dark".
  // wall: "auto" means the theme's own wallpaper.
  const prefs = (LOS.prefs = Object.assign(
    { theme: "97", mode: "auto", wall: "auto", large: false, boot: true, sound: true }, saved));
  const WALLS = {
    aurora: "aurora", teal: "#008080", navy: "#000060", plum: "#5b1a7a", olive: "#6b6b24", slate: "#3a4a5a",
    leopard: "leopard", clouds: "clouds",
  };
  const PATTERNS = ["aurora", "leopard", "clouds"];
  LOS.WALLS = WALLS;
  LOS.version = () => (prefs.theme === "97" ? "97" : "26");
  LOS.logoHtml = (sup) => sup ? `Leopard<b>OS</b><sup>${LOS.version()}</sup>` : `Leopard<b>OS</b> ${LOS.version()}`;
  LOS.wall = () => prefs.wall !== "auto" && WALLS[prefs.wall] ? prefs.wall : prefs.theme === "97" ? "teal" : "aurora";
  const darkQuery = matchMedia("(prefers-color-scheme: dark)");
  LOS.isDark = () => prefs.theme !== "97" && (prefs.mode === "dark" || (prefs.mode === "auto" && darkQuery.matches));
  LOS.applyPrefs = function () {
    const root = document.documentElement;
    root.classList.toggle("large", !!prefs.large);
    root.classList.toggle("t26", prefs.theme !== "97");
    root.classList.toggle("dark", LOS.isDark());
    PATTERNS.forEach((n) => root.classList.remove("wall-" + n));
    const w = WALLS[LOS.wall()];
    if (PATTERNS.includes(w)) root.classList.add("wall-" + w);
    else root.style.setProperty("--desk", w);
    document.title = "LeopardOS " + LOS.version();
    const banner = document.getElementById("start-banner");
    if (banner) banner.innerHTML = LOS.logoHtml();
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = LOS.isDark() ? "#14121c" : prefs.theme === "97" ? "#c0c0c0" : "#f4f1ff";
  };
  darkQuery.addEventListener("change", () => LOS.applyPrefs());
  LOS.savePrefs = function () {
    localStorage.setItem("leopardos-prefs", JSON.stringify(prefs));
    LOS.applyPrefs();
  };

  // ---------------------------------------------------------------- pocket mode (phones)
  // On a narrow screen every window fills the screen, dialogs fit its width and
  // everything gets bigger to tap. CSS does most of it, keyed off html.pocket.
  const pocketQuery = matchMedia("(max-width: 700px), (max-height: 500px)");
  LOS.isPocket = () => pocketQuery.matches;
  const applyPocket = () => {
    document.documentElement.classList.toggle("pocket", pocketQuery.matches);
    LOS.emit("pocket", pocketQuery.matches);
    LOS.emit("resize");
  };
  pocketQuery.addEventListener("change", applyPocket);
  LOS.applyPocket = applyPocket;

  // ---------------------------------------------------------------- sound
  let audio = null;
  LOS.sound = function (kind) {
    if (!prefs.sound) return;
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      const tunes = {
        start: [[392, 0, .18], [523, .14, .18], [659, .28, .18], [784, .42, .5]],
        ding: [[880, 0, .25]],
        error: [[220, 0, .18], [196, .16, .3]],
        done: [[523, 0, .12], [784, .1, .3]],
        bye: [[784, 0, .2], [659, .16, .2], [523, .32, .2], [392, .48, .6]],
      }[kind] || [];
      const t0 = audio.currentTime + 0.02;
      for (const [f, at, dur] of tunes) {
        const o = audio.createOscillator(), g = audio.createGain();
        o.type = "triangle"; o.frequency.value = f;
        g.gain.setValueAtTime(0.0001, t0 + at);
        g.gain.exponentialRampToValueAtTime(0.18, t0 + at + 0.02);
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + at + dur);
        o.connect(g).connect(audio.destination);
        o.start(t0 + at); o.stop(t0 + at + dur + 0.05);
      }
    } catch (e) { /* sound is optional */ }
  };

  // ---------------------------------------------------------------- window manager
  const desktop = () => document.getElementById("desktop");
  const WM = (LOS.WM = { wins: new Map(), z: 100, seq: 0 });

  WM.get = (id) => WM.wins.get(id);

  WM.open = function (o) {
    if (o.id && WM.wins.has(o.id)) {
      const w = WM.wins.get(o.id);
      w.restore();
      return w;
    }
    const id = o.id || "w" + ++WM.seq;
    const win = el("div", { class: "window" + (o.modal ? " dialog" : ""), tabindex: "-1", role: "dialog",
      "aria-label": o.title });
    const titleText = el("span", { class: "title", text: o.title });
    const tb = el("div", { class: "titlebar" }, o.icon ? iconEl(o.icon) : null, titleText);
    const w = { id, el: win, modal: !!o.modal, icon: o.icon, title: o.title, minimized: false, maximized: false, onClose: o.onClose };
    if (!o.modal && o.minimizable !== false)
      tb.append(el("button", { class: "tb", title: "Minimise", "aria-label": "Minimise", html: ICONS.min, onclick: () => w.minimize() }));
    let maxBtn = null;
    if (!o.modal && o.resizable !== false) {
      maxBtn = el("button", { class: "tb", title: "Maximise", "aria-label": "Maximise", html: ICONS.max, onclick: () => w.toggleMax() });
      tb.append(maxBtn);
    }
    if (o.closable !== false)
      tb.append(el("button", { class: "tb close", title: "Close", "aria-label": "Close", html: ICONS.close, onclick: () => w.close() }));
    win.append(tb);
    if (o.menu) win.append(menubar(o.menu, w));
    if (o.toolbar) win.append(o.toolbar);
    const body = el("div", { class: "body " + (o.bodyClass || "") });
    if (o.body) body.append(o.body);
    win.append(body);
    w.body = body;
    if (o.status) {
      const sb = el("div", { class: "statusbar" });
      w.status = (parts) => {
        sb.replaceChildren(...parts.map((p, i) => el("div", { class: i === 0 ? "grow" : "", text: p })));
        if (o.resizable !== false) sb.append(el("div", { class: "grip" }));
      };
      w.status(o.status);
      win.append(sb);
    }
    if (o.resizable !== false) {
      const handle = el("div", { class: "resize" });
      win.append(handle);
      dragger(handle, (dx, dy, start) => {
        win.style.width = Math.max(260, start.w + dx) + "px";
        win.style.height = Math.max(140, start.h + dy) + "px";
      }, () => ({ w: win.offsetWidth, h: win.offsetHeight }));
    }

    // size and place
    const d = desktop();
    // LeopardOS 26's dock floats over the desktop: keep new windows clear of it.
    const dock = !LOS.isPocket() && document.documentElement.classList.contains("t26") ? 72 : 0;
    const dw = d.clientWidth, dh = d.clientHeight - dock;
    const width = Math.min(o.width || 520, dw - 16);
    const height = o.height ? Math.min(o.height, dh - 16) : null;
    win.style.width = width + "px";
    if (height) win.style.height = height + "px";
    let shade = null;
    if (o.modal) {
      shade = el("div", { class: "modal-shade", onmousedown: (e) => { e.preventDefault(); LOS.sound("ding"); flash(win); } });
      d.append(shade);
    }
    d.append(win);
    const hh = win.offsetHeight;
    const n = WM.seq % 8;
    const x = o.x ?? (o.modal || o.center ? (dw - width) / 2 : 90 + n * 26);
    const y = o.y ?? (o.modal || o.center ? Math.max(10, (dh - hh) / 2.4) : 16 + n * 22);
    win.style.left = Math.max(0, Math.min(x, dw - width)) + "px";
    win.style.top = Math.max(0, Math.min(y, dh - 40)) + "px";

    dragger(tb, (dx, dy, start) => {
      if (w.maximized || LOS.isPocket()) return;
      win.style.left = Math.min(Math.max(start.x + dx, 40 - win.offsetWidth), d.clientWidth - 40) + "px";
      win.style.top = Math.min(Math.max(start.y + dy, 0), d.clientHeight - 20) + "px";
    }, () => ({ x: win.offsetLeft, y: win.offsetTop }));
    tb.addEventListener("dblclick", (e) => { if (!e.target.closest(".tb") && maxBtn && !LOS.isPocket()) w.toggleMax(); });
    win.addEventListener("pointerdown", () => w.focus(), true);

    w.setTitle = (t) => { w.title = t; titleText.textContent = t; renderTasks(); };
    w.focus = () => {
      if (WM.top && WM.top !== w && WM.top.modal && !w.modal) return;
      WM.z += 2;
      if (shade) shade.style.zIndex = WM.z - 1;
      win.style.zIndex = WM.z;
      WM.wins.forEach((x) => x.el.classList.toggle("focused", x === w));
      WM.top = w;
      renderTasks();
    };
    w.minimize = () => { w.minimized = true; win.classList.add("minimized"); focusTop(); renderTasks(); };
    w.restore = () => { w.minimized = false; win.classList.remove("minimized"); w.focus(); };
    w.toggleMax = () => {
      w.maximized = !w.maximized;
      win.classList.toggle("maximized", w.maximized);
      if (maxBtn) maxBtn.innerHTML = w.maximized ? ICONS.restore : ICONS.max;
      LOS.emit("resize");
    };
    w.close = async (force) => {
      if (!force && w.onClose && (await w.onClose()) === false) return;
      win.remove();
      if (shade) shade.remove();
      WM.wins.delete(id);
      if (WM.top === w) WM.top = null;
      focusTop();
      renderTasks();
      if (w.resolve) w.resolve(w.result ?? null);
    };
    WM.wins.set(id, w);
    w.focus();
    const first = win.querySelector("[autofocus]") || (o.modal && win.querySelector(".buttons .default, .buttons .btn"));
    if (first) setTimeout(() => first.focus(), 0); else win.focus();
    return w;
  };

  function focusTop() {
    let best = null;
    WM.wins.forEach((w) => { if (!w.minimized && (!best || +w.el.style.zIndex > +best.el.style.zIndex)) best = w; });
    if (best) best.focus(); else { WM.top = null; WM.wins.forEach((x) => x.el.classList.remove("focused")); renderTasks(); }
  }
  function flash(win) {
    let n = 0;
    const t = setInterval(() => { win.classList.toggle("focused"); if (++n > 5) { clearInterval(t); win.classList.add("focused"); } }, 70);
  }
  function dragger(handle, move, start) {
    handle.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.target.closest("button") || LOS.isPocket()) return;
      e.preventDefault();
      const s = start(), sx = e.clientX, sy = e.clientY;
      handle.setPointerCapture(e.pointerId);
      const mv = (ev) => move(ev.clientX - sx, ev.clientY - sy, s);
      const up = () => { handle.removeEventListener("pointermove", mv); handle.removeEventListener("pointerup", up); LOS.emit("resize"); };
      handle.addEventListener("pointermove", mv);
      handle.addEventListener("pointerup", up);
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (document.querySelector(".menu") || document.querySelector("#drawer.open")) return closeMenus();
      const top = WM.top;
      if (top && top.modal && top.escape !== false) top.close();
    }
  });

  // ---------------------------------------------------------------- menus
  function closeMenus() {
    document.querySelectorAll(".menu").forEach((m) => m.remove());
    document.querySelectorAll(".menubar > button.open").forEach((b) => b.classList.remove("open"));
    closeDrawer();
    const sm = document.getElementById("start-menu");
    if (sm) { sm.classList.add("hidden"); document.getElementById("start-btn").classList.remove("active"); }
  }
  LOS.closeMenus = closeMenus;
  LOS.menu = function (items, x, y, opts = {}) {
    closeMenus();
    const m = el("div", { class: "menu", role: "menu" });
    for (const it of items) {
      if (it === "-") { m.append(el("div", { class: "sep" })); continue; }
      const dis = typeof it.disabled === "function" ? it.disabled() : it.disabled;
      m.append(el("button", { role: "menuitem", disabled: !!dis,
        onclick: () => { closeMenus(); it.action && it.action(); } },
        it.icon ? iconEl(it.icon) : el("span", { style: { width: "16px", display: "inline-block" } }),
        el("span", { text: it.label }), it.key ? el("span", { class: "key", text: it.key }) : null));
    }
    document.body.append(m);
    const r = m.getBoundingClientRect();
    m.style.left = Math.min(x, innerWidth - r.width - 2) + "px";
    m.style.top = Math.min(y, innerHeight - r.height - 2) + "px";
    m.addEventListener("keydown", (e) => {
      const btns = [...m.querySelectorAll("button:not(:disabled)")];
      const i = btns.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); btns[(i + 1) % btns.length].focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length].focus(); }
    });
    const first = m.querySelector("button:not(:disabled)");
    if (first && opts.focus !== false) first.focus();
    return m;
  };
  document.addEventListener("pointerdown", (e) => {
    // (taps inside the phone drawer, or on its button, must not close it before they land)
    if (!e.target.closest(".menu, .menubar > button, #start-menu, #start-btn, #drawer, .ab-burger")) closeMenus();
  });

  function menubar(spec, w) {
    const bar = el("div", { class: "menubar" });
    for (const m of spec) {
      const b = el("button", { text: m.label, onclick: (e) => {
        const wasOpen = b.classList.contains("open");
        closeMenus();
        if (wasOpen) return;
        b.classList.add("open");
        const r = b.getBoundingClientRect();
        LOS.menu(typeof m.items === "function" ? m.items() : m.items, r.left, r.bottom);
        b.classList.add("open");
      } });
      bar.append(b);
    }
    return bar;
  }

  // ---------------------------------------------------------------- dialogs
  LOS.msgBox = function ({ title = "LeopardOS", icon: ic = "info", text, html, body, buttons = ["OK"],
    defaultButton = 0, cancel = null, width = 420 }) {
    return new Promise((resolve) => {
      const content = el("div", {},
        el("div", { class: "msg" }, iconEl(ic),
          el("div", { class: "selectable" }, ...(text ? String(text).split("\n\n").map((p) => el("p", { text: p })) : []),
            html ? el("div", { html }) : null, body || null)));
      const btns = el("div", { class: "buttons center" });
      content.append(btns);
      const w = LOS.WM.open({ title, modal: true, width, body: content, resizable: false });
      w.result = cancel;
      w.resolve = resolve;
      buttons.forEach((label, i) => btns.append(el("button", {
        class: "btn" + (i === defaultButton ? " default" : ""), text: label,
        onclick: () => { w.result = label; w.close(true); } })));
      setTimeout(() => btns.children[defaultButton]?.focus(), 0);
      LOS.sound(ic === "error" ? "error" : ic === "warn" || ic === "question" ? "ding" : null);
    });
  };
  LOS.confirm = async (text, { ok = "OK", cancel = "Cancel", icon: ic = "question", title } = {}) =>
    (await LOS.msgBox({ title, icon: ic, text, buttons: [ok, cancel], cancel })) === ok;
  LOS.error = (err, title = "Problem") =>
    LOS.msgBox({ title, icon: "error", text: err && err.message ? err.message : String(err) });

  /** Run a background job on the server and show a classic progress window. */
  LOS.runJob = function (path, body, { title, verb, flyFrom = "computer", flyTo = "globe", describe } = {}) {
    return new Promise(async (resolve) => {
      const label = el("div", { text: verb || "Working..." });
      const count = el("div", { class: "hint", text: "" });
      const bar = el("div", { class: "progress busy" });
      const log = el("div", { class: "logbox hidden" });
      const fly = el("div", { class: "flying" }, iconEl(flyFrom, "from"), iconEl("paper", "paper"), iconEl(flyTo, "to"));
      const result = el("div");
      const closeBtn = el("button", { class: "btn default", text: "Close", disabled: true });
      const detailsBtn = el("button", { class: "btn", text: "Details >>", onclick: () => {
        log.classList.toggle("hidden");
        detailsBtn.textContent = log.classList.contains("hidden") ? "Details >>" : "<< Details";
      } });
      const content = el("div", { style: { width: "100%" } }, fly, label, count, bar, result, log,
        el("div", { class: "buttons" }, el("span", { class: "left" }, detailsBtn), closeBtn));
      const w = LOS.WM.open({ title: title || "LeopardOS", modal: true, width: 460, body: content, resizable: false, closable: false });
      w.escape = false;
      const blocks = (pct) => {
        const n = Math.max(0, Math.floor(((bar.clientWidth - 6) / 12) * pct));
        bar.replaceChildren(...Array.from({ length: n }, () => el("i", { class: "block" })));
      };
      let job;
      try {
        await LOS.api(path, body || {});
      } catch (e) {
        w.close(true);
        await LOS.error(e);
        return resolve(null);
      }
      LOS.emit("job", true);
      let pulse = 0;
      for (;;) {
        await new Promise((r) => setTimeout(r, 300));
        try { job = (await LOS.api("/api/job")).job; } catch (e) { continue; }
        if (!job) break;
        if (job.total) {
          bar.classList.remove("busy");
          blocks(job.done / job.total);
          count.textContent = `${job.done} of ${job.total}`;
        } else {
          bar.classList.add("busy");
          blocks(((pulse++ % 10) + 1) / 10);
        }
        log.textContent = job.lines.join("\n");
        log.scrollTop = log.scrollHeight;
        if (job.status !== "running") break;
      }
      fly.classList.add("hidden");
      bar.classList.remove("busy");
      if (job && job.status === "done") {
        blocks(1);
        label.textContent = "Finished.";
        result.append(describe ? describe(job) : el("div"));
        LOS.sound("done");
      } else {
        label.textContent = "Stopped.";
        result.append(el("div", { class: "note bad", text: (job && job.error) || "Something went wrong." }));
        log.classList.remove("hidden");
        detailsBtn.textContent = "<< Details";
        LOS.sound("error");
      }
      closeBtn.disabled = false;
      closeBtn.focus();
      w.escape = true;
      closeBtn.onclick = () => w.close(true);
      w.resolve = () => resolve(job);
      LOS.emit("job", false);
      LOS.emit("data-changed");
      LOS.refreshState();
    });
  };

  // ---------------------------------------------------------------- desktop + taskbar
  LOS.register = (id, app) => { LOS.apps[id] = Object.assign({ id }, app); };
  LOS.open = (id, ...args) => {
    const app = LOS.apps[id];
    if (!app) return;
    closeMenus();
    try { return app.open(...args); } catch (e) { console.error(e); LOS.error(e); }
  };

  function renderDesktop() {
    const box = el("div", { class: "desk-icons" });
    for (const app of Object.values(LOS.apps).filter((a) => a.desktop)) {
      const b = el("button", { class: "desk-icon", "aria-label": app.title,
        ondblclick: () => LOS.open(app.id),
        onkeydown: (e) => { if (e.key === "Enter") LOS.open(app.id); },
        onclick: (e) => {
          box.querySelectorAll(".selected").forEach((x) => x.classList.remove("selected")); b.classList.add("selected");
          if (LOS.isPocket()) LOS.open(app.id);
        },
      }, el("span", { html: icon(app.icon), style: { display: "contents" } }),
        el("span", {}, app.title, app.soon ? el("div", { class: "soon", text: "(coming soon)" }) : null));
      box.append(b);
    }
    desktop().append(box);
    desktop().addEventListener("pointerdown", (e) => {
      if (e.target === desktop() || e.target === box) box.querySelectorAll(".selected").forEach((x) => x.classList.remove("selected"));
    });
  }

  function renderTasks() {
    const tasks = document.getElementById("tasks");
    if (!tasks) return;
    tasks.replaceChildren();
    WM.wins.forEach((w) => {
      if (w.modal) return;
      const b = el("button", { class: "btn" + (WM.top === w && !w.minimized ? " active" : ""), title: w.title,
        onclick: () => { if (WM.top === w && !w.minimized) w.minimize(); else w.restore(); } },
        w.icon ? el("span", { html: icon(w.icon), style: { display: "contents" } }) : null, el("span", { class: "label", text: w.title }));
      tasks.append(b);
    });
    renderAppbar();
  }

  // ---------------------------------------------------------------- phones: app bar + drawer
  // On a phone the taskbar and Start menu give way to a title bar along the top with a
  // menu button, which slides out a drawer of programs and open windows.
  function topWindow() {
    let best = null;
    WM.wins.forEach((w) => { if (!w.modal && !w.minimized && (!best || +w.el.style.zIndex > +best.el.style.zIndex)) best = w; });
    return best;
  }
  function renderAppbar() {
    const bar = document.getElementById("appbar");
    if (!bar) return;
    const w = topWindow();
    bar.querySelector(".ab-name").replaceChildren(
      el("span", { html: icon(w && w.icon ? w.icon : "paw"), style: { display: "contents" } }),
      el("span", { class: "ab-text", text: w ? w.title : "LeopardOS " + LOS.version() }));
    bar.querySelector(".ab-close").classList.toggle("hidden", !w);
    const st = LOS.state || {};
    const pend = bar.querySelector(".ab-pending");
    pend.classList.toggle("hidden", !st.pending_listings);
    pend.querySelector(".badge").textContent = st.pending_listings || "";
    pend.title = `${plural(st.pending_listings || 0, "listing")} with unsent changes`;
  }
  LOS.renderAppbar = renderAppbar;

  function closeDrawer() {
    const d = document.getElementById("drawer");
    if (!d || !d.classList.contains("open")) return;
    d.classList.remove("open");
    d.setAttribute("aria-hidden", "true");
    document.getElementById("drawer-shade").classList.remove("open");
  }
  LOS.closeDrawer = closeDrawer;
  function openDrawer() {
    closeMenus();
    const st = LOS.state || {};
    const d = document.getElementById("drawer");
    const top = topWindow();
    const item = (ic, label, action, o = {}) => el("button", { class: "dr-item" + (o.active ? " active" : ""),
      onclick: () => { closeDrawer(); action(); } },
      iconEl(ic), el("span", { class: "dr-label", text: label }),
      o.count ? el("span", { class: "dr-count" + (o.hot ? " hot" : ""), text: o.count }) : null,
      o.close ? el("span", { class: "dr-x", role: "button", "aria-label": "Close " + label, html: ICONS.close,
        onclick: async (e) => { e.stopPropagation(); await o.close(); openDrawer(); } }) : null);
    const wins = [...WM.wins.values()].filter((w) => !w.modal);
    const apps = Object.values(LOS.apps).filter((a) => a.start);
    d.replaceChildren(
      el("div", { class: "dr-head" }, iconEl("paw", "dr-logo"),
        el("div", { class: "dr-who" }, el("div", { class: "dr-os", html: LOS.logoHtml() }),
          el("div", { class: "dr-shop", text: st.demo ? "TheLeopardsPrints · practice shop" :
            st.shop_name || (st.signed_in ? "Your Etsy shop" : "Not connected to Etsy yet") }))),
      wins.length ? el("div", { class: "dr-section", text: "Open windows" }) : null,
      ...wins.map((w) => item(w.icon || "paper", w.title, () => w.restore(), { active: w === top, close: () => w.close() })),
      wins.length ? item("computer", "Show the desktop", () => wins.forEach((w) => w.minimize())) : null,
      el("div", { class: "dr-section", text: "Programs" }),
      ...apps.map((a) => item(a.icon, a.title, () => LOS.open(a.id), {
        count: a.id === "review" ? st.pending_listings : a.id === "shop" ? st.listing_count : null,
        hot: a.id === "review" })),
      el("div", { class: "dr-sep" }),
      item("shutdown", "Shut Down...", () => LOS.open("shutdown")));
    d.classList.add("open");
    d.removeAttribute("aria-hidden");
    document.getElementById("drawer-shade").classList.add("open");
    d.scrollTop = 0;
    setTimeout(() => d.querySelector(".dr-item")?.focus({ preventScroll: true }), 0);
  }
  LOS.openDrawer = openDrawer;

  // swipe in from the left edge to open the drawer, swipe it left to close it
  let swipe = null;
  document.addEventListener("touchstart", (e) => {
    if (!LOS.isPocket() || e.touches.length !== 1) return;
    const t = e.touches[0], open = !!document.querySelector("#drawer.open");
    swipe = (open || t.clientX < 22) ? { x: t.clientX, y: t.clientY, open } : null;
  }, { passive: true });
  document.addEventListener("touchmove", (e) => {
    if (!swipe) return;
    const t = e.touches[0], dx = t.clientX - swipe.x, dy = Math.abs(t.clientY - swipe.y);
    if (dy > 40) { swipe = null; return; }
    if (!swipe.open && dx > 60) { swipe = null; openDrawer(); }
    else if (swipe.open && dx < -60) { swipe = null; closeDrawer(); }
  }, { passive: true });
  document.addEventListener("touchend", () => { swipe = null; });

  function startMenu() {
    const items = el("div", { class: "items" });
    const add = (label, ic, action, sep) => {
      if (sep) items.append(el("div", { class: "sep" }));
      items.append(el("button", { onclick: () => { closeMenus(); action(); } }, iconEl(ic), el("span", { text: label })));
    };
    for (const app of Object.values(LOS.apps).filter((a) => a.start)) add(app.title, app.icon, () => LOS.open(app.id), app.startSep);
    add("Shut Down...", "shutdown", () => LOS.open("shutdown"), true);
    return el("div", { id: "start-menu", class: "hidden" },
      el("div", { class: "banner", id: "start-banner", html: LOS.logoHtml() }), items);
  }

  function renderTray() {
    const st = LOS.state || {};
    const tray = document.getElementById("tray-status");
    const pend = document.getElementById("tray-pending");
    if (!tray) return;
    const ok = st.signed_in && st.configured;
    tray.innerHTML = icon(ok ? "globe" : "error");
    tray.title = st.demo ? "Connected to the pretend shop (practice mode)" :
      ok ? `Connected to Etsy${st.shop_name ? " as " + st.shop_name : ""}` : "Not connected to Etsy. Open Control Panel.";
    pend.classList.toggle("hidden", !st.pending_listings);
    pend.querySelector(".badge").textContent = st.pending_listings || "";
    pend.title = `${plural(st.pending_listings || 0, "listing")} with unsent changes. Click to review.`;
    renderAppbar();
  }

  LOS.refreshState = async function () {
    try {
      LOS.state = await LOS.api("/api/state");
      renderTray();
      LOS.emit("state", LOS.state);
    } catch (e) { /* the tray shows it next time */ }
    return LOS.state;
  };

  function clock() {
    const c = document.getElementById("clock");
    const tick = () => { c.textContent = new Date().toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }); };
    tick();
    setInterval(tick, 10000);
  }

  // ---------------------------------------------------------------- boot
  LOS.boot = async function () {
    LOS.applyPrefs();
    applyPocket();
    const taskbar = el("div", { id: "taskbar" },
      el("button", { id: "start-btn", class: "btn", "aria-label": "Start",
        onclick: () => {
          const sm = document.getElementById("start-menu");
          const show = sm.classList.contains("hidden");
          closeMenus();
          if (show) { sm.classList.remove("hidden"); document.getElementById("start-btn").classList.add("active");
            sm.querySelector("button").focus(); }
        } }, el("span", { html: icon("paw"), style: { display: "contents" } }), "Start"),
      el("div", { id: "tasks" }),
      el("div", { id: "tray" },
        el("button", { id: "tray-pending", class: "hidden", onclick: () => LOS.open("review") },
          el("span", { html: icon("review"), style: { display: "contents" } }), el("span", { class: "badge" })),
        el("button", { id: "tray-status", onclick: () => LOS.open("control") }),
        el("span", { id: "clock" })));
    const appbar = el("div", { id: "appbar" },
      el("button", { class: "btn ab-burger", "aria-label": "Menu", title: "Menu", html: ICONS.burger, onclick: () => openDrawer() }),
      el("div", { class: "ab-title" },
        el("div", { class: "ab-name" }),
        el("button", { class: "ab-pending hidden", "aria-label": "Review unsent changes", onclick: () => LOS.open("review") },
          el("span", { html: icon("review"), style: { display: "contents" } }), el("span", { class: "badge" })),
        el("button", { class: "tb ab-close hidden", title: "Close", "aria-label": "Close window", html: ICONS.close,
          onclick: () => { const w = topWindow(); if (w) w.close(); } })));
    const drawer = el("nav", { id: "drawer", "aria-label": "Programs and windows", "aria-hidden": "true" });
    const shade = el("div", { id: "drawer-shade", onclick: () => closeDrawer() });
    document.body.append(el("div", { id: "desktop" }), taskbar, startMenu(), appbar, shade, drawer);
    renderAppbar();
    LOS.applyPrefs();
    renderDesktop();
    clock();
    document.getElementById("start-menu").addEventListener("keydown", (e) => {
      const btns = [...document.querySelectorAll("#start-menu button")];
      const i = btns.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); btns[(i + 1) % btns.length].focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length].focus(); }
    });

    const showBoot = prefs.boot && !sessionStorage.getItem("leopardos-booted");
    const statePromise = LOS.refreshState();
    if (showBoot) {
      const boot = el("div", { id: "boot" },
        el("div", { class: "logo" }, el("span", { html: icon("paw"), style: { display: "contents" } }),
          el("div", { class: "name", html: LOS.logoHtml(true) })),
        el("div", { class: "sub", text: "BULK LISTING EDITION" }),
        el("div", { class: "bar" }, el("i")),
        el("div", { class: "skip", text: LOS.isPocket() ? "Tap to skip" : "Click to skip" }));
      document.body.append(boot);
      await Promise.race([new Promise((r) => setTimeout(r, 2200)), new Promise((r) => boot.addEventListener("click", r))]);
      boot.remove();
      sessionStorage.setItem("leopardos-booted", "1");
      LOS.sound("start");
    }
    await statePromise;
    setInterval(() => { if (!document.hidden) LOS.refreshState(); }, 5000);
    LOS.emit("ready", LOS.state);
  };
})();
