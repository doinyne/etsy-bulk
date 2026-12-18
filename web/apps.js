/* History, Control Panel, Help, coming-soon apps, Shut Down, and start-up. */
(function () {
  "use strict";
  const { el, iconEl, plural, when } = LOS;
  const KIND = { apply: "Sent changes", create: "Created drafts", delete: "Deleted listings", error: "Problem report" };

  // ---------------------------------------------------------------- History
  LOS.register("history", { title: "History", short: "History", icon: "history", pin: 4, open: openHistory });
  function openHistory() {
    if (LOS.WM.get("history")) return LOS.WM.get("history").restore();
    const logList = el("div", { class: "listview", style: { flex: "0 0 auto", height: "190px" } });
    const detail = el("div", { class: "listview", style: { flex: "1" } });
    const backups = el("div", { class: "listview", style: { flex: "1" } });
    const activity = el("div", { style: { display: "flex", flexDirection: "column", gap: "6px", height: "100%" } },
      el("div", { class: "hint", text: "Every time something is sent to Etsy, it's recorded here. Click a line to see the details." }),
      logList, detail);
    const backupsPanel = el("div", { style: { display: "flex", flexDirection: "column", gap: "6px", height: "100%" } },
      el("div", { class: "hint", text: "Every download of your shop saves a backup copy, kept for 30 days (the newest is always kept). If you ever need an old title, price or description, it's in one of these files (in the backups folder)." }),
      backups,
      el("div", {}, el("button", { class: "btn", text: "Open my files folder", onclick: () => LOS.api("/api/open-folder", {}).catch(LOS.error) })));
    const tabs = el("div", { class: "tabs" });
    const panel = el("div", { class: "tabpanel", style: { display: "flex", flexDirection: "column" } });
    const show = (name) => {
      tabs.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.textContent === name));
      panel.replaceChildren(name === "Activity" ? activity : backupsPanel);
    };
    ["Activity", "Backups"].forEach((n) => tabs.append(el("button", { text: n, onclick: () => show(n) })));
    show("Activity");
    const w = LOS.WM.open({ id: "history", title: "History", icon: "history", width: 760, height: 560,
      body: el("div", { style: { display: "flex", flexDirection: "column", flex: "1", minHeight: "0" } }, tabs, panel),
      status: ["Loading..."] });

    const table = (heads, rows, onClick) => {
      const t = el("table", {}, el("thead", {}, el("tr", {}, ...heads.map(([hd, wdt]) => el("th", { text: hd, style: wdt ? { width: wdt } : {} })))),
        el("tbody", {}, ...rows.map((r, i) => el("tr", { tabindex: "0", onclick: (e) => { t.querySelectorAll("tr.sel").forEach((x) => x.classList.remove("sel")); e.currentTarget.classList.add("sel"); onClick && onClick(i); },
          onkeydown: (e) => { if (e.key === "Enter") e.currentTarget.click(); } },
          ...r.map((c) => el("td", { text: c, title: c }))))));
      return t;
    };

    async function load() {
      let d;
      try { d = await LOS.api("/api/history"); } catch (e) { return LOS.error(e); }
      if (!d.logs.length) logList.replaceChildren(el("div", { class: "empty", text: "Nothing has been sent to Etsy yet." }));
      else logList.replaceChildren(table([["When", "150px"], ["What", "140px"], ["Result"]],
        d.logs.map((e) => [e.time, KIND[e.kind] || e.kind, e.kind === "error" ? "See details" :
          `${e.ok} ok, ${e.failed} failed` + (e.already ? `, ${e.already} already done` : "")]),
        (i) => openLog(d.logs[i])));
      backups.replaceChildren(d.backups.length ? table([["Downloaded", "180px"], ["File"], ["Size", "90px"]],
        d.backups.map((b) => [b.time, b.name, `${Math.max(1, Math.round(b.size / 1024))} KB`])) :
        el("div", { class: "empty", text: "No backups yet. One is saved every time you download your shop." }));
      w.status([`${plural(d.logs.length, "entry", "entries")}`, `${plural(d.backups.length, "backup")}`]);
      detail.replaceChildren(el("div", { class: "empty", text: "Click a line above to see what happened." }));
    }
    async function openLog(entry) {
      let d;
      try { d = await LOS.api("/api/log/" + encodeURIComponent(entry.name)); } catch (e) { return LOS.error(e); }
      if (d.text) return detail.replaceChildren(el("div", { class: "logbox", style: { height: "100%" }, text: d.text }));
      const title = (id) => LOS.data.byId.get(id)?.title || "";
      detail.replaceChildren(table([["Listing", "110px"], ["Title", "200px"], ["What", "150px"], ["Result", "90px"], ["Details"]],
        d.rows.map((r) => [r.listing_id, title(r.listing_id), r.what, r.result, (r.detail || "").replace(/\s*\[.*\]$/, "")])));
    }
    if (!LOS.data.loaded) LOS.loadListings().catch(() => {});
    load();
    return w;
  }

  // ---------------------------------------------------------------- Control Panel
  LOS.register("control", { title: "Control Panel", short: "Control", icon: "control", pin: 5,
    owns: (id) => ["control", "connection", "ai-accounts", "display", "sounds"].includes(id), open: openControl });
  function openControl() {
    if (LOS.WM.get("control")) return LOS.WM.get("control").restore();
    const item = (ic, label, fn) => el("button", { class: "desk-icon", ondblclick: fn, onkeydown: (e) => { if (e.key === "Enter") fn(); },
      onclick: (e) => { grid.querySelectorAll(".selected").forEach((x) => x.classList.remove("selected")); e.currentTarget.classList.add("selected"); if (LOS.isPocket() || LOS.version() !== "97") fn(); } },
      el("span", { html: icon(ic), style: { display: "contents" } }), el("span", { text: label }));
    const grid = el("div", { class: "cp-grid" },
      item("key", "Etsy Connection", openConnection), item("studio", "AI Accounts", LOS.openAiAccounts), item("display", "Display", openDisplay),
      item("sound", "Sounds", openSounds), item("logo", "About BatchwiseLab", () => LOS.open("about")));
    return LOS.WM.open({ id: "control", title: "Control Panel", icon: "control", width: 470, height: 300,
      body: el("div", { style: { display: "flex", flexDirection: "column", flex: "1" } }, grid),
      status: [LOS.version() !== "97" ? "Choose a setting to change it." : LOS.isPocket() ? "Tap an icon to open it." : "Double-click an icon to open it."] });
  }
  LOS.openConnection = openConnection;
  // a new tab, so reading it doesn't close BatchwiseLab or lose what's been typed
  const PRIVACY_LINK = "<a href='/privacy' target='_blank' rel='noopener'>Privacy policy</a>";
  const TERMS_LINK = "<a href='/terms' target='_blank' rel='noopener'>Terms of use</a>";
  let connectionDraw = null;
  LOS.on("state", (st) => { if (connectionDraw && LOS.WM.get("connection")) connectionDraw(st); });

  function openConnection() {
    if (LOS.WM.get("connection")) return LOS.WM.get("connection").restore();
    const info = el("div", { class: "form" });
    const key = el("input", { type: "text", style: { width: "100%" }, placeholder: "e.g. 1aa2bb33cc44dd55ee66ff77" });
    const secret = el("input", { type: "password", style: { width: "100%" } });
    const keysBox = el("fieldset", {}, el("legend", { text: "1. Your Etsy app keys" }),
      el("div", { class: "hint", style: { marginBottom: "6px" }, html:
        "Make a free <b>Seller App</b> at etsy.com/developers (signed in as your shop), add the callback URL " +
        "<b class='selectable'>http://localhost:3003/oauth/redirect</b>, then copy its two keys here." }),
      el("div", { class: "form" }, el("label", { text: "Keystring:" }), key, el("label", { text: "Shared Secret:" }), secret,
        el("span"), el("div", {}, el("button", { class: "btn", text: "Save keys", onclick: saveKeys }))));
    const signBtn = el("button", { class: "btn default", text: "Sign in to Etsy", onclick: signIn });
    const dlBtn = el("button", { class: "btn", text: "Download my shop", onclick: () => LOS.downloadShop() });
    const privacy = el("div", { class: "hint", style: { marginTop: "8px" }, html:
      `By connecting, BatchwiseLab will store a copy of your shop's listings ${LOS.state?.hosted ? "on its server" : "on this computer"}. ${PRIVACY_LINK}<br><br>${LOS.h(LOS.ETSY_NOTICE)}` });
    const body = el("div", { style: { display: "flex", flexDirection: "column", gap: "6px" } },
      el("fieldset", {}, el("legend", { text: "Status" }), info),
      keysBox,
      el("fieldset", {}, el("legend", { text: "2. Sign in, then download your shop" }),
        el("div", { class: "hint", style: { marginBottom: "6px" }, text: "Signing in opens Etsy in your browser. Click Allow access there, then come back to this window." }),
        el("div", { class: "row" }, signBtn, dlBtn), privacy));
    const w = LOS.WM.open({ id: "connection", title: "Etsy Connection", icon: "key", width: 560, body, resizable: false });

    function draw(st) {
      if (!st) return;
      const rows = [
        ["Mode", st.demo ? "Practice mode: a pretend shop with 447 listings. Nothing goes to the real Etsy." : "Your real Etsy shop"],
        ["Shop", st.shop_name || "(not downloaded yet)"],
        ["Keys", st.configured ? "Saved" : "Not set up yet"],
        ["Signed in", st.signed_in ? "Yes" : "No"],
        ["Last download", when(st.exported_at)],
        ["Files folder", st.folder],
      ];
      info.replaceChildren(...rows.flatMap(([k, v]) => [el("label", { text: k + ":" }), el("div", { class: "selectable", text: v })]),
        el("span"), el("div", {}, el("button", { class: "btn small", text: "Open folder", onclick: () => LOS.api("/api/open-folder", {}).catch(LOS.error) })));
      [key, secret].forEach((x) => (x.disabled = st.demo));
      keysBox.querySelector("button").disabled = st.demo;
      signBtn.disabled = !st.configured;
      dlBtn.disabled = !st.signed_in;
    }
    async function saveKeys() {
      try { await LOS.api("/api/keys", { keystring: key.value, shared_secret: secret.value }); key.value = secret.value = "";
        LOS.msgBox({ icon: "info", text: "Keys saved. Next, click Sign in to Etsy." }); draw(await LOS.refreshState()); }
      catch (e) { LOS.error(e); }
    }
    async function signIn() {
      await LOS.runJob("/api/signin", {}, { title: "Sign in to Etsy", flyFrom: "computer", flyTo: "key",
        verb: "Etsy has opened in your browser. Click Allow access there, then come back here.",
        describe: () => el("div", { class: "note", text: "Signed in. Next, download your shop." }) });
      draw(await LOS.refreshState());
    }
    connectionDraw = draw;
    draw(LOS.state);
    return w;
  }

  function openDisplay() {
    if (LOS.WM.get("display")) return LOS.WM.get("display").restore();
    const p = LOS.prefs;
    const names = { aurora: "Aurora", teal: "Teal", navy: "Midnight", plum: "Plum", olive: "Olive", slate: "Slate", leopard: "Leopard", clouds: "Sky" };
    const looks = {
      aurora: "radial-gradient(circle at 20% 20%, #ff9f1c, transparent 60%), radial-gradient(circle at 80% 80%, #22d3c5, transparent 60%), #6d3bff",
      leopard: "radial-gradient(circle at 30% 40%, #3a2208 0 3px, transparent 4px) 0 0/12px 12px, #d9a441",
      clouds: "linear-gradient(#3a7bd5, #9cc9f5)",
    };
    const markWall = () => sw.querySelectorAll(".swatch").forEach((b) => b.classList.toggle("on", b.dataset.wall === LOS.wall()));
    const sw = el("div", { class: "swatches" }, ...Object.entries(LOS.WALLS).map(([k, v]) => el("button", {
      class: "swatch", title: names[k], "aria-label": names[k], "data-wall": k,
      onclick: () => { p.wall = k; LOS.savePrefs(); markWall(); } },
      el("div", { style: { background: looks[k] || v } }))));
    markWall();
    // Look: the standard one (still "26" in saved preferences) or the classic 97 one.
    // Colours (standard look only): light, dark, or whatever the device is set to.
    const modeRadio = (value, label) => el("label", { class: "row", style: { gap: "4px", marginBottom: "4px" } },
      el("input", { type: "radio", name: "los-mode", value, checked: (p.modeChosen ? p.mode : "light") === value,
        onchange: () => { p.mode = value; p.modeChosen = true; LOS.savePrefs(); } }), label);
    const themeRadio = (value, label) => el("label", { class: "row", style: { gap: "4px", marginBottom: "4px" } },
      el("input", { type: "radio", name: "los-theme", value, checked: LOS.version() === value,
        onchange: () => { p.theme = value; p.themeChosen = true; LOS.savePrefs(); location.reload(); } }), label); // every icon and the menu change
    const large = el("input", { type: "checkbox", checked: p.large, onchange: () => { p.large = large.checked; LOS.savePrefs(); } });
    const boot = el("input", { type: "checkbox", checked: p.boot, onchange: () => { p.boot = boot.checked; LOS.savePrefs(); } });
    return LOS.WM.open({ id: "display", title: "Display Properties", icon: "display", width: 420, resizable: false,
      body: el("div", {},
        el("fieldset", {}, el("legend", { text: "Look" }),
          themeRadio("26", "Standard: the BatchwiseLab look"),
          themeRadio("97", "Classic: the grey 1990s desktop")),
        LOS.version() === "26" ? el("fieldset", {}, el("legend", { text: "Colours" }),
          modeRadio("light", "Light"),
          modeRadio("dark", "Dark"),
          modeRadio("auto", "Match my device")) : null,
        // the desktop's wallpaper only shows in the Classic look
        LOS.version() === "97" ? el("fieldset", {}, el("legend", { text: "Wallpaper" }), sw) : null,
        el("fieldset", {}, el("legend", { text: "Comfort" }),
          el("div", {}, el("label", {}, large, "Large text (easier to read)")),
          LOS.version() === "97" ? el("div", { style: { marginTop: "6px" } }, el("label", {}, boot, "Show the start-up screen")) : null),
        el("div", { class: "buttons" }, el("button", { class: "btn default", text: "OK", onclick: () => LOS.WM.get("display").close() }))) });
  }

  function openSounds() {
    if (LOS.WM.get("sounds")) return LOS.WM.get("sounds").restore();
    const p = LOS.prefs;
    const on = el("input", { type: "checkbox", checked: p.sound, onchange: () => { p.sound = on.checked; LOS.savePrefs(); } });
    return LOS.WM.open({ id: "sounds", title: "Sounds", icon: "sound", width: 360, resizable: false,
      body: el("div", {}, el("label", {}, on, "Play sounds"),
        el("div", { class: "row", style: { marginTop: "10px" } }, ...["start", "done", "ding", "error"].map((s) =>
          el("button", { class: "btn small", text: "▶ " + s, onclick: () => LOS.sound(s) }))),
        el("div", { class: "buttons" }, el("button", { class: "btn default", text: "OK", onclick: () => LOS.WM.get("sounds").close() }))) });
  }

  // ---------------------------------------------------------------- coming soon
  const soon = {
    trends: ["Trends", "trends", "See what people are searching for, so you know which prints to make next."],
    orders: ["Orders", "orders", "Send orders straight to your print partner and track them."],
  };
  for (const [id, [title, ic, text]] of Object.entries(soon)) {
    LOS.register(id, { title, icon: ic, start: true, soon: true, side: id === "trends" ? 3 : 4, open: () => id === "trends" && LOS.state && LOS.state.demo ? LOS.openTrends() : LOS.WM.get(id) ? LOS.WM.get(id).restore() :
      LOS.WM.open({ id, title, icon: ic, width: 400, resizable: false,
        body: el("div", {}, el("div", { class: "msg" }, iconEl(ic), el("div", {},
          el("p", { html: `<b>${LOS.h(title)}</b> is coming soon.` }), el("p", { text }))),
          el("div", { class: "buttons" }, el("button", { class: "btn default", text: "OK", onclick: () => LOS.WM.get(id).close() }))) }) });
  }

  // ---------------------------------------------------------------- Help
  const TOPICS = {
    start: ["Getting started", [
      "BatchwiseLab works on a copy of your shop. Download your shop (My Shop > File > Download my shop again), make your changes, then send them from Review Changes.",
      "Nothing goes to Etsy until you click Send in Review Changes, and you always see the changes first.",
      "First time? Open Control Panel > Etsy Connection to add your Etsy app keys and sign in.",
      "The bar at the bottom holds your five everyday programs: My Shop, Review Changes, Add Listings, History and Control Panel. Start has everything else, plus a list of open windows you can switch between or close."]],
    shop: ["My Shop", [
      "Every listing is a row. Click a row to select it; Ctrl+click (Cmd+click on a Mac) or Shift+click to select several; use the tick boxes too.",
      "Double-click a listing (or press Enter) to open it and change its title, description, tags, section, prices and stock.",
      "In an open listing, the Photos tab shows its photos and lets you add more. Like any change, new photos go to Etsy when you send them.",
      "Status always shows what the listing is on Etsy now. A draft stays Draft until you send it and Etsy accepts it.",
      "Press F2 to rename a listing's title right in the list.",
      "A pencil (✎) means the listing has changes you haven't sent yet. A warning sign (⚠) means something needs fixing before Etsy will accept it."]],
    bulk: ["Changing many listings at once", [
      "Select listings in My Shop, then use the toolbar or the Actions menu: change prices (by %, by £, or to an exact price, with rounding), set stock, find and replace, add or remove tags, edit descriptions, move to an existing section, hide or make live.",
      "Edit descriptions (the Text button) lists wording the selected listings already share, such as an old offer. Tick a line to take it out of every listing that has it, add new text at the start or end, then check each description and type in any you want to change yourself.",
      "Each one shows a preview of exactly what will change before anything is added."]],
    send: ["Review and send", [
      "Review Changes lists every change, old value crossed out and new value in green. Click undo to drop a single change.",
      "Problems (for example a title that's too long) are listed at the top with a Fix button. They're skipped until fixed.",
      "If Etsy turns a change down, press Fix next to it to open the listing. For example, a draft needs a photo before it can go live: add one, press OK, then send again.",
      "If a listing was changed on Etsy after your download, it's skipped so the newer change isn't overwritten. Download your shop again: your change is kept, and Review Changes asks which one to use.",
      "BatchwiseLab gets a fresh copy of your shop every few hours while you're using it, because Etsy doesn't allow older copies to be shown. Changes you haven't sent are kept."]],
    add: ["Adding listings", [
      "Open Add Listings and choose how to start.",
      "Start from scratch: add photos, a title, a description, tags, sizes and prices on one page. Delivery, category and the other shop details are filled in from your shop, and your choices are remembered for next time.",
      "Copy one of my listings: best for several similar prints. Pick a listing, and the new ones copy its sizes, prices, delivery and print partner.",
      "Delivery profiles, processing times and print partners have to be set up on Etsy first.",
      "Drop in photos (one new listing per photo), add titles, descriptions and tags, then create them. They're made as drafts, which cost nothing until you publish them.",
      "To use pictures you keep in the Library, press From Library. If one is print sized, the listing gets a smaller copy (2000 pixels on its short side); the original stays as it is in the Library."]],
    library: ["Library", [
      "Library is in the Start menu. It keeps the files you print from: pictures, design files (PDF, PSD, AI and more), text and fonts. Each file can be up to 200 MB and is kept exactly as you added it.",
      "Press Add files, or drag files onto the window. Press New text to write something, such as a quote for a print.",
      "Open a picture to see how big it can be printed and still look sharp.",
      "Keep your own copy of important artwork too. Deleting a file from the Library can't be undone."]],
    studio: ["Design Studio", [
      "Design Studio is in the Start menu. Choose A picture or Some text, describe what you want, and an AI makes it for you.",
      "Some text writes sayings, poems, titles and listing descriptions. Open one to change the wording, save it to the Library, or press Put it in a picture to turn it into a print. Check the spelling in the finished picture: AIs sometimes get letters wrong.",
      "Press AI Accounts to connect an AI company you have an account with. You paste in a key from their website, and they charge you directly. Set a spending limit there if you can.",
      "Press Improve my words to turn a rough idea for a picture into a fuller description, then check it and change anything you like. Claude can write but can't make pictures, so for those you need one of the others.",
      "Everything you make waits in Design Studio, even if you close it. Save the ones you like to the Library, and throw the rest away.",
      "Open a picture to see how big it prints. Most AI pictures are too small for large prints, so choose the biggest size offered for artwork you plan to sell.",
      "Etsy asks you to say in your listing when AI helped make the artwork. The Library remembers which pictures were made with AI."]],
    delete: ["Deleting", [
      "Select listings in My Shop and choose Delete. You'll be offered Hide instead, which keeps the listing so you can bring it back.",
      "To delete for good, type the confirmation shown (for example DELETE 3). Deleted listings can't be restored on Etsy."]],
    trouble: ["If something goes wrong", [
      "Every action is recorded in History. Failed changes stay in Review Changes so you can try again.",
      "If Etsy says your sign-in has expired, open Control Panel > Etsy Connection and sign in again.",
      "If you see 'Something unexpected went wrong', email us the problem report (in History, or the logs folder)."]],
    support: ["Contact us", ["Email us with any question or problem. Say what you were doing and what happened, and add a screenshot if you can. Never send passwords or keys.",
      "Etsy doesn't provide support for BatchwiseLab."], () => el("p", {}, "Email: ", LOS.supportLink())],
  };
  // ---------------------------------------------------------------- Report a Bug
  // Anonymous: only what's typed, which program was open and phone or computer are sent (etsy_bugs.py).
  LOS.register("bugs", { title: "Report a Bug", icon: "bug", start: true, open: openBugs });
  function openBugs() {
    if (LOS.WM.get("bugs")) return LOS.WM.get("bugs").restore();
    const top = LOS.WM.top && !LOS.WM.top.modal ? LOS.WM.top.title : "";
    const what = el("textarea", { id: "bug-what", rows: 6, maxlength: 4000, autofocus: true, style: { width: "100%" },
      placeholder: "e.g. When I press Send, the page goes blank." });
    const doing = el("textarea", { id: "bug-doing", rows: 4, maxlength: 4000, style: { width: "100%" },
      placeholder: "e.g. I'd changed the price of three listings in My Shop." });
    const send = el("button", { class: "btn default", text: "Send report", onclick: submit });
    const page = el("div", { class: "page roomy", style: { maxWidth: "640px", display: "flex", flexDirection: "column", gap: "22px" } },
      el("p", { style: { margin: 0 }, text: "Something not working? Tell us what happened and we'll look into it." }),
      el("div", { class: "form" },
        el("label", { for: "bug-what", text: "What went wrong?" }), what,
        el("label", { for: "bug-doing", text: "What were you doing just before? (optional)" }), doing),
      el("p", { style: { margin: 0, color: "var(--muted)" }, text: "Reports are anonymous. We don't see your name, shop, email or " +
        "internet address. We only see what you type here, which program was open" + (top ? ` (${top})` : "") +
        ", and whether you're on a phone or a computer. Please don't type passwords or personal details." }),
      el("div", { class: "buttons", style: { justifyContent: "flex-start", marginTop: 0 } }, send));
    async function submit() {
      if (!what.value.trim()) { LOS.focus(what); return LOS.msgBox({ title: "Report a Bug", icon: "info", text: "Please say what went wrong first." }); }
      send.disabled = true;
      try {
        await LOS.api("/api/bug", { what: what.value, doing: doing.value, program: top, device: LOS.isPocket() ? "phone" : "computer" });
        page.replaceChildren(el("p", { style: { margin: 0, fontSize: "1.1em", fontWeight: 600 }, text: "Thank you. Your report has been sent." }),
          el("p", { style: { margin: 0 }, text: "We read every one. You won't get a reply, because we don't know who sent it." }),
          el("div", { class: "buttons", style: { justifyContent: "flex-start", marginTop: 0 } },
            el("button", { class: "btn", text: "Close", onclick: () => LOS.WM.get("bugs").close() })));
      } catch (e) { send.disabled = false; LOS.error(e, "Report a Bug"); }
    }
    return LOS.WM.open({ id: "bugs", title: "Report a Bug", icon: "bug", width: 560, height: 560, body: page });
  }

  LOS.register("help", { title: "Help", icon: "help", start: true, open: openHelp });
  function openHelp(topic) {
    const existing = LOS.WM.get("help");
    if (existing) { existing.restore(); if (typeof topic === "string") existing.show(topic); return existing; }
    const list = el("div", { class: "listview" });
    const text = el("div", { class: "words sunken selectable" });
    const show = (k) => {
      const [title, paras, more] = TOPICS[k] || TOPICS.start;
      text.replaceChildren(el("h2", { text: title, style: { marginTop: "0" } }), ...paras.map((p) => el("p", { text: p })), ...(more ? [more()] : []));
      LOS.toTop(text);
      list.querySelectorAll("tr").forEach((tr) => tr.classList.toggle("sel", tr.dataset.k === k));
    };
    list.append(el("table", {}, el("tbody", {}, ...Object.entries(TOPICS).map(([k, [t]]) =>
      el("tr", { "data-k": k, tabindex: "0", onclick: () => show(k), onkeydown: (e) => { if (e.key === "Enter") show(k); } },
        el("td", { class: "icon-text", html: icon("help") + LOS.h(t) }))))));
    const w = LOS.WM.open({ id: "help", title: "BatchwiseLab Help", icon: "help", width: 680, height: 440,
      body: el("div", { class: "help" }, list, text) });
    w.show = show;
    show(typeof topic === "string" ? topic : "start");
    return w;
  }

  LOS.register("about", { title: "About BatchwiseLab", icon: "logo", start: true, open: () => LOS.msgBox({ title: "About BatchwiseLab", icon: "logo",
    html: `<p class='about-name'>${LOS.logoHtml()}</p>` +
      "<p>Your whole shop, one batch at a time.</p>" +
      `<p>Listings available: ${LOS.h(LOS.state?.listing_count ?? 0)}<br>Mode: ${LOS.state?.demo ? "practice (pretend shop)" : "your real Etsy shop"}</p>` +
      `<p class='hint'>Edits are saved ${LOS.state?.hosted ? "on the BatchwiseLab server" : "on this computer"} and only sent to Etsy when you say so.</p>` +
      `<p>Help and support: ${LOS.supportLink().outerHTML}</p>` +
      `<p>${TERMS_LINK} &nbsp; ${PRIVACY_LINK}</p>` +
      `<p class='hint'>${LOS.h(LOS.ETSY_NOTICE)}</p>` }) });

  // ---------------------------------------------------------------- Shut Down
  LOS.register("shutdown", { title: "Shut Down", icon: "shutdown", open: async () => {
    const r1 = el("input", { type: "radio", name: "sd", checked: true });
    const r2 = el("input", { type: "radio", name: "sd" });
    const ans = await LOS.msgBox({ title: "Shut Down BatchwiseLab", icon: "shutdown", buttons: ["OK", "Cancel"], cancel: "Cancel",
      body: el("div", {}, el("p", { text: "What do you want to do?" }),
        el("div", {}, el("label", {}, r1, "Shut down BatchwiseLab")), el("div", { style: { marginTop: "4px" } }, el("label", {}, r2, "Restart BatchwiseLab")),
        LOS.state?.pending_listings ? el("p", { class: "hint", text: "Your unsent changes are kept. They'll be waiting next time." }) : null) });
    if (ans !== "OK") return;
    if (r2.checked) { sessionStorage.removeItem("leopardos-booted"); return location.reload(); }
    LOS.sound("bye");
    try { await LOS.api("/api/quit", {}); } catch (e) { /* already gone */ }
    document.body.replaceChildren(el("div", { id: "goodbye" },
      el("p", { html: "BatchwiseLab has shut down.<br>It's now safe to close this browser tab." })));
  } });

  // ---------------------------------------------------------------- start-up
  LOS.on("ready", async (st) => {
    if (!st) return LOS.error(new Error("BatchwiseLab couldn't start its helper program."));
    if (!st.configured || !st.signed_in) {
      openConnection();
      LOS.msgBox({ title: "Welcome to BatchwiseLab", icon: "logo",
        text: "Welcome! To get started, connect BatchwiseLab to your Etsy shop: add your Etsy app keys, then sign in." });
      return;
    }
    if (!st.exported_at) {
      const ans = await LOS.msgBox({ title: "Welcome to BatchwiseLab", icon: "logo",
        text: (st.demo ? "You're in practice mode, with a pretend shop of 447 listings. Nothing you do here touches the real Etsy.\n\n" : "") +
          "First, download your shop so BatchwiseLab has a copy to work on. It takes about 2 minutes.",
        buttons: ["Download my shop", "Later"] });
      if (ans === "Download my shop") await LOS.downloadShop();
    }
    // no window opens by itself: you start at a clear desktop and pick a program
    if (st.demo && !sessionStorage.getItem("leopardos-demo-tip")) {
      sessionStorage.setItem("leopardos-demo-tip", "1");
      LOS.msgBox({ title: "Practice mode", icon: "info",
        text: "This is a pretend shop, so play as much as you like: change prices, send changes, add and delete listings. Nothing touches the real Etsy." });
    }
  });
})();
