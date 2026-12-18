/* My Shop: the listings explorer, listing properties, and bulk actions. */
(function () {
  "use strict";
  const { el, h, iconEl, money, plural, when } = LOS;

  const STATUS = { active: "Live", draft: "Draft", inactive: "Hidden", expired: "Expired", sold_out: "Sold out" };
  const TITLE_MAX = 140, TAGS_MAX = 13, TAG_LEN = 20;

  // ---------------------------------------------------------------- data
  LOS.data = { listings: [], byId: new Map(), sections: [], exported_at: null, loaded: false };
  LOS.loadListings = async function () {
    let d = await LOS.api("/api/listings");
    if (d.due && await LOS.freshen()) d = await LOS.api("/api/listings");
    for (const l of d.listings) {
      const prices = l.variations.map((v) => +v.price).filter((n) => !isNaN(n));
      l.minPrice = prices.length ? Math.min(...prices) : 0;
      l.maxPrice = prices.length ? Math.max(...prices) : 0;
      l.sizes = l.variations.filter((v) => v.variation).length;
      l.stock = l.variations.filter((v) => v.is_enabled).reduce((a, v) => a + (+v.quantity || 0), 0);
    }
    Object.assign(LOS.data, d, { byId: new Map(d.listings.map((l) => [l.listing_id, l])), loaded: true });
    LOS.emit("listings", LOS.data);
    return LOS.data;
  };
  LOS.on("data-changed", () => LOS.loadListings().catch(() => {}));
  LOS.priceText = (l) => !l.variations.length ? "-" :
    l.minPrice === l.maxPrice ? money(l.minPrice) : `${money(l.minPrice)} - ${money(l.maxPrice)}`;
  LOS.STATUS = STATUS;
  /** A listing's status on Etsy. l.state is the one asked for, which may not have been sent or accepted. */
  const onEtsy = (l) => l.original_state || l.state;

  /** Save edits (they become pending changes, nothing goes to Etsy yet). */
  LOS.saveEdits = async function (payload) {
    await LOS.api("/api/edits", payload);
    await LOS.loadListings();
    LOS.refreshState();
  };

  /** What a download did to changes that haven't been sent. */
  function downloadResult(job) {
    const r = job.result || {}, lost = r.lost || [];
    return el("div", { class: "job-notes" },
      el("div", { class: "note", text: `Done: ${plural(r.listings || 0, "listing")} downloaded. A backup was saved too.` +
        (r.kept ? ` Your ${plural(r.kept, "unsent change")} ${r.kept === 1 ? "was" : "were"} kept.` : "") }),
      r.conflicts ? el("div", { class: "note warn", text: `${plural(r.conflicts, "thing")} you changed ${r.conflicts === 1 ? "was" : "were"} also changed on Etsy. Open Review Changes to choose which to keep.` }) : null,
      lost.length ? el("div", { class: "note warn" }, el("p", { text: "Some changes couldn't be kept:" }),
        ...lost.map((line) => el("p", { class: "selectable", text: line }))) : null);
  }
  const DOWNLOAD = { title: "Downloading your shop", verb: "Downloading listings, prices and sizes from Etsy...",
    flyFrom: "globe", flyTo: "computer", describe: downloadResult };
  LOS.downloadShop = () => LOS.runJob("/api/refresh", {}, DOWNLOAD);

  // Etsy doesn't allow listings to be shown once the copy is 6 hours old, so a fresh one is
  // fetched before then (the server decides when it's due). Unsent changes are kept.
  let freshening = null, retryAfter = 0;
  LOS.freshen = function () {
    if (freshening) return freshening;
    if (Date.now() < retryAfter || (LOS.state && !LOS.state.signed_in)) return Promise.resolve(false);
    freshening = LOS.runJob("/api/refresh", { auto: true }, { ...DOWNLOAD,
      title: "Getting the latest from Etsy",
      verb: "Your copy of the shop is a few hours old, so we're getting a fresh one. Changes you haven't sent are kept.",
      closeWhen: (job) => !(job.result || {}).conflicts && !((job.result || {}).lost || []).length,
    }).then((job) => {
      const ok = !!job && job.status === "done";
      retryAfter = ok ? 0 : Date.now() + 15 * 60000; // don't keep asking while Etsy can't be reached
      return ok;
    }).finally(() => { freshening = null; });
    return freshening;
  };
  /** Shown in place of listings when the copy is too old and a fresh one couldn't be fetched. */
  LOS.staleNote = () => {
    const n = (LOS.state || {}).pending_listings;
    return [el("p", { text: "Your copy of the shop is too old to show." }),
      el("p", { class: "hint", text: "Etsy asks us to show listings only if they were fetched in the last 6 hours." +
        (n ? ` Your unsent changes on ${plural(n, "listing")} are safe.` : "") }),
      el("button", { class: "btn big", onclick: () => LOS.downloadShop() }, "Get the latest from Etsy")];
  };
  LOS.on("state", (st) => {
    if (!st.due || document.hidden || freshening || (st.job && st.job.status === "running")) return;
    const wins = [...LOS.WM.wins.values()];
    if (wins.some((w) => w.modal)) return; // wait until they've finished with the dialog
    if (!wins.some((w) => /^(shop|review|wizard|history|props-)/.test(w.id))) return void (LOS.data.loaded = false);
    if (Date.now() >= retryAfter || (st.stale && !LOS.data.stale)) LOS.loadListings().catch(() => {});
  });

  // ---------------------------------------------------------------- My Shop window
  LOS.register("shop", { title: "My Shop", short: "My Shop", icon: "shop", pin: 1, owns: (id) => id === "shop" || id.startsWith("props-"), open: openShop });
  let shopView = null; // the open My Shop window's render functions
  LOS.on("listings", () => { if (shopView && LOS.WM.get("shop")) shopView.render(); });
  LOS.on("state", () => { if (shopView && LOS.WM.get("shop") && LOS.data.loaded) shopView.paint(); });

  function openShop(preset) {
    const existing = LOS.WM.get("shop");
    if (existing) {
      existing.restore();
      if (preset && existing.applyPreset) existing.applyPreset(preset);
      return existing;
    }
    const view = { q: "", status: "", section: "", changed: false, problems: false, missingTags: false,
      sort: { key: "title", dir: 1 }, sel: new Set(), cursor: -1, anchor: -1, rows: [] };
    Object.assign(view, preset || {});

    const search = el("input", { type: "search", placeholder: "Find in titles, tags, SKUs...", style: { width: "230px" },
      oninput: () => { view.q = search.value.trim().toLowerCase(); render(); } });
    const statusSel = el("select", { onchange: () => { view.status = statusSel.value; render(); } },
      el("option", { value: "", text: "All statuses" }),
      ...Object.entries(STATUS).map(([k, v]) => el("option", { value: k, text: v })));
    const sectionSel = el("select", { onchange: () => { view.section = sectionSel.value; render(); }, style: { maxWidth: "150px" } });
    const changedBox = el("input", { type: "checkbox", onchange: () => { view.changed = changedBox.checked; render(); } });
    // On a phone the column headers are hidden, so sorting moves into a drop-down.
    const SORTS = [["title:1", "Title A-Z"], ["title:-1", "Title Z-A"], ["price:1", "Price: low to high"],
      ["price:-1", "Price: high to low"], ["state:1", "Status"], ["stock:1", "Stock: lowest first"],
      ["flag:-1", "Changes and problems first"]];
    const sortSel = el("select", { onchange: () => {
      const [key, dir] = sortSel.value.split(":");
      view.sort = { key, dir: +dir }; render();
    } }, ...SORTS.map(([v, t]) => el("option", { value: v, text: t })));

    const tool = (ic, label, action, needsSel = true, title) => {
      const b = el("button", { class: "btn tool", title: title || label, onclick: action }, iconEl(ic), el("span", { text: label }));
      if (needsSel) b.dataset.needsSel = "1";
      return b;
    };
    const toolbar = el("div", { class: "toolbar" },
      tool("props", "Open", () => openSelected(), true, "Open the selected listing (Enter)"),
      el("span", { class: "sep" }),
      tool("price", "Prices", () => bulk("prices")), tool("stock", "Stock", () => bulk("stock")),
      tool("find", "Replace", () => bulk("replace"), true, "Find and replace"),
      tool("tags", "Tags", () => bulk("tags")), tool("text", "Text", () => bulk("text"), true, "Edit descriptions"),
      tool("section", "Section", () => bulk("section"), true, "Move to an existing section"),
      tool("live", "Live", () => bulk("live"), true, "Make live"), tool("hide", "Hide", () => bulk("hide")),
      tool("trash", "Delete", () => deleteDialog(selected())),
      el("span", { class: "sep" }),
      tool("download", "Download", () => LOS.downloadShop(), false, "Download my shop again from Etsy"));
    // phones hide the column headings, so the select-all box gets a line of its own
    const pocketAll = { box: el("input", { type: "checkbox", onchange: (e) => (e.target.checked ? selectAll() : (view.sel.clear(), paint())) }),
      text: el("span", { text: "Select all" }) };
    pocketAll.label = el("label", { class: "field pocket-only select-all" }, pocketAll.box, pocketAll.text);
    const filters = el("div", { class: "toolbar filters" },
      el("label", { class: "field find" }, el("span", { class: "desktop-only", text: "Find:" }), search),
      el("label", { class: "field" }, el("span", { class: "desktop-only", text: "Show:" }), statusSel),
      el("label", { class: "field" }, el("span", { class: "desktop-only", text: "Section:" }), sectionSel),
      el("label", { class: "field pocket-only" }, sortSel),
      el("label", { class: "field desktop-only" }, changedBox, "Only unsent changes"),
      pocketAll.label);

    const thead = el("thead");
    const tbody = el("tbody");
    const table = el("table", {}, el("colgroup"), thead, tbody);
    const list = el("div", { class: "listview shoplist", tabindex: "0", "aria-label": "Listings" }, table);
    const empty = el("div", { class: "empty hidden" });
    list.append(empty);

    const menu = [
      { label: "File", items: () => [
        { label: "Download my shop again...", icon: "download", action: () => LOS.downloadShop() },
        { label: "Open my files folder", icon: "folder", action: () => LOS.api("/api/open-folder", {}).catch(LOS.error) },
        "-", { label: "Close", action: () => w.close() }] },
      { label: "Edit", items: () => [
        { label: "Select all", key: "Ctrl+A", action: () => selectAll() },
        { label: "Select none", action: () => { view.sel.clear(); paint(); } },
        { label: "Invert selection", action: () => { view.rows.forEach((l) => view.sel.has(l.listing_id) ? view.sel.delete(l.listing_id) : view.sel.add(l.listing_id)); paint(); } },
        "-",
        { label: "Rename title", key: "F2", disabled: view.sel.size !== 1, action: () => rename() },
        { label: "Open listing", key: "Enter", icon: "props", disabled: !view.sel.size, action: () => openSelected() }] },
      { label: "View", items: () => [
        { label: "All listings", action: () => setFilter({ status: "", changed: false, problems: false, missingTags: false }) },
        { label: "Live listings", action: () => setFilter({ status: "active" }) },
        { label: "Drafts", action: () => setFilter({ status: "draft" }) },
        { label: "Hidden listings", action: () => setFilter({ status: "inactive" }) },
        "-",
        { label: (view.changed ? "✓ " : "") + "Only unsent changes", action: () => setFilter({ changed: !view.changed }) },
        { label: (view.problems ? "✓ " : "") + "Only listings with problems", action: () => setFilter({ problems: !view.problems }) },
        { label: (view.missingTags ? "✓ " : "") + "Only listings with spare tags", action: () => setFilter({ missingTags: !view.missingTags }) },
        "-", { label: "Refresh", key: "F5", icon: "refresh", action: () => LOS.loadListings() }] },
      { label: "Actions", items: () => {
        const none = !view.sel.size;
        return [
          { label: "Change prices...", icon: "price", disabled: none, action: () => bulk("prices") },
          { label: "Set stock...", icon: "stock", disabled: none, action: () => bulk("stock") },
          { label: "Find and replace...", icon: "find", disabled: none, action: () => bulk("replace") },
          { label: "Add or remove tags...", icon: "tags", disabled: none, action: () => bulk("tags") },
          { label: "Edit descriptions...", icon: "text", disabled: none, action: () => bulk("text") },
          { label: "Move to an existing section...", icon: "section", disabled: none, action: () => bulk("section") },
          "-",
          { label: "Make live...", icon: "live", disabled: none, action: () => bulk("live") },
          { label: "Hide...", icon: "hide", disabled: none, action: () => bulk("hide") },
          "-",
          { label: "Delete...", icon: "trash", disabled: none, action: () => deleteDialog(selected()) }];
      } },
      { label: "Help", items: () => [{ label: "How to use My Shop", icon: "help", action: () => LOS.open("help", "shop") }] },
    ];

    const body = el("div", { style: { display: "flex", flexDirection: "column", flex: "1", minHeight: "0" } }, list);
    const w = LOS.WM.open({ id: "shop", title: "My Shop", icon: "shop", width: 980, height: 600, menu,
      toolbar: el("div", {}, toolbar, filters), body, bodyClass: "flush", status: ["Loading..."] });
    w.applyPreset = (p) => setFilter(p);

    const COLS = [
      { key: "sel", label: "", w: 56, c: true }, { key: "icon", label: "", w: 44, c: true },
      { key: "title", label: "Title", sort: (l) => l.title.toLowerCase() },
      { key: "section", label: "Section", w: 150, sort: (l) => l.section.toLowerCase() },
      { key: "state", label: "Status", w: 96, sort: onEtsy },
      { key: "price", label: "Price", w: 132, num: true, sort: (l) => l.minPrice },
      { key: "sizes", label: "Sizes", w: 64, num: true, sort: (l) => l.sizes },
      { key: "stock", label: "Stock", w: 66, num: true, sort: (l) => l.stock },
      { key: "tags", label: "Tags", w: 64, num: true, sort: (l) => l.tags.length },
      { key: "flag", label: "", w: 40, sort: (l) => (l.problems.length ? 2 : 0) + (l.changed ? 1 : 0) },
    ];
    table.querySelector("colgroup").append(...COLS.map((c) => el("col", { style: c.w ? { width: c.w + "px" } : {} })));
    function header() {
      thead.replaceChildren(el("tr", {}, ...COLS.map((c) => {
        if (c.key === "icon") return null; // the select-all heading spans the box and picture columns, for its words
        const th = el("th", { class: (c.sort ? "sortable" : "") + (c.c ? " c" : "") + (c.key === "sel" ? " sel-head" : ""),
          colspan: c.key === "sel" ? "2" : null, title: c.sort ? "Sort by " + (c.label || "changes") : "" },
          c.key === "sel" ? el("label", { class: "sel-all", onclick: (e) => e.stopPropagation() },
            el("input", { type: "checkbox", checked: view.rows.length && view.rows.every((l) => view.sel.has(l.listing_id)),
              onclick: (e) => { e.stopPropagation(); e.target.checked ? selectAll() : (view.sel.clear(), paint()); } }),
            el("span", { text: "Select all" })) : c.label,
          view.sort.key === c.key ? el("span", { class: "arrow", text: view.sort.dir > 0 ? "▲" : "▼" }) : null);
        if (c.sort) th.onclick = () => { view.sort = { key: c.key, dir: view.sort.key === c.key ? -view.sort.dir : 1 }; render(); };
        return th;
      })));
    }

    function filtered() {
      const L = LOS.data.listings;
      const q = view.q;
      let rows = L.filter((l) =>
        (!view.status || onEtsy(l) === view.status) &&
        (!view.section || (view.section === "(none)" ? !l.section : l.section === view.section)) &&
        (!view.changed || l.changed) && (!view.problems || l.problems.length) &&
        (!view.missingTags || l.tags.length < TAGS_MAX) &&
        (!q || l.title.toLowerCase().includes(q) || l.tags.some((t) => t.toLowerCase().includes(q)) ||
          l.listing_id.includes(q) || l.variations.some((v) => v.sku.toLowerCase().includes(q))));
      const col = COLS.find((c) => c.key === view.sort.key) || COLS[2];
      rows.sort((a, b) => {
        const x = col.sort(a), y = col.sort(b);
        return (x < y ? -1 : x > y ? 1 : 0) * view.sort.dir || a.title.localeCompare(b.title);
      });
      return rows;
    }

    function rowHtml(l, i) {
      const glyph = (name, ch) => (LOS.version() === "97" ? ch : icon(name)); // pixel-era symbols, or line icons
      const flags = (l.problems.length ? `<span class="flag-problem" title="${h(l.problems.join("; "))}">${glyph("warn", "⚠")}</span>` : "") +
        (l.changed ? `<span class="flag-changed" title="Has unsent changes">${glyph("edited", "✎")}</span>` : "");
      const tagsWarn = l.tags.length > TAGS_MAX ? ' style="color:#c00000;font-weight:bold"' : "";
      return `<tr data-i="${i}" data-id="${h(l.listing_id)}" class="${view.sel.has(l.listing_id) ? "sel" : ""}">` +
        `<td class="c"><input type="checkbox" tabindex="-1" aria-label="Select" ${view.sel.has(l.listing_id) ? "checked" : ""}></td>` +
        `<td class="c">${icon(l.type === "download" ? "floppy" : "frame")}</td>` +
        `<td class="t" title="${h(l.title)}">${h(l.title)}</td><td>${h(l.section || "")}</td>` +
        `<td><span class="chip ${h(onEtsy(l))}"${l.state !== onEtsy(l) ? ` title="Changes to ${h(STATUS[l.state] || l.state)} when you send it and Etsy accepts it"` : ""}>${h(STATUS[onEtsy(l)] || onEtsy(l))}</span></td>` +
        `<td class="num">${h(LOS.priceText(l))}</td><td class="num">${l.sizes || "-"}</td>` +
        `<td class="num">${l.stock}</td><td class="num"${tagsWarn}>${l.tags.length}/13</td><td>${flags}</td></tr>`;
    }

    function render() {
      if (!LOS.data.loaded) return;
      const secs = ["", "(none)", ...LOS.data.sections];
      if (sectionSel.options.length !== secs.length + 0) {
        sectionSel.replaceChildren(...secs.map((s) => el("option", { value: s, text: s === "" ? "All sections" : s })));
      }
      sectionSel.value = view.section;
      statusSel.value = view.status;
      changedBox.checked = view.changed;
      const sortKey = `${view.sort.key}:${view.sort.dir}`;
      if (!SORTS.some(([v]) => v === sortKey)) sortSel.append(el("option", { value: sortKey, text: "(sorted by column)" }));
      sortSel.value = sortKey;
      view.rows = filtered();
      const ids = new Set(LOS.data.listings.map((l) => l.listing_id));
      [...view.sel].forEach((id) => { if (!ids.has(id)) view.sel.delete(id); });
      header();
      tbody.innerHTML = view.rows.map(rowHtml).join("");
      const stale = LOS.data.stale, noShop = !LOS.data.exported_at || stale;
      empty.classList.toggle("hidden", !!view.rows.length);
      table.classList.toggle("hidden", noShop);
      empty.replaceChildren();
      if (stale) empty.append(...LOS.staleNote());
      else if (noShop) {
        empty.append(el("p", { text: "Your shop hasn't been downloaded yet." }),
          el("p", { class: "hint", text: "Download it once to see all your listings here. It takes about 2 minutes." }),
          el("button", { class: "btn big", onclick: () => LOS.downloadShop() }, "Download my shop"));
      } else if (!view.rows.length) {
        empty.append(el("p", { text: "No listings match what you're looking for." }),
          el("button", { class: "btn", onclick: () => { search.value = ""; setFilter({ q: "", status: "", section: "", changed: false, problems: false, missingTags: false }); } }, "Show all listings"));
      }
      paint();
    }

    function paint() {
      tbody.querySelectorAll("tr").forEach((tr) => {
        const on = view.sel.has(tr.dataset.id);
        tr.classList.toggle("sel", on);
        tr.querySelector("input").checked = on;
      });
      const all = thead.querySelector("input");
      if (all) all.checked = view.rows.length > 0 && view.rows.every((l) => view.sel.has(l.listing_id));
      pocketAll.box.checked = view.rows.length > 0 && view.rows.every((l) => view.sel.has(l.listing_id));
      pocketAll.box.indeterminate = view.sel.size > 0 && !pocketAll.box.checked;
      pocketAll.text.textContent = view.sel.size ? `${view.sel.size} of ${view.rows.length} selected` : `Select all ${view.rows.length}`;
      toolbar.querySelectorAll("[data-needs-sel]").forEach((b) => (b.disabled = !view.sel.size));
      const st = LOS.state || {};
      w.status([
        `${plural(view.rows.length, "listing")} shown of ${LOS.data.listings.length}`,
        `${view.sel.size} selected`,
        `Downloaded: ${when(LOS.data.exported_at)}`,
        st.pending_listings ? `${LOS.version() === "97" ? "✎ " : ""}${plural(st.pending_listings, "listing")} with unsent changes` : "No unsent changes",
      ]);
    }

    function setFilter(p) {
      Object.assign(view, p);
      if ("q" in p) search.value = p.q;
      render();
    }
    function selected() { return LOS.data.listings.filter((l) => view.sel.has(l.listing_id)); }
    function selectAll() { view.rows.forEach((l) => view.sel.add(l.listing_id)); paint(); }
    function openSelected() { selected().slice(0, 8).forEach((l) => openProps(l.listing_id)); }
    function bulk(kind) { const s = selected(); if (s.length) kind === "text" ? LOS.editDescriptions(s) : bulkDialog(kind, s); }

    function focusRow(i, extend, toggle) {
      if (!view.rows.length) return;
      i = Math.max(0, Math.min(view.rows.length - 1, i));
      const id = view.rows[i].listing_id;
      if (extend && view.anchor >= 0) {
        view.sel.clear();
        const [a, b] = [Math.min(view.anchor, i), Math.max(view.anchor, i)];
        for (let k = a; k <= b; k++) view.sel.add(view.rows[k].listing_id);
      } else if (toggle) {
        view.sel.has(id) ? view.sel.delete(id) : view.sel.add(id);
        view.anchor = i;
      } else {
        view.sel.clear(); view.sel.add(id); view.anchor = i;
      }
      view.cursor = i;
      paint();
      const tr = tbody.children[i];
      if (tr) tr.scrollIntoView({ block: "nearest" });
    }

    tbody.addEventListener("click", (e) => {
      const tr = e.target.closest("tr");
      if (!tr) return;
      const i = +tr.dataset.i;
      const isBox = e.target.matches("input[type=checkbox]") || e.target.closest("td.c");
      if (LOS.isPocket() && !isBox) return openProps(tr.dataset.id); // a tap opens it, the box selects
      focusRow(i, e.shiftKey, isBox || e.ctrlKey || e.metaKey);
      list.focus({ preventScroll: true });
    });
    tbody.addEventListener("dblclick", (e) => {
      const tr = e.target.closest("tr");
      if (tr && !e.target.matches("input")) openProps(tr.dataset.id);
    });
    list.addEventListener("keydown", (e) => {
      if (e.target !== list) return;
      if (e.key === "ArrowDown") { e.preventDefault(); focusRow(view.cursor + 1, e.shiftKey); }
      else if (e.key === "ArrowUp") { e.preventDefault(); focusRow(view.cursor - 1, e.shiftKey); }
      else if (e.key === "Home") { e.preventDefault(); focusRow(0, e.shiftKey); }
      else if (e.key === "End") { e.preventDefault(); focusRow(view.rows.length - 1, e.shiftKey); }
      else if (e.key === "Enter") { e.preventDefault(); openSelected(); }
      else if (e.key === " ") { e.preventDefault(); focusRow(Math.max(view.cursor, 0), false, true); }
      else if (e.key === "F2") { e.preventDefault(); rename(); }
      else if (e.key === "Delete") { e.preventDefault(); if (view.sel.size) deleteDialog(selected()); }
      else if (e.key === "F5") { e.preventDefault(); LOS.loadListings(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") { e.preventDefault(); selectAll(); }
    });

    function rename() {
      const [l] = selected();
      if (!l || view.sel.size !== 1) return;
      const i = view.rows.indexOf(l);
      const tr = tbody.children[i];
      if (!tr) return;
      const td = tr.querySelector("td.t");
      const input = el("input", { type: "text", value: l.title, style: { width: "100%", minHeight: "18px", padding: "0 2px" } });
      const counter = () => input.style.color = input.value.length > TITLE_MAX ? "#c00000" : "";
      td.replaceChildren(input);
      input.focus(); input.select();
      let done = false;
      const finish = async (save) => {
        if (done) return; done = true;
        const v = input.value.trim();
        if (save && v && v !== l.title) {
          try { await LOS.saveEdits({ listings: { [l.listing_id]: { title: v } } }); }
          catch (err) { LOS.error(err); render(); }
        } else render();
        list.focus();
      };
      input.addEventListener("input", counter);
      input.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter") finish(true);
        if (e.key === "Escape") finish(false);
      });
      input.addEventListener("blur", () => finish(true));
    }

    shopView = { render, paint };
    if (LOS.data.loaded) render();
    LOS.loadListings().catch(LOS.error);
    return w;
  }

  // ---------------------------------------------------------------- listing properties
  LOS.openListing = openProps;
  const openWindows = new Map(); // listing_id -> catchUp(), for windows still open when the shop changes
  LOS.on("listings", () => [...openWindows.values()].forEach((catchUp) => catchUp()));

  /** tab: which one to show first. */
  function openProps(lid, tab = "General") {
    const l = LOS.data.byId.get(String(lid));
    if (!l) return;
    const id = "props-" + l.listing_id;
    if (LOS.WM.get(id)) { const open = LOS.WM.get(id); open.restore(); if (tab !== "General") open.show(tab); return open; }
    const draft = JSON.parse(JSON.stringify(l));

    // General tab
    const title = el("input", { type: "text", value: draft.title, autofocus: true });
    const titleCount = el("span", { class: "counter" });
    const onEtsy = l.original_state || l.state; // l.state can be a change that hasn't been sent, or was refused
    const statusOpts = onEtsy === "active" || onEtsy === "inactive"
      ? [["active", "Live (shown in your shop)"], ["inactive", "Hidden (not shown)"]]
      : [[onEtsy, `${STATUS[onEtsy]} (as it is now)`], ["active", "Live: publish it (Etsy charges its listing fee)"]];
    const status = el("select", {}, ...statusOpts.map(([v, t]) => el("option", { value: v, text: t })));
    status.value = draft.state;
    const section = el("select", {}, el("option", { value: "", text: "(no section)" }),
      ...LOS.data.sections.map((s) => el("option", { value: s, text: s })));
    section.value = draft.section;
    const renew = el("input", { type: "checkbox", checked: draft.should_auto_renew });
    const shipping = el("input", { type: "text", value: draft.shipping_profile_id, inputmode: "numeric", style: { width: "140px" } });
    const desc = el("textarea", { rows: 9, text: draft.description });
    const tags = tagBox(draft.tags, { max: TAGS_MAX, len: TAG_LEN, label: "tags" });
    const materials = tagBox(draft.materials, { label: "materials" });
    const feeNote = el("div", { class: "note warn hidden", style: { marginTop: "10px" }, 
      text: `This is still ${{ draft: "a draft", inactive: "hidden", expired: "expired", sold_out: "sold out" }[onEtsy] || "not live"} on Etsy. It goes live once you send your changes and Etsy accepts it. Etsy charges its listing fee then.` });
    const general = el("div", { class: "form" },
      el("label", { text: "Title:" }), el("div", { class: "row" }, el("div", { class: "grow" }, title), titleCount),
      el("label", { text: "Status:" }), el("div", {}, el("div", { class: "row" }, status), feeNote),
      el("label", { text: "Section:" }), el("div", { class: "row" }, section),
      el("span"), el("div", { class: "hint", text: "These are the sections already in your shop. To add a new one, create it on Etsy, then download your shop again." }),
      el("label", { class: "top", text: "Tags:" }), tags.el,
      el("label", { class: "top", text: "Materials:" }), materials.el,
      el("label", { class: "top", text: "Description:" }), desc,
      el("label", { text: "Shipping profile:" }), el("div", { class: "row" }, shipping, el("label", {}, renew, "Renew automatically when it expires")));
    title.style.width = "100%";
    desc.style.width = "100%";

    // Sizes tab
    const sizeRows = draft.variations.map((v) => {
      const price = el("input", { type: "text", value: v.price, inputmode: "decimal", "aria-label": "Price" });
      const qty = el("input", { type: "number", inputmode: "numeric", value: v.quantity, min: 0, max: 999, "aria-label": "Quantity" });
      const sku = el("input", { type: "text", value: v.sku, "aria-label": "SKU" });
      const on = el("input", { type: "checkbox", checked: v.is_enabled, "aria-label": "Available" });
      const err = el("div", { class: "err" });
      return { v, price, qty, sku, on, err };
    });
    const sizes = el("div", {},
      el("table", { class: "grid-table new-sizes own-sizes" },
        el("thead", {}, el("tr", {}, ...["Size / option", "Price (£)", "Quantity", "SKU", "On"].map((t) => el("th", { text: t })))),
        el("tbody", {}, ...sizeRows.map((r) => el("tr", {},
          el("td", { class: "lbl size", text: r.v.variation || "(one size)" }),
          el("td", { class: "num", "data-label": "Price (£)" }, r.price), el("td", { class: "num", "data-label": "Quantity" }, r.qty),
          el("td", { class: "sku", "data-label": "SKU" }, r.sku), el("td", { class: "x on" }, r.on))))),
      el("div", { class: "err", id: "size-errors" }),
      el("p", { class: "hint", text: "To add or remove sizes, do it on Etsy, then download your shop again. Price must be at least £0.20; quantity 0 to 999." }));

    // Details tab
    const details = el("div", { class: "form" },
      ...[["Listing ID", l.listing_id], ["Type", l.type === "download" ? "Digital download" : "Physical print"],
        ["Category ID", l.taxonomy_id], ["Who made it", l.who_made], ["When made", l.when_made],
        ["Status on Etsy", STATUS[l.original_state] || l.original_state]]
        .flatMap(([k, v]) => [el("label", { text: k + ":" }), el("div", { class: "selectable", text: v || "-" })]),
      el("label", { text: "On Etsy:" }), l.url ? el("a", { href: l.url, target: "_blank", rel: "noopener", text: "Open the listing on Etsy" }) : el("span", { text: "-" }),
      l.problems.length ? el("div", { class: "full note bad" }, el("b", { text: "Problems: " }), l.problems.join("; ")) : null);

    // Photos tab: the ones on Etsy, fetched the first time they're needed, and new ones to add
    let photos = null, uploads = 0;
    const added = { have: 0, photos: l.new_photos.map((path) => ({ path, name: path.split("/").pop(), url: null })) };
    added.photos.forEach((p) => LOS.uploadedPhoto(p.path).then((url) => { p.url = url; added.drawPhotos(); }).catch(() => {}));
    const getPhotos = () => {
      if (!photos) {
        photos = LOS.api("/api/photos?id=" + l.listing_id).then((r) => r.photos);
        photos.then((all) => { added.have = all.length; added.drawPhotos(); }, () => (photos = null)); // try again next time
      }
      return photos;
    };
    const addBox = LOS.photoBox(added, (n) => (uploads += n));
    const newPaths = () => added.photos.filter((p) => p.path).map((p) => p.path);
    const photoTab = () => el("div", { class: "photo-tab" }, LOS.listingPhotos(getPhotos(), l.type),
      el("section", {}, el("h3", { text: "Add photos" }),
        el("p", { class: "hint", text: "New photos go after the ones already on Etsy. They're added when you send your changes." }), addBox));

    const panels = { General: general, "Sizes & prices": sizes, Photos: photoTab, Details: details };
    const tabBar = el("div", { class: "tabs", role: "tablist" });
    const panel = el("div", { class: "tabpanel" });
    const show = (name) => {
      tab = name;
      tabBar.querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.textContent === name));
      panel.replaceChildren(typeof panels[name] === "function" ? panels[name]() : panels[name]);
      LOS.toTop(panel);
    };
    Object.keys(panels).forEach((n) => tabBar.append(el("button", { role: "tab", text: n, onclick: () => show(n) })));
    show(tab);

    const okBtn = el("button", { class: "btn default", text: "OK", onclick: () => save(true) });
    const applyBtn = el("button", { class: "btn", text: "Apply", onclick: () => save(false) });
    const discardBtn = el("button", { class: "btn", text: "Undo my edits", disabled: !l.changed,
      title: "Put this listing back to how it is on Etsy",
      onclick: async () => {
        if (!(await LOS.confirm("Undo all your unsent edits to this listing?", { ok: "Undo edits", icon: "question" }))) return;
        try { await LOS.api("/api/discard", { listing_id: l.listing_id }); await LOS.loadListings(); LOS.refreshState(); w.close(true); openProps(l.listing_id); }
        catch (e) { LOS.error(e); }
      } });
    const movedNote = el("div", { class: "note warn moved-note hidden", role: "status" });
    const body = el("div", { style: { display: "flex", flexDirection: "column", flex: "1", minHeight: "0" } }, tabBar, panel, movedNote,
      el("div", { class: "buttons" }, el("span", { class: "left" }, discardBtn), okBtn,
        el("button", { class: "btn", text: "Cancel", onclick: () => w.close(true) }), applyBtn));
    const w = LOS.WM.open({ id, title: `${l.title.slice(0, 48)} - Properties`, icon: l.type === "download" ? "floppy" : "frame",
      width: 700, height: 690, body, onClose: () => confirmLose() });
    w.show = show;
    const opened = JSON.stringify(l);
    const catchUp = () => {
      if (LOS.WM.get(id) !== w) return openWindows.delete(l.listing_id);
      const now = LOS.data.byId.get(l.listing_id);
      if (!now || JSON.stringify(now) === opened) return;
      const typed = collect();
      if (Object.keys(typed).length || uploads) {
        warnIfMoved(typed, now);
        // edits in progress stay, but photos Etsy has now must not be sent twice
        const sent = l.new_photos.filter((p) => !now.new_photos.includes(p));
        if (!sent.length) return;
        added.photos = added.photos.filter((p) => !sent.includes(p.path));
        l.new_photos = now.new_photos;
        photos = null;
        getPhotos().catch(() => {});
        return added.drawPhotos();
      }
      const top = LOS.WM.top, place = { ...Object.fromEntries(["left", "top", "width", "height"].map((k) => [k, w.el.style[k]])) };
      const away = w.minimized;
      w.close(true);
      const fresh = openProps(l.listing_id, tab);
      Object.assign(fresh.el.style, place);
      if (away) fresh.minimize();
      if (top && top !== w && LOS.WM.wins.has(top.id)) top.focus();
    };
    openWindows.set(l.listing_id, catchUp);

    /** A fresh download brought a newer value for something being typed here: say so before it's saved over. */
    function warnIfMoved(typed, now) {
      const names = { title: "title", description: "description", tags: "tags", materials: "materials", section: "section",
        state: "status", should_auto_renew: "auto-renew", shipping_profile_id: "shipping profile" };
      const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
      const moved = Object.keys(typed.listings ? typed.listings[l.listing_id] || {} : {}).filter((f) => !same(l[f], now[f])).map((f) => names[f] || f);
      const sizes = typed.variations ? typed.variations[l.listing_id] || {} : {};
      for (const [size, fields] of Object.entries(sizes)) {
        const was = l.variations.find((v) => v.variation === size), is = now.variations.find((v) => v.variation === size);
        if (!is) moved.push(`${size} (no longer on Etsy)`);
        else if (Object.keys(fields).some((f) => !same(was[f], is[f]))) moved.push(size || "price or stock");
      }
      movedNote.classList.toggle("hidden", !moved.length);
      movedNote.textContent = `Changed on Etsy while you were editing: ${moved.join(", ")}. Press OK to use what you've typed here, or Cancel and open the listing again to see what Etsy has.`;
    }

    function validate() {
      const t = title.value.trim();
      titleCount.textContent = `${t.length}/${TITLE_MAX}`;
      titleCount.classList.toggle("over", t.length > TITLE_MAX);
      feeNote.classList.toggle("hidden", !(status.value === "active" && onEtsy !== "active"));
      const probs = [];
      if (!t) probs.push("The title can't be empty.");
      if (t.length > TITLE_MAX) probs.push(`The title is ${t.length} characters (Etsy's limit is 140).`);
      probs.push(...tags.problems());
      for (const r of sizeRows) {
        const p = Number(String(r.price.value).replace(/[£,]/g, ""));
        const q = Number(r.qty.value);
        const name = r.v.variation || "this listing";
        if (!isFinite(p) || r.price.value === "") probs.push(`${name}: the price isn't a number.`);
        else if (p < 0.2) probs.push(`${name}: the price must be at least £0.20.`);
        if (!Number.isInteger(q) || q < 0 || q > 999) probs.push(`${name}: quantity must be a whole number from 0 to 999.`);
      }
      return probs;
    }
    [title, status, desc].forEach((x) => x.addEventListener("input", validate));
    sizeRows.forEach((r) => [r.price, r.qty].forEach((x) => x.addEventListener("input", validate)));
    tags.onchange = validate;
    validate();

    function collect() {
      const lf = {};
      const t = title.value.trim();
      if (t !== l.title) lf.title = t;
      if (status.value !== l.state && status.value) lf.state = status.value;
      if (section.value !== l.section) lf.section = section.value;
      if (renew.checked !== l.should_auto_renew) lf.should_auto_renew = renew.checked;
      if (shipping.value.trim() !== String(l.shipping_profile_id)) lf.shipping_profile_id = shipping.value.trim();
      if (desc.value.replace(/\r\n/g, "\n") !== l.description) lf.description = desc.value;
      if (tags.value().join(",") !== l.tags.join(",")) lf.tags = tags.value();
      if (materials.value().join(",") !== l.materials.join(",")) lf.materials = materials.value();
      const vf = {};
      for (const r of sizeRows) {
        const ch = {};
        if (r.price.value.trim() !== r.v.price) ch.price = r.price.value.trim();
        if (String(r.qty.value) !== String(r.v.quantity)) ch.quantity = String(r.qty.value);
        if (r.sku.value.trim() !== r.v.sku) ch.sku = r.sku.value.trim();
        if (r.on.checked !== r.v.is_enabled) ch.is_enabled = r.on.checked;
        if (Object.keys(ch).length) vf[r.v.variation] = ch;
      }
      const payload = {};
      if (Object.keys(lf).length) payload.listings = { [l.listing_id]: lf };
      if (Object.keys(vf).length) payload.variations = { [l.listing_id]: vf };
      if (newPaths().join("|") !== l.new_photos.join("|")) payload.photos = { [l.listing_id]: newPaths() };
      return payload;
    }
    async function save(close) {
      if (uploads) return LOS.msgBox({ icon: "info", text: "Please wait: photos are still uploading." });
      const payload = collect();
      if (!Object.keys(payload).length) { if (close) w.close(true); return; }
      const probs = validate();
      if (probs.length) {
        const go = await LOS.msgBox({ title: "Check this listing", icon: "warn",
          text: "Etsy won't accept some of this yet:\n\n" + probs.join("\n") +
            "\n\nYou can save it anyway: it will be listed as a problem in Review Changes and won't be sent until it's fixed.",
          buttons: ["Save anyway", "Keep editing"], defaultButton: 1, cancel: "Keep editing" });
        if (go !== "Save anyway") return;
      }
      if (status.value === "active" && onEtsy !== "active" && !newPaths().length) {
        const all = await Promise.resolve(getPhotos()).catch(() => null); // can't tell? let Etsy decide
        if (all && !all.length) {
          const go = await LOS.msgBox({ title: "No photos yet", icon: "warn",
            text: "Etsy won't make a listing live without a photo. Add one now?", buttons: ["Add photos", "Save anyway"], cancel: "Add photos" });
          if (go !== "Save anyway") return show("Photos");
        }
      }
      try {
        await LOS.saveEdits(payload);
        if (close) w.close(true);
        else { w.close(true); openProps(l.listing_id, tab); }
      } catch (e) { LOS.error(e); }
    }
    async function confirmLose() {
      if (!Object.keys(collect()).length && !uploads) return true;
      const ans = await LOS.msgBox({ title: "My Shop", icon: "question",
        text: `Keep your edits to "${l.title.slice(0, 60)}"?`, buttons: ["Keep", "Throw away", "Cancel"], cancel: "Cancel" });
      if (ans === "Keep") { await save(true); return false; }
      return ans === "Throw away";
    }
    return w;
  }

  /** A box of removable chips, e.g. for tags. */
  LOS.tagBox = tagBox;
  function tagBox(values, { max, len, label }) {
    let items = [...values];
    const input = el("input", { type: "text", enterkeyhint: "done",
      placeholder: LOS.isPocket() ? `Add ${label}` : `Add ${label}, then Enter`, "aria-label": "Add " + label });
    const tip = el("div", { class: "hint pocket-only tag-tip", text: `Type a comma after each one to add it. You'll see your ${label} appear in the box.` });
    const counter = el("div", { class: "counter" });
    const box = el("div", { class: "tagbox", onclick: () => input.focus() });
    const wrap = el("div", {}, tip, box, counter);
    box.append(input);
    const api = { el: wrap, value: () => items, onchange: null,
      problems: () => {
        const p = [];
        if (max && items.length > max) p.push(`There are ${items.length} ${label} (Etsy's limit is ${max}).`);
        if (len) items.filter((t) => t.length > len).forEach((t) => p.push(`The tag "${t}" is over ${len} characters.`));
        return p;
      } };
    const draw = () => {
      // the text box stays where it is: moving it would close a phone's keyboard
      while (box.firstChild !== input) box.firstChild.remove();
      input.before(...items.map((t, i) => el("span", { class: "tag" + (len && t.length > len ? " bad" : ""), title: len && t.length > len ? `Over ${len} characters` : "" },
        t, el("button", { "aria-label": "Remove " + t, text: "×", onclick: (e) => { e.stopPropagation(); items.splice(i, 1); draw(); } }))));
      counter.textContent = max ? `${items.length}/${max} ${label}` : "";
      counter.classList.toggle("over", !!max && items.length > max);
      api.onchange && api.onchange();
    };
    const add = (rest = "") => {
      const parts = (rest ? input.value.slice(0, -rest.length) : input.value).split(/[,，]/).map((s) => s.trim()).filter(Boolean);
      for (const p of parts) if (!items.some((t) => t.toLowerCase() === p.toLowerCase())) items.push(p);
      input.value = rest.trimStart();
      draw();
    };
    // phone keyboards don't say which key was pressed, so commas are looked for in the text itself
    input.addEventListener("input", () => {
      if (/[,，]/.test(input.value)) add(input.value.match(/[^,，]*$/)[0]);
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); add(); }
      else if (e.key === "Backspace" && !input.value && items.length) { items.pop(); draw(); }
    });
    input.addEventListener("blur", () => { if (input.value.trim()) add(); });
    draw();
    return api;
  }

  // ---------------------------------------------------------------- bulk actions
  const ROUNDING = { none: "No rounding", "99": "Round to .99 (e.g. £14.99)", "00": "Round to whole pounds (£15.00)",
    "50": "Round to .50 or .00", "95": "Round to .95" };
  function roundPrice(p, mode) {
    if (mode === "99") return Math.max(0.99, Math.round(p) - 0.01);
    if (mode === "95") return Math.max(0.95, Math.round(p) - 0.05);
    if (mode === "00") return Math.max(1, Math.round(p));
    if (mode === "50") return Math.max(0.5, Math.round(p * 2) / 2);
    return Math.round(p * 100) / 100;
  }
  const sizeLabels = (ls) => [...new Set(ls.flatMap((l) => l.variations.map((v) => v.variation)).filter(Boolean))];

  function bulkDialog(kind, ls) {
    const n = ls.length;
    const C = {};
    let spec;
    const sizeSel = () => el("select", {}, el("option", { value: "*", text: "All sizes" }),
      ...sizeLabels(ls).map((s) => el("option", { value: s, text: s })));

    if (kind === "prices") {
      C.size = sizeSel();
      C.how = el("select", {}, el("option", { value: "pct", text: "Change by a percentage" }),
        el("option", { value: "amt", text: "Change by an amount (£)" }), el("option", { value: "set", text: "Set to an exact price (£)" }));
      C.value = el("input", { type: "number", inputmode: "decimal", value: "10", step: "0.01", style: { width: "90px" } });
      C.dir = el("select", {}, el("option", { value: "1", text: "Increase" }), el("option", { value: "-1", text: "Decrease" }));
      C.round = el("select", {}, ...Object.entries(ROUNDING).map(([k, v]) => el("option", { value: k, text: v })));
      spec = { title: "Change prices", icon: "price", controls: el("div", { class: "form" },
        el("label", { text: "Which sizes:" }), C.size, el("label", { text: "How:" }), el("div", { class: "row" }, C.how, C.dir),
        el("label", { text: "By / to:" }), C.value, el("label", { text: "Rounding:" }), C.round),
        compute() {
          const out = [], warn = [];
          const val = Number(C.value.value), how = C.how.value, dir = Number(C.dir.value), size = C.size.value;
          C.dir.disabled = how === "set";
          if (!isFinite(val) || C.value.value === "") return { out, warn: ["Type a number."] };
          let low = 0, partial = 0;
          for (const l of ls) {
            const vs = l.variations.filter((v) => size === "*" || v.variation === size);
            if (size !== "*" && vs.length && l.variations.length > 1 && new Set(l.variations.map((v) => v.price)).size === 1) partial++;
            for (const v of vs) {
              const old = Number(v.price);
              let p = how === "pct" ? old * (1 + dir * val / 100) : how === "amt" ? old + dir * val : val;
              p = roundPrice(p, C.round.value);
              if (p < 0.2) { low++; continue; }
              if (Math.abs(p - old) < 0.005) continue;
              out.push({ l, variation: v.variation, field: "price", old: money(old), now: money(p), value: p.toFixed(2) });
            }
          }
          if (low) warn.push(`${plural(low, "price")} would go under £0.20, so they're left out.`);
          if (partial) warn.push(`${plural(partial, "listing")} have the same price for every size. If Etsy uses one price for all of a listing's sizes, changing just one size will be refused. Choose "All sizes" to be safe.`);
          return { out, warn };
        } };
    } else if (kind === "stock") {
      C.size = sizeSel();
      C.value = el("input", { type: "number", inputmode: "numeric", value: "10", min: 0, max: 999, style: { width: "90px" } });
      spec = { title: "Set stock", icon: "stock", controls: el("div", { class: "form" },
        el("label", { text: "Which sizes:" }), C.size, el("label", { text: "Quantity:" }), C.value),
        compute() {
          const q = Number(C.value.value), out = [];
          if (!Number.isInteger(q) || q < 0 || q > 999) return { out, warn: ["Quantity must be a whole number from 0 to 999."] };
          for (const l of ls) for (const v of l.variations)
            if ((C.size.value === "*" || v.variation === C.size.value) && +v.quantity !== q)
              out.push({ l, variation: v.variation, field: "quantity", old: v.quantity, now: q, value: String(q) });
          const warn = [];
          if (C.size.value !== "*") warn.push("Many listings share one stock count across all sizes. If so, Etsy will refuse a change to just one size; \"All sizes\" is safest.");
          return { out, warn };
        } };
    } else if (kind === "replace") {
      C.field = el("select", {}, el("option", { value: "title", text: "Titles" }), el("option", { value: "description", text: "Descriptions" }), el("option", { value: "tags", text: "Tags" }));
      C.find = el("input", { type: "text", autofocus: true });
      C.repl = el("input", { type: "text" });
      C.match = el("input", { type: "checkbox" });
      spec = { title: "Find and replace", icon: "find", controls: el("div", { class: "form" },
        el("label", { text: "Look in:" }), C.field, el("label", { text: "Find what:" }), C.find,
        el("label", { text: "Replace with:" }), C.repl, el("span"), el("label", {}, C.match, "Match upper/lower case")),
        compute() {
          const f = C.find.value, out = [], warn = [];
          if (!f) return { out, warn: ["Type what to find."] };
          const re = new RegExp(f.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), C.match.checked ? "g" : "gi");
          const field = C.field.value;
          let bad = 0;
          for (const l of ls) {
            if (field === "tags") {
              const nt = [...new Set(l.tags.map((t) => t.replace(re, C.repl.value).trim()).filter(Boolean))];
              if (nt.join(",") === l.tags.join(",")) continue;
              if (nt.some((t) => t.length > TAG_LEN)) { bad++; continue; }
              out.push({ l, field: "tags", old: l.tags.join(", "), now: nt.join(", "), value: nt });
            } else {
              const nv = l[field].replace(re, C.repl.value);
              if (nv === l[field]) continue;
              if (field === "title" && (nv.length > TITLE_MAX || !nv.trim())) { bad++; continue; }
              out.push({ l, field, old: l[field], now: nv, value: nv });
            }
          }
          if (bad) warn.push(`${plural(bad, "listing")} would break Etsy's limits (titles up to 140 characters, tags up to 20), so they're left out.`);
          return { out, warn };
        } };
    } else if (kind === "tags") {
      C.add = el("input", { type: "text", placeholder: "e.g. leopard print, wall art", autofocus: true });
      C.remove = el("input", { type: "text", placeholder: "e.g. old tag" });
      spec = { title: "Add or remove tags", icon: "tags", controls: el("div", { class: "form" },
        el("label", { text: "Add these tags:" }), C.add, el("label", { text: "Remove these tags:" }), C.remove,
        el("span"), el("div", { class: "hint", text: "Separate tags with commas. Etsy allows 13 tags, each up to 20 characters." })),
        compute() {
          const add = C.add.value.split(",").map((s) => s.trim()).filter(Boolean);
          const rem = C.remove.value.split(",").map((s) => s.trim().toLowerCase()).filter(Boolean);
          const out = [], warn = [];
          const long = add.filter((t) => t.length > TAG_LEN);
          if (long.length) return { out, warn: [`These tags are over 20 characters: ${long.join(", ")}`] };
          let over = 0;
          for (const l of ls) {
            let nt = l.tags.filter((t) => !rem.includes(t.toLowerCase()));
            for (const t of add) if (!nt.some((x) => x.toLowerCase() === t.toLowerCase())) nt.push(t);
            if (nt.join(",") === l.tags.join(",")) continue;
            if (nt.length > TAGS_MAX) { over++; continue; }
            out.push({ l, field: "tags", old: l.tags.join(", "), now: nt.join(", "), value: nt });
          }
          if (over) warn.push(`${plural(over, "listing")} would have more than 13 tags, so they're left out. Remove some tags from them first.`);
          return { out, warn };
        } };
    } else if (kind === "section") {
      C.sec = el("select", {}, el("option", { value: "", text: "(no section)" }), ...LOS.data.sections.map((s) => el("option", { value: s, text: s })));
      spec = { title: "Move to an existing section", icon: "section", controls: el("div", { class: "form" },
        el("label", { text: "Move to:" }), C.sec, el("span"), el("div", { class: "hint", text: "These are the sections already in your shop. To add a new one, create it on Etsy, then download your shop again." })),
        compute() {
          const out = ls.filter((l) => l.section !== C.sec.value).map((l) =>
            ({ l, field: "section", old: l.section || "(none)", now: C.sec.value || "(none)", value: C.sec.value }));
          return { out, warn: [] };
        } };
    } else if (kind === "live" || kind === "hide") {
      const live = kind === "live";
      spec = { title: live ? "Make live" : "Hide listings", icon: live ? "live" : "hide",
        controls: el("div", { class: "note" + (live ? " warn" : "") , text: live
          ? "These listings will be shown in your shop. Etsy charges its listing fee when a listing is made live."
          : "These listings will be hidden from your shop. You can make them live again later." }),
        compute() {
          const target = live ? "active" : "inactive";
          const out = [], warn = [];
          let skip = 0;
          for (const l of ls) {
            if (l.state === target) continue;
            if (!live && onEtsy(l) !== "active") { skip++; continue; }
            out.push({ l, field: "state", old: STATUS[onEtsy(l)], now: STATUS[target], value: target });
          }
          if (skip) warn.push(`${plural(skip, "listing")} aren't live, so there's nothing to hide.`);
          return { out, warn };
        } };
    }
    if (!spec) return;

    const summary = el("div", { class: "note" });
    const warnBox = el("div");
    const tbody = el("tbody");
    const preview = el("div", { class: "scrollbox" }, el("table", { class: "preview-table" },
      el("thead", {}, el("tr", {}, el("th", { text: "Listing" }), el("th", { text: "Before" }), el("th", { text: "After" }))), tbody));
    const applyBtn = el("button", { class: "btn default", text: "Add to my changes" });
    const content = el("div", { style: { display: "flex", flexDirection: "column", gap: "10px", width: "100%" } },
      el("div", { class: "hint", text: `${plural(n, "listing")} selected.` }), spec.controls,
      el("hr"), el("b", { text: "Preview" }), summary, warnBox, preview,
      el("div", { class: "buttons" }, applyBtn, el("button", { class: "btn", text: "Cancel", onclick: () => w.close(true) })));
    const w = LOS.WM.open({ title: spec.title, icon: spec.icon, modal: true, width: 620, body: content, resizable: false });
    let result = { out: [], warn: [] };
    const short = (s) => { s = String(s ?? ""); return s.length > 90 ? s.slice(0, 87) + "..." : s; };
    function refresh() {
      result = spec.compute();
      const lcount = new Set(result.out.map((c) => c.l.listing_id)).size;
      summary.textContent = result.out.length
        ? `This will change ${plural(result.out.length, "value")} on ${plural(lcount, "listing")}. Nothing is sent to Etsy until you review and send.`
        : "Nothing would change yet.";
      warnBox.replaceChildren(...result.warn.map((t) => el("div", { class: "note warn", text: t, style: { marginBottom: "4px" } })));
      tbody.replaceChildren(...result.out.slice(0, 40).map((c) => el("tr", {},
        el("td", { text: short(c.l.title) + (c.variation ? ` [${c.variation}]` : "") }),
        el("td", { class: "old", text: short(c.old) }), el("td", { class: "new", text: short(c.now) }))),
        ...(result.out.length > 40 ? [el("tr", {}, el("td", { colspan: 3, class: "hint", text: `...and ${result.out.length - 40} more` }))] : []));
      applyBtn.disabled = !result.out.length;
    }
    content.addEventListener("input", refresh);
    content.addEventListener("change", refresh);
    applyBtn.onclick = async () => {
      const payload = { listings: {}, variations: {} };
      for (const c of result.out) {
        if (c.variation !== undefined) {
          const v = (payload.variations[c.l.listing_id] = payload.variations[c.l.listing_id] || {});
          (v[c.variation] = v[c.variation] || {})[c.field] = c.value;
        } else {
          (payload.listings[c.l.listing_id] = payload.listings[c.l.listing_id] || {})[c.field] = c.value;
        }
      }
      applyBtn.disabled = true;
      try {
        await LOS.saveEdits(payload);
        w.close(true);
        const ans = await LOS.msgBox({ title: spec.title, icon: "info",
          text: `Added ${plural(result.out.length, "change")}. Nothing has been sent to Etsy yet.\n\nOpen Review Changes when you're ready to send.`,
          buttons: ["Review Changes", "OK"], defaultButton: 1 });
        if (ans === "Review Changes") LOS.open("review");
      } catch (e) { applyBtn.disabled = false; LOS.error(e); }
    };
    refresh();
  }

  // ---------------------------------------------------------------- delete
  function deleteDialog(ls) {
    if (!ls.length) return;
    const n = ls.length;
    const phrase = `DELETE ${n}`;
    const input = el("input", { type: "text", placeholder: phrase, style: { width: "140px" }, "aria-label": "Confirmation" });
    const del = el("button", { class: "btn danger", text: "Delete permanently", disabled: true });
    const hide = el("button", { class: "btn default", text: "Hide instead (recommended)" });
    const content = el("div", { style: { display: "flex", flexDirection: "column", gap: "10px", width: "100%" } },
      el("div", { class: "msg" }, iconEl("warn"), el("div", {},
        el("p", { html: `<b>${h(plural(n, "listing"))} will be deleted from Etsy for good.</b> This can't be undone on Etsy.` }),
        el("p", { class: "hint", text: "Hiding keeps the listing (and its reviews and stats) so you can bring it back later." }))),
      el("div", { class: "scrollbox", style: { maxHeight: "150px" } },
        ...ls.map((l) => el("div", { text: `• ${l.title}` }))),
      el("label", { class: "row" }, `To delete them, type ${phrase}:`, input),
      el("div", { class: "buttons" }, hide, del, el("button", { class: "btn", text: "Cancel", onclick: () => w.close(true) })));
    const w = LOS.WM.open({ title: "Delete listings", icon: "trash", modal: true, width: 520, body: content, resizable: false });
    LOS.sound("ding");
    input.addEventListener("input", () => (del.disabled = input.value.trim() !== phrase));
    hide.onclick = () => { w.close(true); bulkDialog("hide", ls); };
    del.onclick = async () => {
      w.close(true);
      await LOS.runJob("/api/delete", { ids: ls.map((l) => l.listing_id), confirmation: phrase }, {
        title: "Deleting listings", verb: "Deleting listings from Etsy...", flyTo: "trash",
        describe: (job) => el("div", { class: "note", text: `Deleted ${job.result?.deleted ?? 0}, failed ${job.result?.failed ?? 0}.` }) });
    };
  }
  LOS.deleteDialog = deleteDialog;
})();
