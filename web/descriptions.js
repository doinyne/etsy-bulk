/* Edit descriptions: see what selected listings already say, take text out, add text, and check or
   hand-edit each one. Nothing goes to Etsy from here: it becomes unsent changes, like any other edit. */
(function () {
  "use strict";
  const { el, plural } = LOS;

  // ---------------------------------------------------------------- the text itself
  const unix = (s) => String(s ?? "").replace(/\r\n?/g, "\n");
  const lineKey = (s) => s.trim().replace(/\s+/g, " ").toLowerCase();
  const OFFER = /\d\s*%\s*off|[£$€]\s*\d+(\.\d+)?\s*off|half price|\b(sale|discount|black friday|cyber monday|christmas|special offer|coupon|promo)\b/i;
  const isWordChar = (c) => !!c && /[\p{L}\p{N}]/u.test(c);

  /** Lines worth offering to remove: on two or more listings, or a short line that reads like an offer. */
  function foundLines(texts) {
    const seen = new Map();
    for (const text of texts) {
      const mine = new Set();
      for (const line of unix(text).split("\n")) {
        const key = lineKey(line);
        if (!/[\p{L}\p{N}]/u.test(key) || mine.has(key)) continue;
        mine.add(key);
        const e = seen.get(key) || { key, text: line.trim(), count: 0, offer: key.length <= 120 && OFFER.test(key) };
        e.count++;
        seen.set(key, e);
      }
    }
    return [...seen.values()].filter((e) => e.count > 1 || e.offer)
      .sort((a, b) => b.offer - a.offer || b.count - a.count);
  }

  /** Take `phrase` out of one line: whole words only, any mix of capitals. */
  function cutPhrase(line, phrase) {
    const re = new RegExp(phrase.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s+"), "gi");
    let out = "", at = 0, m;
    while ((m = re.exec(line))) {
      const end = m.index + m[0].length;
      if ((isWordChar(m[0][0]) && isWordChar(line[m.index - 1])) || (isWordChar(m[0].at(-1)) && isWordChar(line[end]))) continue;
      const before = out + line.slice(at, m.index);
      at = end;
      // a whole sentence went: its punctuation goes too
      if (/(^|[.!?])\s*$/.test(before)) at += line.slice(end).match(/^[\s!.,:;|–—-]*/)[0].length;
      else if (/\s$/.test(before)) at += line.slice(end).match(/^\s*/)[0].length;
      out = before;
    }
    return at ? (out + line.slice(at)).trim() : line;
  }

  /** Remove whole lines (by key) and a phrase. Blank lines left behind are closed up; the rest is untouched. */
  function removeText(text, keys, phrase) {
    const out = [];
    let gap = false, changed = false;
    for (const line of unix(text).split("\n")) {
      const cut = keys.has(lineKey(line)) ? "" : phrase.trim() ? cutPhrase(line, phrase) : line;
      if (cut !== line) changed = true;
      if (cut !== line && !/[\p{L}\p{N}]/u.test(cut)) { gap = true; continue; }
      if (gap && !line.trim() && (!out.length || !out.at(-1).trim())) continue;
      gap = false;
      out.push(cut);
    }
    if (!changed) return { text: unix(text), changed };
    while (gap && out.length && !out.at(-1).trim()) out.pop();
    return { text: out.join("\n"), changed };
  }

  /** Add a paragraph, unless the description already has exactly those lines. */
  function addText(text, add, where) {
    const t = unix(add).trim();
    if (!t || `\n${text}\n`.includes(`\n${t}\n`)) return { text, changed: false };
    if (!text.trim()) return { text: t, changed: true };
    return { text: where === "end" ? `${text.trimEnd()}\n\n${t}` : `${t}\n\n${text.trimStart()}`, changed: true };
  }
  LOS.descText = { foundLines, removeText, addText };

  // ---------------------------------------------------------------- the window
  LOS.editDescriptions = function (ls) {
    const one = ls.length === 1;
    const ticked = new Set();   // lines to remove
    const byHand = new Map();   // listing_id -> text typed for that listing only
    let results = new Map(), current = 0;

    const found = one ? [] : foundLines(ls.map((l) => l.description));
    const lines = found.slice(0, 100).map((f) => el("label", { class: "found-line" },
      el("input", { type: "checkbox", onchange: (e) => { e.target.checked ? ticked.add(f.key) : ticked.delete(f.key); refresh(); } }),
      el("span", { class: "grow", text: f.text }),
      el("span", { class: "hint", text: f.count === ls.length ? "on all of them" : `on ${f.count} of ${ls.length}` })));

    const phrase = el("input", { type: "text", "aria-label": "Other words to remove", placeholder: "e.g. 25% off for black friday", oninput: () => refresh() });
    const add = el("textarea", { rows: 3, "aria-label": "Text to add", placeholder: "e.g. 20% off christmas special", oninput: () => refresh() });
    const where = el("select", { "aria-label": "Where to add it", onchange: () => refresh() },
      el("option", { value: "start", text: "At the start" }), el("option", { value: "end", text: "At the end" }));

    const pick = el("select", { class: "grow", "aria-label": "Listing", onchange: () => show(+pick.value) },
      ...ls.map((l, i) => el("option", { value: i, text: `${i + 1}. ${l.title}` })));
    const step = (by) => show((current + by + ls.length) % ls.length);
    const text = el("textarea", { rows: one ? 18 : 12, "aria-label": "Description", oninput: () => {
      const id = ls[current].listing_id;
      if (text.value === rules(ls[current]).text) byHand.delete(id); else byHand.set(id, text.value);
      refresh(true);
    } });
    const note = el("span", { class: "hint grow" });
    const putBack = el("button", { class: "btn", text: "Undo my typing", onclick: () => { byHand.delete(ls[current].listing_id); refresh(); } });

    const summary = el("div", { class: "note", role: "status" });
    const applyBtn = el("button", { class: "btn default", text: "Add to my changes", onclick: save });
    const part = (title, ...kids) => el("section", { class: "part" }, el("h3", { text: title }), ...kids);
    const page = el("div", { class: "page roomy descs" });
    if (one) {
      page.append(el("b", { text: ls[0].title }), text, el("div", { class: "row" }, note, putBack));
    } else {
      page.append(
        part("Take out text that's already there",
          el("p", { class: "hint", text: lines.length
            ? "These lines are in the descriptions you selected. Tick any you want removed. Listings without them are left alone."
            : "These descriptions have no lines in common. You can still type words to remove." }),
          lines.length ? el("div", { class: "scrollbox found" }, ...lines) : null,
          el("div", { class: "form" }, el("label", { text: "Or type words to remove:" }), phrase)),
        part("Add text", el("div", { class: "form" }, el("label", { text: "Text to add to every description:" }), add,
          el("label", { text: "Where:" }), where)),
        part("Check each description",
          el("p", { class: "hint", text: "This is how each one will read. Type in it to change just that listing." }),
          el("div", { class: "row desc-nav" }, el("button", { class: "btn", text: "Previous", onclick: () => step(-1) }), pick,
            el("button", { class: "btn", text: "Next", onclick: () => step(1) })),
          text, el("div", { class: "row" }, note, putBack)));
    }
    const body = el("div", { class: "desc-edit" }, page, summary,
      el("div", { class: "buttons" },
        one ? null : el("span", { class: "left" }, el("button", { class: "btn", text: "See full descriptions",
          onclick: () => page.lastElementChild.scrollIntoView({ block: "start" }) })),
        applyBtn, el("button", { class: "btn", text: "Cancel", onclick: () => w.close() })));
    const w = LOS.WM.open({ title: one ? "Edit description" : `Edit ${ls.length} descriptions`, icon: "text", modal: true,
      width: 720, height: one ? 560 : 720, body,
      onClose: () => !byHand.size || LOS.confirm("Close without keeping what you typed?", { ok: "Close", title: "Edit descriptions" }) });

    /** What the ticks and boxes do to one listing, before any typing by hand. */
    function rules(l) {
      const r = removeText(l.description, ticked, one ? "" : phrase.value);
      const a = addText(r.text, one ? "" : add.value, where.value);
      return { text: a.text, removed: r.changed, added: a.changed };
    }

    function show(i) { current = i; pick.value = i; refresh(); text.scrollTop = 0; }

    function refresh(typing) {
      let removed = 0, added = 0, empty = 0;
      results = new Map();
      for (const l of ls) {
        const r = rules(l), hand = byHand.get(l.listing_id);
        const now = hand ?? r.text;
        if (now === unix(l.description)) continue;
        if (!now.trim()) { empty++; continue; }
        if (hand === undefined) { removed += r.removed; added += r.added; }
        results.set(l.listing_id, now);
      }
      const l = ls[current], hand = byHand.has(l.listing_id);
      if (!typing) text.value = byHand.get(l.listing_id) ?? rules(l).text;
      note.textContent = hand ? (one ? "" : "You've typed in this one, so the choices above no longer change it.")
        : !one && !results.has(l.listing_id) ? "No change to this listing." : "";
      putBack.classList.toggle("hidden", !hand);

      const bits = [];
      if (removed) bits.push(`text removed from ${removed}`);
      if (added) bits.push(`text added to ${added}`);
      const typed = [...byHand.keys()].filter((id) => results.has(id)).length;
      if (typed && !one) bits.push(`${typed} edited by hand`);
      summary.className = "note" + (empty ? " warn" : "");
      summary.textContent = (results.size
        ? `${plural(results.size, "description")} will change${bits.length ? `: ${bits.join(", ")}` : ""}. Nothing is sent to Etsy until you review and send.`
        : "Nothing would change yet.") +
        (empty ? ` ${plural(empty, "description")} would be left empty, which Etsy doesn't allow, so ${empty === 1 ? "it's" : "they're"} left as ${empty === 1 ? "it is" : "they are"}.` : "");
      applyBtn.disabled = !results.size;
    }

    async function save() {
      applyBtn.disabled = true;
      const count = results.size;
      try {
        await LOS.saveEdits({ listings: Object.fromEntries([...results].map(([id, description]) => [id, { description }])) });
      } catch (e) { applyBtn.disabled = false; return LOS.error(e); }
      w.close(true);
      const ans = await LOS.msgBox({ title: "Edit descriptions", icon: "info",
        text: `Changed ${plural(count, "description")}. Nothing has been sent to Etsy yet.\n\nOpen Review Changes when you're ready to send.`,
        buttons: ["Review Changes", "OK"], defaultButton: 1 });
      if (ans === "Review Changes") LOS.open("review");
    }
    refresh();
    return w;
  };
})();
