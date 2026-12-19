/* BatchwiseLab core (the Classic and Modern looks): API client, window manager, dialogs, menus, taskbar, boot. */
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
      else if (k === "autofocus") e.dataset.focus = ""; // LOS.focus decides: on a phone it would open the keyboard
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
      throw new Error("BatchwiseLab can't reach its helper program on your computer. " +
        "Is the BatchwiseLab window (the one with the text) still open?");
    }
    if (r.status === 401) { location.href = "/login"; return new Promise(() => {}); } // logged off: go and log on
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const err = new Error(data.error || `Something went wrong (error ${r.status}).`);
      err.status = r.status;
      throw err;
    }
    return data;
  };

  // ---------------------------------------------------------------- preferences
  const KEY = "leopardos-prefs";
  const stored = () => { try { return JSON.parse(localStorage.getItem(KEY) || "{}") || {}; } catch { return {}; } };
  const saved = stored();
  // theme: "26" (modern, the default) or "97" (classic). mode: "auto" (follow the device), "light" or "dark".
  // wall: "auto" means the theme's own wallpaper.
  // Classic used to be the default and was saved for everyone, so only a look picked in Control Panel (themeChosen) is kept.
  if (!saved.themeChosen) delete saved.theme;
  const prefs = (LOS.prefs = Object.assign(
    { theme: "26", mode: "auto", wall: "auto", large: false, boot: true, sound: true }, saved));
  const WALLS = {
    aurora: "aurora", teal: "#008080", navy: "#000060", plum: "#5b1a7a", olive: "#6b6b24", slate: "#3a4a5a",
    leopard: "leopard", clouds: "clouds",
  };
  const PATTERNS = ["aurora", "leopard", "clouds"];
  LOS.WALLS = WALLS;
  LOS.version = () => (prefs.theme === "97" ? "97" : "26");
  LOS.logoHtml = () => prefs.theme === "97" ? window.BRAND.wordmark : '<span class="word">BatchwiseLab</span>';
  LOS.wall = () => prefs.wall !== "auto" && WALLS[prefs.wall] ? prefs.wall : prefs.theme === "97" ? "teal" : "aurora";
  const darkQuery = matchMedia("(prefers-color-scheme: dark)");
  // Dark only comes with the standard look. Older saved preferences all say "auto", so the device is only
  // followed once someone picks that in Control Panel (modeChosen); until then it's light.
  LOS.isDark = () => prefs.theme !== "97" && prefs.modeChosen &&
    (prefs.mode === "dark" || (prefs.mode === "auto" && darkQuery.matches));
  LOS.applyPrefs = function () {
    const root = document.documentElement;
    root.classList.toggle("large", !!prefs.large);
    root.classList.toggle("t26", prefs.theme !== "97");
    root.classList.toggle("dark", LOS.isDark());
    PATTERNS.forEach((n) => root.classList.remove("wall-" + n));
    const w = WALLS[LOS.wall()];
    if (PATTERNS.includes(w)) root.classList.add("wall-" + w);
    else root.style.setProperty("--desk", w);
    document.title = "BatchwiseLab";
    const banner = document.getElementById("start-banner");
    if (banner) banner.innerHTML = LOS.logoHtml();
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = prefs.theme === "97" ? "#c0c0c0" : LOS.isDark() ? "#1E1B19" : "#FFF1E5";
  };
  darkQuery.addEventListener("change", () => LOS.applyPrefs());
  // take on the stored settings (as at start-up, a Classic look counts only if picked in Control Panel)
  function adopt(out) {
    const next = Object.assign({}, out);
    if (!next.themeChosen) delete next.theme;
    for (const k of Object.keys(next)) prefs[k] = next[k];
    known = JSON.stringify(prefs);
  }
  // a change in another tab shows here straight away; a new look needs a reload, as when it's picked
  addEventListener("storage", (e) => {
    if (e.key !== KEY) return;
    const look = LOS.version();
    adopt(stored());
    if (LOS.version() !== look) location.reload(); else LOS.applyPrefs();
  });
  // Each open tab has its own copy of the settings. Saving writes only what this tab changed on top of
  // what's stored now, so an older tab can't put back a setting changed in another (such as Dark).
  let known = JSON.stringify(prefs);
  LOS.savePrefs = function () {
    const before = JSON.parse(known);
    const out = stored();
    for (const k of Object.keys(prefs)) if (JSON.stringify(prefs[k]) !== JSON.stringify(before[k])) out[k] = prefs[k];
    localStorage.setItem(KEY, JSON.stringify(out));
    adopt(out);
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

  // ---------------------------------------------------------------- the phone's keyboard
  // It opens only when someone taps a field, and goes away when they tap anything else, press
  // Done, or move to another page. Phones do little of this by themselves.
  const NOT_TYPED = ["checkbox", "radio", "file", "button", "submit", "range", "color"];
  const isTyped = (e) => !!e && (e.tagName === "TEXTAREA" || (e.tagName === "INPUT" && !NOT_TYPED.includes(e.type)));
  const hideKeyboard = () => { if (LOS.isPocket() && isTyped(document.activeElement)) document.activeElement.blur(); };
  /** Move the cursor without scrolling. On a phone, never into a text field the person didn't tap. */
  LOS.focus = (e) => { if (LOS.isPocket() && isTyped(e)) hideKeyboard(); else e.focus({ preventScroll: true }); };
  /** Show a new page from its top. */
  LOS.toTop = (e) => { hideKeyboard(); for (; e; e = e.parentElement) e.scrollTop = 0; };
  const tappedAway = (e) => {
    const t = e.target, now = document.activeElement;
    if (!LOS.isPocket() || !isTyped(now) || !t.closest || isTyped(t) || isTyped(t.closest("label")?.control)) return;
    if (t.closest(".tagbox")?.contains(now)) return;
    return now;
  };
  // Buttons: put the keyboard away first, so what was typed is counted before the button does its job.
  document.addEventListener("click", (e) => tappedAway(e)?.blur(), true);
  // Anywhere else: iPhones don't send a click for plain text or gaps. (A scroll never gets this far.)
  document.addEventListener("pointerup", (e) => {
    const was = tappedAway(e);
    if (was) setTimeout(() => { if (document.activeElement === was) was.blur(); }, 80);
  }, true);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.isComposing && e.target.tagName === "INPUT") setTimeout(hideKeyboard, 0);
  });
  document.addEventListener("focusin", (e) => {
    if (e.target.tagName === "INPUT" && isTyped(e.target) && !e.target.enterKeyHint) e.target.enterKeyHint = "done";
  });
  // an iPhone can leave the whole screen pushed up after its keyboard closes
  document.addEventListener("focusout", () => setTimeout(() => {
    if (LOS.isPocket() && !isTyped(document.activeElement)) window.scrollTo(0, 0);
  }, 60));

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
      tb.append(el("button", { class: "tb", title: "Minimise", "aria-label": "Minimise", html: icon("min"), onclick: () => w.minimize() }));
    let maxBtn = null;
    if (!o.modal && o.resizable !== false) {
      maxBtn = el("button", { class: "tb", title: "Maximise", "aria-label": "Maximise", html: icon("max"), onclick: () => w.toggleMax() });
      tb.append(maxBtn);
    }
    if (o.closable !== false)
      tb.append(el("button", { class: "tb close", title: "Close", "aria-label": "Close", html: icon("close"), onclick: () => w.close() }));
    win.append(tb);
    // On a phone there are no title bars, so every page except the tabs' own gets a bar with Back
    // (it closes the page, showing the one underneath) and the page's name.
    if (!o.modal && !Object.values(LOS.apps).some((a) => a.pin && a.id === id)) {
      win.classList.add("sub");
      win.append(el("div", { class: "backbar" },
        el("button", { class: "back-btn", "aria-label": "Back", onclick: () => w.close() },
          LOS.version() === "97" ? el("span", { text: "\u2039" }) : el("span", { html: icon("back"), style: { display: "contents" } }),
          el("span", { text: "Back" })),
        el("span", { class: "backbar-title", text: o.title })));
    }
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
    const dock = 0; // the new look's menu sits beside the desktop, not over it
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
    win.style.top = Math.max(0, Math.min(y, dh - hh - 8)) + "px";

    dragger(tb, (dx, dy, start) => {
      if (w.maximized || LOS.isPocket()) return;
      win.style.left = Math.min(Math.max(start.x + dx, 40 - win.offsetWidth), d.clientWidth - 40) + "px";
      win.style.top = Math.min(Math.max(start.y + dy, 0), d.clientHeight - 20) + "px";
    }, () => ({ x: win.offsetLeft, y: win.offsetTop }));
    tb.addEventListener("dblclick", (e) => { if (!e.target.closest(".tb") && maxBtn && !LOS.isPocket()) w.toggleMax(); });
    win.addEventListener("pointerdown", () => w.focus(), true);

    w.setTitle = (t) => { w.title = t; titleText.textContent = t; const bt = win.querySelector(".backbar-title"); if (bt) bt.textContent = t; renderTasks(); };
    w.focus = () => {
      if (WM.top && WM.top !== w && WM.top.modal && !w.modal) return;
      if (!win.contains(document.activeElement)) hideKeyboard();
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
      if (maxBtn) maxBtn.innerHTML = w.maximized ? icon("restore") : icon("max");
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
    const first = win.querySelector("[data-focus]") || (o.modal && win.querySelector(".buttons .default, .buttons .btn"));
    if (first) setTimeout(() => LOS.focus(first), 0); else win.focus({ preventScroll: true });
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
      if (document.querySelector(".menu") || !document.getElementById("start-menu")?.classList.contains("hidden")) return closeMenus();
      const top = WM.top;
      if (top && top.modal && top.escape !== false) top.close();
    }
  });

  // ---------------------------------------------------------------- menus
  function closeMenus() {
    document.querySelectorAll(".menu").forEach((m) => m.remove());
    document.querySelectorAll(".menubar > button.open").forEach((b) => b.classList.remove("open"));
    document.getElementById("start-shade")?.classList.remove("open");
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
    // (taps inside a menu or the Start menu must not close it before they land)
    if (!e.target.closest(".menu, .menubar > button, #start-menu, #start-btn")) closeMenus();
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
  LOS.msgBox = function ({ title = "BatchwiseLab", icon: ic = "info", text, html, body, buttons = ["OK"],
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
      setTimeout(() => btns.children[defaultButton]?.focus({ preventScroll: true }), 0);
      LOS.sound(ic === "error" ? "error" : ic === "warn" || ic === "question" ? "ding" : null);
    });
  };
  LOS.confirm = async (text, { ok = "OK", cancel = "Cancel", icon: ic = "question", title } = {}) =>
    (await LOS.msgBox({ title, icon: ic, text, buttons: [ok, cancel], cancel })) === ok;
  LOS.error = (err, title = "Problem") =>
    LOS.msgBox({ title, icon: "error", text: err && err.message ? err.message : String(err) });

  /** Run a background job on the server and show a classic progress window. */
  LOS.runJob = function (path, body, { title, verb, flyFrom = "computer", flyTo = "globe", describe, closeWhen } = {}) {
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
      const w = LOS.WM.open({ title: title || "BatchwiseLab", modal: true, width: 460, body: content, resizable: false, closable: false });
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
      if (closeWhen && job && job.status === "done" && closeWhen(job)) w.close(true); // nothing to read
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

  // The bottom bar holds the five everyday programs (apps registered with `pin`); the
  // Start menu holds everything else. On a phone the bar is a row of big buttons and
  // the window's title moves to a bar along the top.
  const pinned = () => Object.values(LOS.apps).filter((a) => a.pin).sort((a, b) => a.pin - b.pin);
  // The new look's menu down the left also lists the tools (Design Studio, Library, Trends, Orders),
  // smaller, under the everyday five; on a phone they stay in More.
  const sideMenu = () => LOS.version() !== "97" && !LOS.isPocket();
  const sideApps = () => Object.values(LOS.apps).filter((a) => a.side).sort((a, b) => a.side - b.side);
  const owns = (app, w) => (app.owns ? app.owns(w.id) : w.id === app.id);
  function topWindow() {
    let best = null;
    WM.wins.forEach((w) => { if (!w.modal && !w.minimized && (!best || +w.el.style.zIndex > +best.el.style.zIndex)) best = w; });
    return best;
  }

  function renderDesktop() {
    // no icons on the desktop any more: just the logo, for when every window is closed
    desktop().append(el("div", { class: "desk-logo", "aria-hidden": "true" },
      el("span", { html: icon("logo"), style: { display: "contents" } }),
      el("div", { class: "desk-name", html: LOS.logoHtml() }),
      el("div", { class: "desk-hint", text: LOS.version() === "97" ? "Pick a program from the bar below, or press Start." : "Pick something from the menu." })),
      el("div", { class: "desk-notice", text: LOS.ETSY_NOTICE }));
  }

  function renderTasks() {
    const tasks = document.getElementById("tasks");
    if (!tasks) return;
    const st = LOS.state || {};
    const top = topWindow();
    tasks.replaceChildren();
    for (const app of pinned()) {
      const mine = [...WM.wins.values()].filter((w) => !w.modal && owns(app, w));
      // on a phone, and in the menu down the left, a program stands for all its windows; in Classic they have their own buttons
      const active = top && (top.id === app.id || ((LOS.isPocket() || LOS.version() !== "97") && owns(app, top)));
      const badge = app.id === "review" ? st.pending_listings :
        app.id === "control" && st.configured === false && !st.demo ? "!" : null;
      tasks.append(el("button", {
        class: "btn pin" + (active ? " active" : "") + (mine.length ? " running" : ""),
        title: app.title, "aria-label": app.title + (badge ? ` (${badge})` : ""), "aria-pressed": active ? "true" : "false",
        onclick: () => {
          if (active && !LOS.isPocket() && LOS.version() === "97") mine.forEach((w) => w.minimize());
          else LOS.open(app.id);
        } },
        el("span", { class: "pin-ico", html: icon(app.icon) }),
        el("span", { class: "label full", text: app.title }), el("span", { class: "label short", text: app.short || app.title }),
        badge ? el("span", { class: "pin-badge", text: badge }) : null));
    }
    if (sideMenu()) {
      tasks.append(el("span", { class: "task-sep" }));
      for (const app of sideApps()) {
        const active = top && owns(app, top);
        tasks.append(el("button", { class: "btn task side" + (active ? " active" : ""), title: app.title,
          "aria-pressed": active ? "true" : "false", onclick: () => LOS.open(app.id) },
          el("span", { html: icon(app.icon), style: { display: "contents" } }), el("span", { class: "label", text: app.title })));
      }
    }
    // on a big screen, other open windows (a listing's Properties, Help...) get a button too
    const listed = (w) => (LOS.apps[w.id] && LOS.apps[w.id].pin) || (sideMenu() && sideApps().some((a) => owns(a, w)));
    const others = [...WM.wins.values()].filter((w) => !w.modal && !listed(w));
    if (others.length) tasks.append(el("span", { class: "task-sep" }));
    for (const w of others) {
      tasks.append(el("button", { class: "btn task" + (top === w ? " active" : ""), title: w.title,
        onclick: () => { if (top === w) w.minimize(); else w.restore(); } },
        w.icon ? el("span", { html: icon(w.icon), style: { display: "contents" } }) : null, el("span", { class: "label", text: w.title })));
    }
  }

  function startMenu() {
    return el("div", { id: "start-menu", class: "hidden", role: "menu" },
      el("div", { class: "banner", id: "start-banner", html: LOS.logoHtml() }), el("div", { class: "items" }));
  }
  function fillStartMenu() {
    const items = document.querySelector("#start-menu .items");
    const top = topWindow();
    const item = (ic, label, action, o = {}) => el("button", { role: "menuitem", class: o.active ? "active" : "",
      onclick: () => { closeMenus(); action(); } },
      iconEl(ic), el("span", { class: "sm-label" }, label, o.note ? el("small", { text: o.note }) : null),
      o.close ? el("span", { class: "sm-x", role: "button", "aria-label": "Close " + label, html: icon("close"),
        onclick: async (e) => { e.stopPropagation(); await o.close(); fillStartMenu(); } }) : null);
    const heading = (t) => el("div", { class: "sm-head", text: t });
    const wins = [...WM.wins.values()].filter((w) => !w.modal);
    const apps = Object.values(LOS.apps).filter((a) => a.start && !a.pin && !(sideMenu() && a.side));
    items.replaceChildren(
      ...(wins.length ? [heading("Open windows"),
        ...wins.map((w) => item(w.icon || "paper", w.title, () => w.restore(), { active: w === top, close: () => w.close() })),
        el("div", { class: "sep" })] : []),
      // coming-soon apps sit with the rest: each says so when it's opened
      ...[...apps.filter((a) => a.tool), ...apps.filter((a) => a.soon)].map((a) => item(a.icon, a.title, () => LOS.open(a.id))),
      el("div", { class: "sep" }),
      ...apps.filter((a) => !a.soon && !a.tool).map((a) => item(a.icon, a.title, () => LOS.open(a.id))),
      el("div", { class: "sep" }),
      LOS.state && LOS.state.hosted
        ? item("key", "Log Off", async () => { await LOS.api("/api/logout", {}); location.href = "/login"; })
        : item("shutdown", "Shut Down...", () => LOS.open("shutdown")));
  }
  function toggleStart() {
    const sm = document.getElementById("start-menu");
    const show = sm.classList.contains("hidden");
    closeMenus();
    if (!show) return;
    fillStartMenu();
    sm.classList.remove("hidden");
    document.getElementById("start-btn").classList.add("active");
    document.getElementById("start-shade").classList.add("open");
    if (!LOS.isPocket()) sm.querySelector("button").focus({ preventScroll: true });
  }

  function renderTray() {
    renderTasks();
  }

  LOS.refreshState = async function () {
    try {
      LOS.state = await LOS.api("/api/state");
      renderTray();
      LOS.emit("state", LOS.state);
    } catch (e) { /* shown again on the next refresh */ }
    return LOS.state;
  };

  // ---------------------------------------------------------------- boot
  LOS.boot = async function () {
    LOS.applyPrefs();
    applyPocket();
    // The Classic look has a Start button and a bar along the bottom. The new look has a menu down the
    // left (the same pieces, laid out by os.css) with "More" in place of Start, and tabs on a phone.
    const classic = LOS.version() === "97";
    const taskbar = el("div", { id: "taskbar" },
      el("div", { class: "side-word", html: LOS.logoHtml() }),
      el("button", { id: "start-btn", class: "btn", "aria-label": classic ? "Start" : "More", "aria-haspopup": "menu", onclick: toggleStart },
        el("span", { html: icon(classic ? "logo" : "more"), style: { display: "contents" } }), el("span", { class: "label", text: classic ? "Start" : "More" })),
      el("div", { id: "tasks" }));
    const shade = el("div", { id: "start-shade", onclick: () => closeMenus() });
    document.body.append(el("div", { id: "desktop" }), shade, startMenu(), taskbar);
    LOS.applyPrefs();
    renderDesktop();
    renderTasks();
    LOS.on("pocket", () => renderTasks()); // the left menu and the phone tabs list different things
    document.getElementById("start-menu").addEventListener("keydown", (e) => {
      const btns = [...document.querySelectorAll("#start-menu button")];
      const i = btns.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); btns[(i + 1) % btns.length].focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length].focus(); }
    });

    // the start-up screen is part of the Classic look only; the standard look opens straight away
    const showBoot = prefs.theme === "97" && prefs.boot && !sessionStorage.getItem("leopardos-booted");
    const statePromise = LOS.refreshState();
    if (showBoot) {
      const boot = el("div", { id: "boot" },
        el("div", { class: "logo" }, el("span", { html: window.BRAND.flaskOutlined, style: { display: "contents" } }),
          el("div", { class: "name", html: LOS.logoHtml() })),
        el("div", { class: "sub", text: "YOUR WHOLE SHOP, ONE BATCH AT A TIME" }),
        el("div", { class: "bar" }, el("i")),
        el("div", { class: "skip", text: LOS.isPocket() ? "Tap to skip" : "Click to skip" }));
      document.body.append(boot);
      await Promise.race([new Promise((r) => setTimeout(r, 2200)), new Promise((r) => boot.addEventListener("click", r))]);
      boot.remove();
      sessionStorage.setItem("leopardos-booted", "1");
      LOS.sound("start");
    }
    await statePromise;
    if (LOS.state && !LOS.state.terms_accepted) await LOS.askTerms();
    setInterval(() => { if (!document.hidden) LOS.refreshState(); }, 5000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) LOS.refreshState(); });
    LOS.emit("ready", LOS.state);
  };
})();
