/* Start from scratch: the page in Add Listings for a listing that copies nothing. */
(function () {
  "use strict";
  const { el, plural } = LOS;
  const TITLE_MAX = 140;
  const DETAILS = ["category", "who_made", "when_made", "delivery", "processing", "partner", "returns", "renew"];
  const WHO = [["i_did", "I do"], ["collective", "Someone in my shop"], ["someone_else", "Another company or person"]];

  LOS.newScratch = (like) => Object.assign({ type: "physical", section: "", description: "", tags: [], sizes: [newSize()], d: null, open: false },
    like ? JSON.parse(JSON.stringify({ type: like.type, section: like.section, description: like.description, tags: like.tags, sizes: like.sizes, d: like.d })) : {},
    { title: "", photos: [], problems: [] });
  const newSize = (after) => ({ name: "", price: "", quantity: after ? after.quantity : "1", sku: "" });

  /** What the server needs. */
  LOS.scratchItem = (one) => ({ title: one.title, description: one.description, tags: one.tags, section: one.section, type: one.type,
    sizes: one.sizes, images: one.photos.map((p) => p.path), ...(one.d || {}) });
  LOS.rememberScratch = (one) => { LOS.prefs.newListing = Object.assign({}, one.d); LOS.savePrefs(); };

  const mostUsed = (key) => {
    const n = new Map();
    for (const l of LOS.data.listings) if (l[key]) n.set(String(l[key]), (n.get(String(l[key])) || 0) + 1);
    return [...n.entries()].sort((a, b) => b[1] - a[1]).map(([v]) => v);
  };

  /** The last choices made, or the shop's usual ones, as long as they still exist. */
  function startingDetails(setup) {
    const last = LOS.prefs.newListing || {};
    const pick = (key, options, usual) => {
      const ids = options.map((o) => String(o.id));
      return [last[key], ...usual].map(String).find((v) => ids.includes(v)) || (options.length === 1 ? ids[0] : "");
    };
    return {
      category: pick("category", setup.categories, mostUsed("taxonomy_id")),
      who_made: pick("who_made", WHO.map(([id]) => ({ id })), [...mostUsed("who_made"), "i_did"]),
      when_made: pick("when_made", setup.when_made, [...mostUsed("when_made"), "made_to_order"]),
      delivery: pick("delivery", setup.delivery, mostUsed("shipping_profile_id")),
      processing: pick("processing", setup.processing, []),
      partner: last.partner === "" ? "" : pick("partner", setup.partners, []),
      returns: pick("returns", setup.returns, []),
      renew: !!last.renew,
    };
  }

  /** Find one of Etsy's categories by typing. Gives its id, or null. */
  function findCategory(categories) {
    return new Promise((resolve) => {
      const list = el("div", { class: "scrollbox cat-list" });
      const find = el("input", { type: "search", placeholder: "e.g. prints", "aria-label": "Find a category", autofocus: true, oninput: draw });
      const w = LOS.WM.open({ title: "Choose a category", icon: "find", modal: true, width: 500, resizable: false,
        body: el("div", { class: "lib-pick" }, find, list, el("div", { class: "buttons" }, el("button", { class: "btn", text: "Cancel", onclick: () => w.close(true) }))) });
      w.resolve = resolve;
      function draw() {
        const words = find.value.toLowerCase().split(/\s+/).filter(Boolean);
        const found = categories.filter((c) => words.every((x) => c.name.toLowerCase().includes(x)))
          .sort((a, b) => a.name.split(" > ").length - b.name.split(" > ").length).slice(0, 60);
        list.replaceChildren(...(found.length ? found.map((c) => el("button", { class: "cat", onclick: () => { w.result = String(c.id); w.close(true); } },
          el("b", { text: c.name.split(" > ").pop() }), el("span", { class: "hint", text: c.name })))
          : [el("div", { class: "hint", text: "Nothing matches. Try another word." })]));
      }
      draw();
    });
  }

  /** The page itself. photoBox: the wizard's photo area for this listing. */
  LOS.scratchPage = function (one, photoBox) {
    // -- words
    const title = el("input", { type: "text", value: one.title, style: { width: "100%" }, "aria-label": "Title" });
    const count = el("span", { class: "counter" });
    const counted = () => { count.textContent = `${title.value.trim().length}/${TITLE_MAX}`; count.classList.toggle("over", title.value.trim().length > TITLE_MAX); };
    title.addEventListener("input", () => { one.title = title.value; counted(); });
    counted();
    const desc = el("textarea", { rows: 6, style: { width: "100%" }, text: one.description, "aria-label": "Description" });
    desc.addEventListener("input", () => (one.description = desc.value));
    const tags = LOS.tagBox(one.tags, { max: 13, len: 20, label: "tags" });
    tags.onchange = () => (one.tags = tags.value());
    const section = el("select", { "aria-label": "Section", onchange: () => (one.section = section.value) }, el("option", { value: "", text: "(no section)" }),
      ...LOS.data.sections.map((s) => el("option", { value: s, text: s })));
    section.value = one.section;
    const type = el("div", { class: "row kinds" }, ...[["physical", "A print or other item you send"], ["download", "A digital download"]].map(([v, text]) =>
      el("label", {}, el("input", { type: "radio", name: "new-type", checked: one.type === v, onchange: () => { one.type = v; drawPrices(); drawDetails(); } }), text)));

    // -- sizes and prices
    const prices = el("div");
    function drawPrices() {
      const download = one.type === "download";
      const rows = download ? one.sizes.slice(0, 1) : one.sizes;
      const field = (s, key, attrs) => {
        const i = el("input", Object.assign({ type: "text", value: s[key] }, attrs));
        i.addEventListener("input", () => (s[key] = i.value));
        return i;
      };
      prices.replaceChildren(
        el("table", { class: "grid-table new-sizes" },
          el("thead", {}, el("tr", {}, ...[download ? null : "Size", "Price (£)", "Stock", download ? null : "SKU", download ? null : ""]
            .filter((t) => t !== null).map((t) => el("th", { text: t })))),
          el("tbody", {}, ...rows.map((s, i) => el("tr", {},
            download ? null : el("td", { class: "size", "data-label": "Size" }, field(s, "name", { placeholder: rows.length > 1 ? "e.g. A4" : "e.g. A4, or leave empty", "aria-label": "Size" })),
            el("td", { class: "num", "data-label": "Price (£)" }, field(s, "price", { inputmode: "decimal", placeholder: "12.00", "aria-label": "Price" })),
            el("td", { class: "num", "data-label": "Stock" }, field(s, "quantity", { inputmode: "numeric", "aria-label": "Stock" })),
            download ? null : el("td", { class: "num", "data-label": "SKU" }, field(s, "sku", { placeholder: "optional", "aria-label": "SKU" })),
            download ? null : el("td", { class: "x" }, el("button", { class: "btn small", text: "✕", disabled: rows.length === 1, "aria-label": "Remove this size",
              onclick: () => { one.sizes.splice(i, 1); drawPrices(); } })))))),
        download ? el("p", { class: "hint", text: "After the draft is made, add the file buyers download on Etsy." })
          : el("div", { class: "row", style: { marginTop: "8px" } }, el("button", { class: "btn small", text: "Add a size", onclick: () => {
            one.sizes.push(newSize(one.sizes[one.sizes.length - 1]));
            drawPrices();
            const names = prices.querySelectorAll('input[aria-label="Size"]');
            names[names.length - 1].focus();
          } }), el("span", { class: "hint", text: "Only one size? Just type its price." })));
    }

    // -- delivery and shop details
    const details = el("div");
    let setup = null;
    async function getSetup(fresh) {
      details.replaceChildren(el("div", { class: "hint", text: "Getting your delivery profiles and categories from Etsy..." }));
      try {
        [setup] = await Promise.all([LOS.api("/api/shop-setup" + (fresh ? "?fresh=1" : "")), LOS.data.loaded ? null : LOS.loadListings()]);
      } catch (e) {
        details.replaceChildren(el("div", { class: "note bad", text: e.message }),
          el("div", { style: { marginTop: "8px" } }, el("button", { class: "btn", text: "Try again", onclick: () => getSetup() })));
        return;
      }
      if (!section.isConnected || section.options.length < 2) {
        section.replaceChildren(el("option", { value: "", text: "(no section)" }), ...LOS.data.sections.map((s) => el("option", { value: s, text: s })));
        section.value = one.section;
      }
      const usual = startingDetails(setup);
      if (!one.d) one.d = usual;
      else for (const k of DETAILS) if (one.d[k] === "" && k !== "partner") one.d[k] = usual[k]; // e.g. a profile just made on Etsy
      if (missing().length) one.open = true;
      drawDetails();
    }
    const missing = () => ["category", ...(one.type === "download" ? [] : ["delivery", "processing", ...(setup.returns.length ? ["returns"] : [])])].filter((k) => !one.d[k]);

    function drawDetails() {
      if (!setup || !one.d) return;
      const d = one.d, download = one.type === "download";
      const nameOf = (list, id) => (list.find((o) => String(o.id) === String(id)) || {}).name;
      const category = nameOf(setup.categories, d.category);
      if (!one.open && !missing().length) {
        const facts = [["Category", category], ...(download ? [] : [["Delivery", nameOf(setup.delivery, d.delivery)], ["Processing time", nameOf(setup.processing, d.processing)],
          ["Print partner", nameOf(setup.partners, d.partner) || "None"], ["Returns", nameOf(setup.returns, d.returns) || "None set"]]),
          ["Who makes it", (WHO.find(([v]) => v === d.who_made) || [])[1]], ["When it's made", nameOf(setup.when_made, d.when_made)],
          ["When it expires", d.renew ? "Renews itself (Etsy charges its fee)" : "Doesn't renew itself"]];
        details.replaceChildren(el("dl", { class: "facts" }, ...facts.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v || "-" })])),
          el("div", { style: { marginTop: "10px" } }, el("button", { class: "btn small", text: "Change these...", onclick: () => { one.open = true; drawDetails(); } })));
        return;
      }
      const choice = (key, list, empty, none) => {
        const s = el("select", { "aria-label": key, onchange: () => (d[key] = s.value) },
          none || !d[key] ? el("option", { value: "", text: none || "Choose..." }) : null, ...list.map((o) => el("option", { value: o.id, text: o.name })));
        s.value = d[key];
        return list.length || none ? s : el("div", { class: "note warn", text: empty });
      };
      const used = [...new Set([d.category, ...mostUsed("taxonomy_id").slice(0, 8)])].filter((id) => nameOf(setup.categories, id));
      const cat = el("select", { "aria-label": "category", onchange: async () => {
        if (cat.value === "more") {
          const id = await findCategory(setup.categories);
          if (id) d.category = id;
          drawDetails();
        } else d.category = cat.value;
      } }, d.category ? null : el("option", { value: "", text: "Choose..." }),
        ...used.map((id) => el("option", { value: id, text: nameOf(setup.categories, id) })), el("option", { value: "more", text: "Find another category..." }));
      cat.value = d.category;
      const make = (what) => `Your shop has no ${what} yet. Make one on Etsy, in your shop's delivery settings, then press Check Etsy again.`;
      const renew = el("input", { type: "checkbox", checked: d.renew, onchange: () => (d.renew = renew.checked) });
      const row = (label, node) => [el("label", { text: label }), el("div", {}, node)];
      details.replaceChildren(el("div", { class: "form" },
        ...row("Category:", cat),
        ...(download ? [] : [
          ...row("Delivery profile:", choice("delivery", setup.delivery, make("delivery profile"))),
          ...row("Processing time:", choice("processing", setup.processing, make("processing time"))),
          ...row("Print partner:", choice("partner", setup.partners, "", "None: no outside company makes it")),
          ...(setup.returns.length ? row("Returns:", choice("returns", setup.returns, "")) : [])]),
        ...row("Who makes it:", choice("who_made", WHO.map(([id, name]) => ({ id, name })), "")),
        ...row("When it's made:", choice("when_made", setup.when_made, "")),
        el("span"), el("div", {}, el("label", {}, renew, "Renew automatically when it expires (Etsy charges its fee each time)"))),
      el("div", { class: "row", style: { marginTop: "10px" } }, el("button", { class: "btn small", text: "Check Etsy again", onclick: () => getSetup(true) }),
        el("span", { class: "hint", text: "Use this after adding a profile on Etsy. Your choices are remembered for next time." })));
    }

    drawPrices();
    getSetup();
    const part = (name, ...kids) => el("fieldset", { class: "part" }, el("legend", { text: name }), ...kids);
    return [el("h2", { text: "Your new listing" }),
      one.problems.length ? el("div", { class: "note bad" }, el("b", { text: `${plural(one.problems.length, "thing")} to fix:` }),
        el("ul", {}, ...one.problems.map((p) => el("li", { text: p })))) : null,
      part("Photos", photoBox),
      part("About it", el("div", { class: "form" },
        el("label", { class: "top", text: "What is it?" }), type,
        el("label", { text: "Title:" }), el("div", { class: "row" }, el("div", { class: "grow" }, title), count),
        el("label", { class: "top", text: "Description:" }), desc,
        el("label", { class: "top", text: "Tags:" }), tags.el,
        el("label", { text: "Section:" }), el("div", {}, section))),
      part("Sizes and prices", prices),
      part("Delivery and shop details", details)].filter(Boolean);
  };
})();
