/* Add Listings Wizard: new draft listings, written from scratch (scratch.js) or copied from a template listing. */
(function () {
  "use strict";
  const { el, iconEl, plural, money } = LOS;
  const TITLE_MAX = 140;

  LOS.register("wizard", { title: "Add Listings", short: "Add", icon: "add", pin: 3, open: openWizard });

  function openWizard() {
    if (LOS.WM.get("wizard")) return LOS.WM.get("wizard").restore();
    const st = { step: 0, scratch: false, one: LOS.newScratch(), template: null, items: [newItem()], uploads: 0, check: null };
    const art = el("div", { class: "art", html: icon("logo") });
    const page = el("div", { class: "page" });
    const back = el("button", { class: "btn", text: "< Back", onclick: () => go(st.step - 1) });
    const next = el("button", { class: "btn default", text: "Next >", onclick: () => (st.step >= 4 ? w.close(true) : go(st.step + 1)) });
    const cancel = el("button", { class: "btn", text: "Cancel", onclick: () => w.close() });
    const body = el("div", { style: { display: "flex", flexDirection: "column", flex: "1", minHeight: "0" } },
      el("div", { class: "wizard" }, art, page), el("hr"),
      el("div", { class: "buttons", style: { marginTop: "0" } }, back, next, cancel));
    const w = LOS.WM.open({ id: "wizard", title: "Add Listings Wizard", icon: "add", width: 860, height: 690, body,
      onClose: async () => st.step >= 4 || (!dirty() && (st.scratch || !st.template)) ||
        LOS.confirm("Close the wizard? What you've typed in so far will be lost.", { ok: "Close", icon: "question" }) });

    function newItem(extra) { return Object.assign({ title: "", description: "", tags: [], section: "", photos: [] }, extra || {}); }
    const dirty = () => (st.scratch ? [st.one] : st.items).some((i) => i.title || i.description || i.photos.length);

    async function go(step) {
      if (st.scratch) return goScratch(step);
      if (step === 2 && !st.template) return LOS.msgBox({ icon: "info", text: "Choose a template listing first." });
      if (step === 3) {
        if (st.uploads) return LOS.msgBox({ icon: "info", text: "Please wait: photos are still uploading." });
        st.items = st.items.filter((i) => i.title || i.description || i.photos.length);
        if (!st.items.length) { st.items = [newItem()]; return LOS.msgBox({ icon: "info", text: "Add at least one new listing." }); }
        try { st.check = await LOS.api("/api/check-new", { items: payload() }); } catch (e) { return LOS.error(e); }
      }
      if (step === 4) return create();
      st.step = Math.max(0, step);
      render();
    }

    /** From scratch there's no template to choose, so step 1 is skipped. */
    async function goScratch(step) {
      if (step === 1) step = 0;
      if (step === 3) {
        if (st.uploads) return LOS.msgBox({ icon: "info", text: "Please wait: photos are still uploading." });
        next.disabled = true;
        try { st.one.problems = (await LOS.api("/api/check-scratch", { item: LOS.scratchItem(st.one) })).problems; }
        catch (e) { next.disabled = false; return LOS.error(e); }
        if (st.one.problems.length) step = 2;
      }
      if (step === 4) return create();
      st.step = step;
      render();
    }
    function begin(scratch) {
      st.scratch = scratch;
      go(scratch ? 2 : 1);
    }

    function payload() {
      return st.items.map((i) => ({ template_listing_id: st.template.listing_id, title: i.title.trim(),
        description: i.description, tags: i.tags, section: i.section, images: i.photos.map((p) => p.path) }));
    }

    let shown = 0; // the step on screen: moving to another one starts at its top
    function render() {
      back.disabled = st.step === 0 || st.step >= 4;
      next.classList.toggle("hidden", st.step === 0); // you go on by picking one of the two ways
      back.classList.toggle("hidden", st.step === 0);
      next.textContent = st.step === 3 ? (st.scratch ? "Create draft" : "Create drafts") : st.step >= 4 ? "Finish" : "Next >";
      next.disabled = (st.step === 1 && !st.template) || (st.step === 3 && !st.scratch && (!st.check || st.check.problems.length > 0));
      page.replaceChildren(...(st.scratch && st.step ? { 2: scratchPage, 3: checkScratch }[st.step] : [welcome, chooseTemplate, editItems, checkPage][st.step])());
      art.classList.toggle("hidden", st.step === 2 || (st.scratch && st.step === 3)); // forms get the whole width
      page.classList.toggle("roomy", st.step === 2 || (st.scratch && st.step === 3));
      if (shown !== st.step) LOS.toTop(page);
      shown = st.step;
      const f = page.querySelector("[data-focus]");
      if (f) LOS.focus(f);
    }

    function welcome() {
      return [
        el("h2", { text: "How do you want to start?" }),
        el("div", { class: "ways" },
          el("button", { class: "btn way", onclick: () => begin(true) }, iconEl("add"), el("span", {}, el("b", { text: "Start from scratch" }),
            el("span", { text: "Make one new listing. You add the photos, words, sizes and prices yourself." }))),
          el("button", { class: "btn way", onclick: () => begin(false) }, iconEl("frame"), el("span", {}, el("b", { text: "Copy one of my listings" }),
            el("span", { text: "Best for several similar prints. Each new one copies its sizes, prices, delivery and print partner." })))),
        el("div", { class: "note", text: "New listings are created as drafts, so they cost nothing until you publish them. Etsy wants a person to check each listing before it goes live, so you publish them yourself afterwards." }),
      ];
    }

    function chooseTemplate() {
      const search = el("input", { type: "search", placeholder: "Search your listings...", autofocus: true, style: { width: "100%" } });
      const list = el("div", { class: "listview templates", style: { flex: "1", minHeight: "180px" } });
      const card = el("div");
      const draw = () => {
        const q = search.value.trim().toLowerCase();
        const ls = LOS.data.listings.filter((l) => l.variations.length && (!q || l.title.toLowerCase().includes(q))).slice(0, 300);
        const t = el("table", {}, el("tbody", {}, ...ls.map((l) => el("tr", {
          class: st.template && st.template.listing_id === l.listing_id ? "sel" : "", tabindex: "0",
          onclick: () => { st.template = l; render(); },
          ondblclick: () => { st.template = l; go(2); },
          onkeydown: (e) => { if (e.key === "Enter") { st.template = l; render(); } } },
          el("td", { html: icon(l.type === "download" ? "floppy" : "frame"), style: { width: "26px" } }),
          el("td", { text: l.title }), el("td", { class: "num", style: { width: "70px" }, text: l.sizes ? plural(l.sizes, "size") : "1 size" }),
          el("td", { class: "num", style: { width: "120px" }, text: LOS.priceText(l) })))));
        list.replaceChildren(t);
        if (!ls.length) list.append(el("div", { class: "empty", text: LOS.data.loaded ? "No listings match." : "Loading your listings..." }));
      };
      search.addEventListener("input", draw);
      if (!LOS.data.loaded) LOS.loadListings().then(draw).catch(LOS.error);
      draw();
      if (st.template) {
        const t = st.template;
        card.append(el("fieldset", {}, el("legend", { text: "Template" }),
          el("div", { class: "row" }, el("span", { html: icon(t.type === "download" ? "floppy" : "frame"), style: { display: "contents" } }),
            el("b", { text: t.title })),
          el("div", { class: "hint", text: `${t.type === "download" ? "Digital download" : "Physical print"} · Section: ${t.section || "none"}` }),
          el("div", { class: "hint", text: t.variations.map((v) => `${v.variation || "One size"} ${money(v.price)}`).join(" · ") })));
      }
      return [el("h2", { text: "Choose a template listing" }),
        el("p", { class: "hint", text: "Pick a listing that's set up the way you want the new ones: same sizes, prices and shipping." }),
        search, list, card];
    }

    function editItems() {
      const startFrom = (files) => {
        const empty = st.items.length === 1 && !dirty();
        if (empty) st.items = [];
        for (const f of files) {
          const it = newItem({ title: f.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ") });
          st.items.push(it);
          addPhotos(it, [f]);
        }
        render();
      };
      const fromLibrary = async () => {
        const chosen = await LOS.pickFromLibrary({ hint: "Each picture you choose starts a new listing." });
        if (chosen.length) startFrom(chosen);
      };
      // A phone has nothing to drag from, so the button opens its photo library (or camera).
      const pick = el("input", { type: "file", accept: "image/*", multiple: true, class: "hidden",
        onchange: () => { const f = [...pick.files]; pick.value = ""; if (f.length) startFrom(f); } });
      const drop = el("div", { class: "dropzone" },
        el("div", { class: "desktop-only", text: "Drop photos here to start one new listing per photo" }),
        el("div", { class: "pocket-only", text: "Pick photos: each one starts a new listing" }),
        el("div", { class: "row choose" },
          el("button", { class: "btn", text: "Choose photos...", onclick: () => pick.click() }), pick,
          el("button", { class: "btn", text: "From Library...", onclick: fromLibrary })),
        el("div", { class: "hint", text: "(the photo's file name becomes the title; you can change it)" }));
      dropTarget(drop, startFrom);
      const cards = st.items.map((it, idx) => itemCard(it, idx));
      return [el("h2", { text: `Your new listings (${st.items.length})` }),
        el("p", { class: "hint", text: `Copying from: ${st.template.title}` }),
        drop, ...cards,
        el("div", {}, el("button", { class: "btn", text: "Add another listing", onclick: () => { st.items.push(newItem()); render(); page.scrollTop = page.scrollHeight; } }))];
    }

    function itemCard(it, idx) {
      const title = el("input", { type: "text", value: it.title, style: { width: "100%" }, autofocus: idx === st.items.length - 1 && !it.title });
      const count = el("span", { class: "counter" });
      const upd = () => { count.textContent = `${title.value.length}/${TITLE_MAX}`; count.classList.toggle("over", title.value.length > TITLE_MAX); };
      title.addEventListener("input", () => { it.title = title.value; upd(); });
      upd();
      const desc = el("textarea", { rows: 4, style: { width: "100%" }, text: it.description, placeholder: "Description" });
      desc.addEventListener("input", () => (it.description = desc.value));
      const tags = el("input", { type: "text", value: it.tags.join(", "), placeholder: "leave empty to copy the template's tags", style: { width: "100%" } });
      tags.addEventListener("input", () => (it.tags = tags.value.split(",").map((s) => s.trim()).filter(Boolean)));
      const sec = el("select", {}, el("option", { value: "", text: "(same as the template)" }), ...LOS.data.sections.map((s) => el("option", { value: s, text: s })));
      sec.value = it.section;
      sec.addEventListener("change", () => (it.section = sec.value));
      const photoArea = photoBox(it);
      return el("div", { class: "item-card" },
        el("div", { class: "row" }, el("b", { text: `New listing ${idx + 1}` }), el("span", { class: "grow" }),
          st.items.length > 1 ? el("button", { class: "btn small", text: "Remove", onclick: () => { st.items.splice(idx, 1); render(); } }) : null),
        el("div", { class: "form" },
          el("label", { text: "Title:" }), el("div", { class: "row" }, el("div", { class: "grow" }, title), count),
          el("label", { class: "top", text: "Description:" }), desc,
          el("label", { text: "Tags:" }), tags,
          el("label", { text: "Section:" }), el("div", {}, sec),
          el("label", { class: "top", text: "Photos:" }), photoArea));
    }

    /** A listing's photos: add, reorder and remove. */
    function photoBox(it) {
      const file = el("input", { type: "file", accept: "image/*", multiple: true, class: "hidden",
        onchange: () => { addPhotos(it, [...file.files]); file.value = ""; } });
      const fromLibrary = async () => {
        if (it.photos.length >= 20) return LOS.msgBox({ icon: "warn", text: "A listing can have at most 20 photos." });
        const chosen = await LOS.pickFromLibrary({ max: 20 - it.photos.length,
          hint: "Photos are added in the order you choose them. A listing's first photo is its main one." });
        if (chosen.length) addPhotos(it, chosen);
      };
      const thumbs = el("div", { class: "thumbs" });
      const total = el("span", { class: "hint" });
      // only the photos are redrawn when one arrives, so it can't interrupt typing
      const draw = it.drawPhotos = () => {
        total.textContent = `${it.photos.length}/20 photos`;
        thumbs.replaceChildren(...it.photos.map((p, i) => el("div", { class: "thumb" },
          p.url ? el("img", { src: p.url, alt: p.name }) : el("div", { class: "sunken", style: { width: "64px", height: "64px" } }),
          el("div", { text: i === 0 ? "Main photo" : `Photo ${i + 1}` }),
          p.uploading ? el("div", { class: "hint", text: p.waiting ? "getting it ready..." : "uploading..." }) : el("div", { class: "row" },
            el("button", { class: "btn small", text: "◀", disabled: i === 0, "aria-label": "Move left", onclick: () => { it.photos.splice(i - 1, 0, it.photos.splice(i, 1)[0]); draw(); } }),
            el("button", { class: "btn small", text: "✕", "aria-label": "Remove photo", onclick: () => { it.photos.splice(i, 1); draw(); } }),
            el("button", { class: "btn small", text: "▶", disabled: i === it.photos.length - 1, "aria-label": "Move right", onclick: () => { it.photos.splice(i + 1, 0, it.photos.splice(i, 1)[0]); draw(); } })))));
      };
      draw();
      const area = el("div", { class: "dropzone", style: { textAlign: "left" } }, thumbs,
        el("div", { class: "row", style: { marginTop: "4px" } },
          el("button", { class: "btn small", text: "Add photos...", onclick: () => file.click() }), file,
          el("button", { class: "btn small", text: "From Library...", onclick: fromLibrary }), total,
          el("span", { class: "hint desktop-only", text: "· or drop photos here" })));
      dropTarget(area, (files) => addPhotos(it, files));
      return area;
    }

    function dropTarget(node, onFiles) {
      node.addEventListener("dragover", (e) => { e.preventDefault(); node.classList.add("over"); });
      node.addEventListener("dragleave", () => node.classList.remove("over"));
      node.addEventListener("drop", (e) => {
        e.preventDefault(); e.stopPropagation(); node.classList.remove("over");
        const files = [...e.dataTransfer.files].filter((f) => f.type.startsWith("image/"));
        if (files.length) onFiles(files);
      });
    }

    const readFile = (f) => new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.onerror = () => reject(new Error(`${f.name} couldn't be read. Try adding it again.`));
      reader.readAsDataURL(f);
    });

    /** files: from this device, or chosen with LOS.pickFromLibrary (those are fetched by get()). */
    let turn = Promise.resolve();
    function addPhotos(it, files) {
      const redraw = () => { if (st.step === 2 && it.drawPhotos) it.drawPhotos(); };
      for (const f of files) {
        if (it.photos.length >= 20) { LOS.msgBox({ icon: "warn", text: "A listing can have at most 20 photos." }); break; }
        const p = { name: f.name, url: f.get ? f.preview : URL.createObjectURL(f), uploading: true, waiting: !!f.get, path: null };
        it.photos.push(p);
        st.uploads++;
        const upload = async () => {
          try {
            const file = f.get ? await f.get() : f;
            if (p.waiting) { p.waiting = false; redraw(); }
            p.path = (await LOS.api("/api/upload", { name: file.name, data: await readFile(file) })).path;
          } catch (e) {
            it.photos.splice(it.photos.indexOf(p), 1);
            LOS.error(e, "Photo upload");
          }
          p.uploading = false;
          st.uploads--;
          redraw();
        };
        // print files are big: open them one at a time, so a phone doesn't run out of memory
        if (f.get) turn = turn.then(upload);
        else upload();
      }
      redraw();
    }

    function scratchPage() { return LOS.scratchPage(st.one, photoBox(st.one)); }
    function checkScratch() {
      const one = st.one, download = one.type === "download";
      return [el("h2", { text: "Check your new listing" }),
        el("div", { class: "note", text: "This is roughly what buyers will see. Click Create draft to make it on Etsy. It'll be a draft, so nothing is published or charged." }),
        LOS.listingPreview({ title: one.title.trim(), description: one.description.trim(), type: one.type, shop: LOS.state && LOS.state.shop_name,
          photos: one.photos.map((p) => ({ small: p.url, big: p.url })),
          sizes: (download ? one.sizes.slice(0, 1) : one.sizes).map((s) => ({ name: download ? "" : s.name.trim(), price: s.price.replace(/[£,]/g, ""), quantity: s.quantity })) })];
    }

    function checkPage() {
      const c = st.check;
      const out = [el("h2", { text: "Check your new listings" })];
      if (c.problems.length) {
        out.push(el("div", { class: "note bad", text: `${plural(c.problems.length, "listing")} need fixing before the drafts can be made. Click Back to fix them.` }));
        out.push(el("div", { class: "scrollbox" }, ...c.problems.map((p) => el("div", { style: { marginBottom: "6px" } },
          el("b", { text: `New listing ${p.item + 1}${p.title ? ` (${p.title})` : ""}:` }),
          el("ul", { style: { margin: "2px 0" } }, ...p.messages.map((m) => el("li", { text: m })))))));
      } else {
        out.push(el("div", { class: "note", text: `All ${plural(c.ready, "new listing")} look good.` }));
        out.push(el("div", { class: "scrollbox" }, ...st.items.map((i) => el("div", { text: `• ${i.title} (${plural(i.photos.length, "photo")})` }))));
        out.push(el("p", { text: "Click Create drafts to make them on Etsy. They'll be drafts, so nothing is published or charged." }));
      }
      return out;
    }

    async function create() {
      const job = await LOS.runJob(...(st.scratch ? ["/api/create-scratch", { item: LOS.scratchItem(st.one) }] : ["/api/create", { items: payload() }]), { title: "Creating drafts", verb: "Creating your new draft listings on Etsy...",
        describe: (job) => el("div", { class: "note", text: `Created ${plural(job.result?.created?.length ?? 0, "draft")}` +
          (job.result?.failed ? `, ${job.result.failed} failed (see Details).` : ".") }) });
      if (!job || job.status !== "done") return;
      if (st.scratch) {
        if (!job.result.created.length) return; // the job's window said why: stay here, so nothing typed is lost
        LOS.rememberScratch(st.one);
      }
      st.step = 4;
      const created = job.result.created || [];
      back.disabled = true;
      next.textContent = "Finish";
      next.disabled = false;
      cancel.disabled = true;
      page.replaceChildren(
        el("h2", { text: "Your drafts are ready" }),
        el("p", { text: `${plural(created.length, "new draft listing")} made.` }),
        el("div", { class: "scrollbox" }, ...created.map((c) => el("div", { class: "row" },
          el("span", { class: "grow", text: "• " + c.title }),
          el("button", { class: "btn small", text: "Open", onclick: () => LOS.loadListings().then(() => LOS.openListing(c.listing_id)) })))),
        el("div", { class: "note", text: "Next: check each draft, then publish it. In My Shop, open a draft and set its Status to Live (Etsy charges its listing fee), or publish from Etsy's Shop Manager." }),
        el("div", { class: "row" }, st.scratch ? el("button", { class: "btn", text: "Make another like this", title: "Keeps everything but the title and photos",
          onclick: () => { st.one = LOS.newScratch(st.one); cancel.disabled = false; goScratch(2); } }) : null,
        el("button", { class: "btn", text: "Show my drafts in My Shop", onclick: () => { w.close(true); LOS.open("shop", { status: "draft" }); } })));
    }

    render();
    return w;
  }
})();
