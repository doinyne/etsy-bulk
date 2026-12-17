/* Review Changes: everything waiting to go to Etsy, and the Send button. */
(function () {
  "use strict";
  const { el, iconEl, plural } = LOS;

  LOS.register("review", { title: "Review Changes", short: "Review", icon: "review", pin: 2, open: openReview });
  let view = null;
  LOS.on("listings", () => view && view.load());

  function openReview() {
    if (LOS.WM.get("review")) { const w = LOS.WM.get("review"); w.restore(); view && view.load(); return w; }
    const headline = el("div", { style: { fontSize: "1.2em", fontWeight: "bold" } });
    const sub = el("div", { class: "hint" });
    const sendBtn = el("button", { class: "btn big default", onclick: () => send() }, "Send to Etsy");
    const discardBtn = el("button", { class: "btn", onclick: () => discardAll() }, "Undo all...");
    const fee = el("div", { class: "note warn hidden" });
    const problemsBox = el("fieldset", { class: "hidden" }, el("legend", { text: "Problems: these will be skipped until fixed" }));
    const problemsList = el("div", { class: "scrollbox problems" });
    problemsBox.append(problemsList);
    const tree = el("div", { class: "tree", tabindex: "0", "aria-label": "Changes" });
    const body = el("div", { style: { display: "flex", flexDirection: "column", gap: "8px", flex: "1", minHeight: "0" } },
      el("div", { class: "row review-head" }, iconEl("review", "ico32"),
        el("div", { class: "grow" }, headline, sub), discardBtn, sendBtn),
      fee, problemsBox, tree);
    const w = LOS.WM.open({ id: "review", title: "Review Changes", icon: "review", width: 760, height: 560, body,
      status: ["Loading..."], onClose: () => { view = null; return true; } });

    let data = null;
    const collapsed = new Set();
    async function load() {
      try {
        data = await LOS.api("/api/review");
        if (data.stale && await LOS.freshen()) data = await LOS.api("/api/review");
      } catch (e) { return LOS.error(e); }
      if (view) render();
    }
    view = { load };

    function render() {
      const c = data.counts;
      if (data.stale) {
        headline.textContent = "A fresh copy is needed";
        sub.textContent = "";
        sendBtn.textContent = "Send to Etsy";
        sendBtn.disabled = discardBtn.disabled = true;
        fee.classList.add("hidden");
        problemsBox.classList.add("hidden");
        tree.replaceChildren(el("div", { class: "empty", style: { padding: "30px", textAlign: "center" } }, ...LOS.staleNote()));
        return w.status([""]);
      }
      headline.textContent = c.changes
        ? `${plural(c.listings, "listing")}, ${plural(c.changes, "change")}` + (c.problems ? `. ${plural(c.problems, "problem")}.` : ".")
        : c.problems ? `${plural(c.problems, "problem")} to fix` : "No changes waiting";
      sub.textContent = c.changes
        ? "Nothing has been sent yet. Check the changes below, then send them."
        : "Edit listings in My Shop (or use its bulk actions), then come back here to send them to Etsy.";
      sendBtn.textContent = c.changes ? `Send ${plural(c.changes, "change")} to Etsy` : "Send to Etsy";
      sendBtn.disabled = !c.changes;
      discardBtn.disabled = !c.changes && !c.problems;
      fee.classList.toggle("hidden", !data.activations);
      fee.textContent = `${plural(data.activations, "listing")} will be made live. Etsy charges its listing fee when a listing is made live.`;

      problemsBox.classList.toggle("hidden", !data.problems.length);
      problemsList.replaceChildren(...data.problems.map((p) => el("div", { class: "row problem" + (p.conflict ? " conflict" : "") },
        el("span", { html: icon("warn"), style: { display: "contents" } }),
        el("span", { class: "grow selectable" }, el("b", { text: p.title ? p.title.slice(0, 60) + ": " : "" }), p.message),
        p.conflict ? el("span", { class: "row choose" }, ...[["mine", "Keep mine"], ["etsy", "Use Etsy's"]].map(([keep, text]) =>
          el("button", { class: "btn small", text, onclick: () => settle(p.conflict, keep) })))
          : p.listing_id ? el("button", { class: "btn small", text: "Fix", onclick: () => fix(p.listing_id) }) : null)));

      tree.replaceChildren();
      if (!data.listings.length) {
        tree.append(el("div", { class: "empty", style: { padding: "30px", textAlign: "center" } },
          el("p", { text: data.problems.length ? "Only problems so far: fix them and they'll appear here as changes." : "There's nothing to send. Everything matches what you last downloaded from Etsy." }),
          el("button", { class: "btn", onclick: () => LOS.open("shop") }, "Open My Shop")));
      }
      for (const g of data.listings) {
        const open = !collapsed.has(g.listing_id);
        const kids = el("div", { class: "kids" + (open ? "" : " hidden") });
        const toggle = el("button", { class: "tg", "aria-label": open ? "Collapse" : "Expand", text: open ? "−" : "+",
          onclick: () => { collapsed.has(g.listing_id) ? collapsed.delete(g.listing_id) : collapsed.add(g.listing_id); render(); } });
        for (const ch of g.changes) kids.append(changeRow(g, ch));
        tree.append(el("div", { class: "node" },
          el("div", { class: "head" }, toggle, el("span", { html: icon("frame"), style: { display: "contents" } }),
            el("b", { text: g.title }), el("span", { class: "hint", text: `(${plural(g.changes.length, "change")})` }),
            el("button", { class: "linkish", text: "open", onclick: () => fix(g.listing_id) })),
          kids));
      }
      w.status([`${plural(c.changes, "change")} on ${plural(c.listings, "listing")}`, `${plural(c.problems, "problem")}`]);
    }

    function changeRow(g, ch) {
      const isNew = ch.kind === "photos";
      const label = ch.kind === "variation" && ch.variation ? `${ch.variation}: ${ch.label}` : ch.label;
      const longText = (ch.old + ch.new).length > 160;
      const oldEl = el("span", { class: "old" }), newEl = el("span", { class: "new" });
      const setText = (full) => {
        oldEl.textContent = full || !longText ? ch.old || "(empty)" : clip(ch.old);
        newEl.textContent = full || !longText ? ch.new || "(empty)" : clip(ch.new);
      };
      setText(false);
      let full = false;
      return el("div", { class: "change" },
        el("span", { text: label + ":" }), ...(isNew ? [] : [oldEl, el("span", { text: "→" })]), newEl,
        longText ? el("button", { class: "linkish", text: "show all", onclick: (e) => { full = !full; setText(full); e.target.textContent = full ? "show less" : "show all"; } }) : null,
        el("button", { class: "linkish", text: "undo", title: "Put this back to how it is on Etsy",
          onclick: async () => {
            const body = { listing_id: g.listing_id, field: ch.field };
            if (ch.kind === "variation") body.variation = ch.variation;
            try { await LOS.api("/api/discard", body); await LOS.loadListings(); LOS.refreshState(); }
            catch (e) { LOS.error(e); }
          } }));
    }
    const clip = (s) => { s = String(s || "").replace(/\s+/g, " "); return s.length > 70 ? s.slice(0, 67) + "..." : s || "(empty)"; };

    function fix(lid, tab) {
      const go = () => LOS.openListing(lid, tab);
      if (LOS.data.loaded) go(); else LOS.loadListings().then(go);
    }

    async function settle(conflict, keep) {
      try { await LOS.api("/api/settle", { ...conflict, keep }); await LOS.loadListings(); LOS.refreshState(); }
      catch (e) { LOS.error(e); }
    }

    async function discardAll() {
      const ok = await LOS.confirm("Undo every unsent change? Your listings go back to how they are on Etsy (as of your last download).",
        { ok: "Undo all", icon: "warn", title: "Undo all changes" });
      if (!ok) return;
      try { await LOS.api("/api/discard", {}); await LOS.loadListings(); LOS.refreshState(); } catch (e) { LOS.error(e); }
    }

    async function send() {
      const c = data.counts;
      const ok = await LOS.confirm(`Send ${plural(c.changes, "change")} on ${plural(c.listings, "listing")} to Etsy now?` +
        (data.activations ? `\n\n${plural(data.activations, "listing")} will be made live, and Etsy will charge its listing fee.` : "") +
        (c.problems ? `\n\n${plural(c.problems, "problem")} will be skipped.` : ""),
        { ok: "Send to Etsy", title: "Send changes" });
      if (!ok) return;
      const job = await LOS.runJob("/api/send", {}, { title: "Sending to Etsy", verb: "Sending your changes to Etsy...",
        describe: (job) => {
          const r = job.result || {};
          const fails = job.lines.filter((l) => l.startsWith("  ! ")).map((l) => l.slice(4));
          const box = el("div", { style: { display: "flex", flexDirection: "column", gap: "6px" } },
            el("div", { class: r.failed ? "note warn" : "note", text:
              `${plural(r.ok || 0, "update")} succeeded, ${r.failed || 0} failed` + (r.already_done ? `, ${r.already_done} were already done.` : ".") }));
          if (fails.length) {
            box.append(el("div", { class: "scrollbox", style: { maxHeight: "120px" } },
              ...fails.map((f) => {
                const [, lid, why] = f.match(/^(\d+): (.*)$/) || [null, null, f];
                const l = LOS.data.byId.get(lid);
                return el("div", { class: "row failed" }, el("span", { class: "grow selectable" }, l ? el("b", { text: l.title.slice(0, 60) + ": " }) : null, why),
                  l ? el("button", { class: "btn small", text: "Fix", onclick: () => { LOS.WM.top.close(true); fix(lid, /photo|image/i.test(why) ? "Photos" : undefined); } }) : null);
              })));
            if (fails.some((f) => f.includes("changed on Etsy since"))) {
              box.append(el("div", { class: "note warn", text: "Some listings were changed on Etsy since you last downloaded your shop. " +
                "We skipped them so the newer edits on Etsy aren't overwritten. Download your shop again: your changes are kept, and you can choose which version to use." }));
            }
            box.append(el("div", { class: "hint", text: "Anything that failed stays in Review Changes, so you can fix it and send again." }));
          }
          return box;
        } });
      if (job) load();
    }

    load();
    return w;
  }
})();
