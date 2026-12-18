/* Library: pictures, designs, text and fonts to print from. Files are sent as they are;
   the small previews are made here in the browser. */
(function () {
  "use strict";
  const { el, iconEl, plural, when } = LOS;
  const LABEL = { picture: "Pictures", design: "Design files", text: "Text", font: "Fonts" };
  const ICON = { picture: "frame", design: "studio", text: "text", font: "text" };
  const PREVIEW = 360; // pixels
  const SHOW_WHOLE = 15 * 1024 * 1024; // bigger pictures show their preview, to save phone data

  LOS.register("library", { title: "Library", icon: "library", start: true, tool: true, side: 2, open: openLibrary });

  const size = (n) => n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(1) + " GB" : n >= 1024 ** 2 ? (n / 1024 ** 2).toFixed(1) + " MB"
    : (n ? Math.max(1, Math.round(n / 1024)) : 0) + " KB";
  const url = (item, what = "file") => `/library/${item.id}/${what}`;
  const extOf = (name) => (/\.([^.]+)$/.exec(name) || ["", ""])[1].toLowerCase();

  // ---------------------------------------------------------------- printing sizes
  const PAPER = [["A0", 84.1, 118.9], ["A1", 59.4, 84.1], ["A2", 42, 59.4], ["A3", 29.7, 42], ["A4", 21, 29.7], ["A5", 14.8, 21]];
  const cm = (px, dpi) => (px / dpi) * 2.54;
  function printSizes(item) {
    const at = (dpi) => `${cm(item.width, dpi).toFixed(0)} x ${cm(item.height, dpi).toFixed(0)} cm`;
    const short = Math.min(item.width, item.height), long = Math.max(item.width, item.height);
    const paper = PAPER.find(([, w, h]) => cm(short, 300) >= w - 0.1 && cm(long, 300) >= h - 0.1);
    return [["Sharpest up to", at(300) + (paper ? ` (covers ${paper[0]})` : "") + ", at 300 dots per inch"],
      ["Canvas up to", at(150) + ", at 150 dots per inch"]];
  }

  // ---------------------------------------------------------------- previews
  function toBlob(canvas, ext) {
    const make = (type) => new Promise((r) => canvas.toBlob(r, type, 0.85));
    const clear = ["png", "webp", "gif", "svg", "avif", "otf", "ttf", "woff", "woff2"].includes(ext); // may be see-through
    return clear ? make("image/png").then((b) => (b && b.size < 500 * 1024 ? b : make("image/jpeg"))) : make("image/jpeg");
  }
  async function makePreview(file, kind, ext) {
    const canvas = el("canvas");
    const g = canvas.getContext("2d");
    if (kind === "picture") {
      const src = URL.createObjectURL(file);
      try {
        const img = new Image();
        img.src = src;
        await img.decode();
        const w = img.naturalWidth || PREVIEW, h = img.naturalHeight || PREVIEW;
        const scale = ext === "svg" ? PREVIEW / Math.max(w, h) : Math.min(1, PREVIEW / Math.max(w, h));
        canvas.width = Math.max(1, Math.round(w * scale));
        canvas.height = Math.max(1, Math.round(h * scale));
        g.drawImage(img, 0, 0, canvas.width, canvas.height);
      } finally { URL.revokeObjectURL(src); }
    } else if (kind === "font") {
      const face = new FontFace("library-preview", await file.arrayBuffer());
      await face.load();
      document.fonts.add(face);
      canvas.width = PREVIEW; canvas.height = 250;
      g.fillStyle = "#fff"; g.fillRect(0, 0, PREVIEW, 250);
      g.fillStyle = "#000"; g.textAlign = "center";
      g.font = "110px library-preview"; g.fillText("Aa", PREVIEW / 2, 130, PREVIEW - 20);
      g.font = "34px library-preview"; g.fillText("The quick fox 123", PREVIEW / 2, 205, PREVIEW - 20);
      document.fonts.delete(face);
    } else return null;
    return toBlob(canvas, ext);
  }

  // ---------------------------------------------------------------- sending files
  /** Like LOS.api, but sends a file as it is and reports how much has gone. */
  function send(path, blob, progress) {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open("POST", path);
      x.setRequestHeader("X-Token", window.LOS_TOKEN);
      x.setRequestHeader("Content-Type", "application/octet-stream");
      if (progress) x.upload.onprogress = (e) => progress(e.loaded / (e.total || 1));
      x.onerror = () => reject(new Error("It didn't get through. Check your connection and try again."));
      x.onload = () => {
        if (x.status === 401) { location.href = "/login"; return; }
        let data = {};
        try { data = JSON.parse(x.responseText); } catch (e) { /* not ours */ }
        if (x.status === 200) resolve(data);
        else reject(new Error(data.error || `Something went wrong (error ${x.status}).`));
      };
      x.send(blob);
    });
  }

  /** Add the small preview to a picture that's already in the Library. */
  LOS.libraryPreview = async function (item, blob) {
    try {
      const p = await makePreview(blob, item.kind, item.ext);
      if (p) await send("/api/library/preview?id=" + item.id, p);
    } catch (e) { /* it shows an icon instead */ }
  };
  LOS.printSizes = printSizes;

  // ---------------------------------------------------------------- photos for a listing
  const PHOTO_SHORT = 2000; // pixels on the short side: sharp on Etsy, without giving away the print file
  const PHOTO_BYTES = 10 * 1024 * 1024;
  const PHOTO_TYPES = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", gif: "image/gif", webp: "image/webp" };
  const asItIs = (i) => PHOTO_TYPES[i.ext] && i.size <= PHOTO_BYTES && i.width && Math.min(i.width, i.height) <= PHOTO_SHORT;
  const usable = (i) => i.preview || asItIs(i);

  /** A picture from the Library as a file to put on a listing: a smaller JPEG copy if it's print sized. */
  async function listingPhoto(item) {
    const r = await fetch(url(item));
    if (r.redirected || r.status === 401) { location.href = "/login"; throw new Error("Please log on again."); }
    if (!r.ok) throw new Error(`${item.name} isn't in the Library any more.`);
    const blob = await r.blob();
    if (asItIs(item)) return new File([blob], item.name, { type: PHOTO_TYPES[item.ext] });
    const src = URL.createObjectURL(blob);
    try {
      const img = new Image();
      img.src = src;
      await img.decode();
      const w = img.naturalWidth || PHOTO_SHORT, h = img.naturalHeight || PHOTO_SHORT;
      const scale = item.ext === "svg" ? PHOTO_SHORT / Math.min(w, h) : Math.min(1, PHOTO_SHORT / Math.min(w, h));
      const canvas = el("canvas", { width: Math.round(w * scale), height: Math.round(h * scale) });
      const g = canvas.getContext("2d");
      g.fillStyle = "#fff"; // a JPEG can't be see-through
      g.fillRect(0, 0, canvas.width, canvas.height);
      g.imageSmoothingQuality = "high";
      g.drawImage(img, 0, 0, canvas.width, canvas.height);
      const out = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.92));
      if (!out) throw new Error("no picture");
      return new File([out], item.name.slice(0, -item.ext.length - 1) + ".jpg", { type: "image/jpeg" });
    } catch (e) {
      throw new Error(`This browser can't open ${item.name}. Add a JPG or PNG copy of it to the Library and use that.`);
    } finally { URL.revokeObjectURL(src); }
  }

  /** Choose pictures from the Library. Gives [{ name, preview, get }] in the order they were ticked. */
  LOS.pickFromLibrary = async function ({ max = Infinity, hint = "" } = {}) {
    let items;
    try { items = (await LOS.api("/api/library")).items.filter((i) => i.kind === "picture"); }
    catch (e) { LOS.error(e, "Library"); return []; }
    return new Promise((resolve) => {
      const picked = new Map();
      const find = el("input", { type: "search", placeholder: "Find by name", "aria-label": "Find by name", oninput: draw });
      const grid = el("div", { class: "libgrid" });
      const count = el("span", { class: "hint grow" });
      const use = el("button", { class: "btn default", onclick: () => {
        w.result = [...picked.values()].map((i) => ({ name: i.name, preview: i.preview ? url(i, "preview") : url(i), get: () => listingPhoto(i) }));
        w.close(true);
      } });
      const w = LOS.WM.open({ title: "Choose from Library", icon: "library", modal: true, width: 640, resizable: false,
        body: el("div", { class: "lib-pick" }, hint ? el("div", { class: "hint", text: hint }) : null,
          items.length ? find : null, grid,
          el("div", { class: "buttons" }, count, el("button", { class: "btn", text: "Cancel", onclick: () => w.close(true) }), use)) });

      function summary() {
        use.disabled = !picked.size;
        use.textContent = picked.size ? `Use ${plural(picked.size, "picture")}` : "Use pictures";
        count.textContent = max < Infinity ? `${picked.size} of ${max} chosen` : `${picked.size} chosen`;
      }
      function tile(item) {
        const ok = usable(item);
        const order = el("span", { class: "order" });
        const t = el("button", { class: "open", title: item.name, disabled: !ok, "aria-pressed": "false", onclick: () => {
          if (picked.has(item.id)) picked.delete(item.id);
          else if (max === 1) { picked.clear(); picked.set(item.id, item); }
          else if (picked.size >= max) return LOS.msgBox({ icon: "info", text: "A listing can have at most 20 photos." });
          else picked.set(item.id, item);
          mark();
        } },
          el("div", { class: "libpic" + (ok ? "" : " plain") }, ok
            ? el("img", { src: item.preview ? url(item, "preview") : url(item), alt: "", loading: "lazy" }) : iconEl("frame")),
          el("div", { class: "name", text: item.name }),
          el("div", { class: "meta", text: ok ? (item.width ? `${item.width} x ${item.height}` : size(item.size)) : "Needs a JPG or PNG copy" }));
        return el("div", { class: "libtile", "data-id": item.id }, order, t);
      }
      function mark() {
        const ids = [...picked.keys()];
        for (const t of grid.querySelectorAll(".libtile")) {
          const n = ids.indexOf(t.dataset.id);
          t.classList.toggle("sel", n >= 0);
          t.querySelector(".order").textContent = n >= 0 ? n + 1 : "";
          t.querySelector(".open").setAttribute("aria-pressed", String(n >= 0));
        }
        summary();
      }
      function draw() {
        const now = items.filter((i) => i.name.toLowerCase().includes(find.value.trim().toLowerCase()));
        grid.replaceChildren(...(now.length ? now.map(tile) : [el("div", { class: "empty" }, items.length ? "Nothing matches. Try a different name."
          : el("div", {}, el("b", { text: "There are no pictures in your Library yet." }), el("br"),
            "Add some there, then come back. What you've typed here will be kept.", el("br"), el("br"),
            el("button", { class: "btn", text: "Open Library", onclick: () => { w.close(true); LOS.open("library"); } })))]));
        mark();
      }
      w.result = [];
      w.resolve = resolve;
      draw();
    });
  };

  // ---------------------------------------------------------------- the window
  let reload = () => {};
  LOS.on("library", () => { if (LOS.WM.get("library")) reload(); }); // something was saved here from elsewhere
  function openLibrary() {
    if (LOS.WM.get("library")) return LOS.WM.get("library").restore();
    let lib = { items: [], used: 0, limit: null, max_file: 0, kinds: {} };
    const picked = new Set();
    const queue = [];
    let adding = false;

    const chooser = el("input", { type: "file", multiple: true, class: "hidden", onchange: () => { add([...chooser.files]); chooser.value = ""; } });
    const kind = el("select", { "aria-label": "Show", onchange: render }, el("option", { value: "", text: "Everything" }),
      ...Object.entries(LABEL).map(([value, text]) => el("option", { value, text })));
    const find = el("input", { type: "search", placeholder: "Find by name", "aria-label": "Find by name", oninput: render });
    const all = el("input", { type: "checkbox", onchange: () => {
      for (const i of shown()) all.checked ? picked.add(i.id) : picked.delete(i.id);
      render();
    } });
    const del = el("button", { class: "btn", text: "Delete", onclick: () => remove([...picked]) });
    const toolbar = el("div", { class: "toolbar filters" },
      el("button", { class: "btn default", text: "Add files", onclick: () => chooser.click() }),
      el("button", { class: "btn", text: "New text", onclick: () => textDialog() }), del, chooser,
      el("label", { class: "field show" }, "Show:", kind),
      el("label", { class: "field find" }, "Find:", find),
      el("label", { class: "field select-all" }, all, "Select all"));
    const status = el("div", { class: "lib-adding hidden" });
    const grid = el("div", { class: "libgrid" });
    const body = el("div", { class: "lib" }, status, grid);
    const w = LOS.WM.open({ id: "library", title: "Library", icon: "library", width: 760, height: 540, toolbar, body,
      bodyClass: "flush", status: ["Opening..."] });

    // files dragged anywhere onto the window
    let over = 0;
    const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
    w.el.addEventListener("dragenter", (e) => { if (hasFiles(e)) { e.preventDefault(); over++; body.classList.add("drop"); } });
    w.el.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
    w.el.addEventListener("dragleave", () => { over = Math.max(0, over - 1); if (!over) body.classList.remove("drop"); });
    w.el.addEventListener("drop", (e) => {
      if (!hasFiles(e)) return;
      e.preventDefault();
      over = 0;
      body.classList.remove("drop");
      add([...e.dataTransfer.files]);
    });

    const kindOf = (name) => Object.keys(lib.kinds).find((k) => lib.kinds[k].includes(extOf(name)));
    const shown = () => lib.items.filter((i) => (!kind.value || i.kind === kind.value) &&
      i.name.toLowerCase().includes(find.value.trim().toLowerCase()));

    async function load() {
      try {
        lib = await LOS.api("/api/library");
        chooser.accept = Object.values(lib.kinds).flat().map((x) => "." + x).join(",");
        const ids = new Set(lib.items.map((i) => i.id));
        for (const id of picked) if (!ids.has(id)) picked.delete(id);
        render();
      } catch (e) { LOS.error(e, "Library"); }
    }

    function picture(item, whole) {
      const showWhole = whole && item.kind === "picture" && item.size <= SHOW_WHOLE && item.preview;
      if (item.preview) return el("div", { class: "libpic" }, el("img", { src: url(item, showWhole ? "file" : "preview"), alt: "", loading: "lazy" }));
      if (item.start) return el("div", { class: "libpic plain" }, el("div", { class: "words", text: item.start }));
      return el("div", { class: "libpic plain" }, iconEl(ICON[item.kind]), el("div", { class: "badge", text: item.ext.toUpperCase() }));
    }

    function tile(item) {
      const box = el("input", { type: "checkbox", checked: picked.has(item.id), "aria-label": "Select " + item.name,
        onchange: () => { box.checked ? picked.add(item.id) : picked.delete(item.id); t.classList.toggle("sel", box.checked); summary(); } });
      const t = el("div", { class: "libtile" + (picked.has(item.id) ? " sel" : "") },
        el("label", { class: "pick" }, box),
        el("button", { class: "open", title: item.name, onclick: () => details(item) }, picture(item),
          el("div", { class: "name", text: item.name }),
          el("div", { class: "meta", text: item.width ? `${item.width} x ${item.height}` : size(item.size) })));
      return t;
    }

    function summary() {
      const now = shown();
      const n = now.filter((i) => picked.has(i.id)).length;
      all.checked = n > 0 && n === now.length;
      all.indeterminate = n > 0 && n < now.length;
      del.disabled = !picked.size;
      del.textContent = picked.size ? `Delete (${picked.size})` : "Delete";
      w.status([plural(now.length, "file") + (now.length < lib.items.length ? ` of ${lib.items.length}` : ""),
        size(lib.used) + " used" + (lib.limit ? " of " + size(lib.limit) : "")]);
    }

    function render() {
      // a ticked file that's filtered out of sight mustn't be deleted by surprise
      const now = shown();
      const ids = new Set(now.map((i) => i.id));
      for (const id of picked) if (!ids.has(id)) picked.delete(id);
      grid.replaceChildren(...(now.length ? now.map(tile) : [el("div", { class: "empty" }, lib.items.length
        ? "Nothing matches. Try a different name, or show Everything."
        : el("div", {}, el("b", { text: "Your Library is empty." }), el("br"),
          "Add the pictures, designs, text and fonts you print from.", el("br"), el("br"),
          el("button", { class: "btn", text: "Add files", onclick: () => chooser.click() })))]));
      summary();
    }

    // -- adding
    async function add(files) {
      const refused = [];
      for (const f of files) {
        if (!kindOf(f.name)) refused.push(`${f.name}: the Library can't keep this kind of file.`);
        else if (f.size > lib.max_file) refused.push(`${f.name}: too big (${size(f.size)}). The limit is ${size(lib.max_file)}.`);
        else if (!f.size) refused.push(`${f.name}: this file is empty.`);
        else queue.push(f);
      }
      if (adding) { if (refused.length) problems(refused); return; }
      adding = true;
      let done = 0;
      const line = el("div"), bar = el("div", { class: "progress" });
      status.replaceChildren(line, bar);
      while (queue.length) {
        const f = queue.shift();
        status.classList.remove("hidden");
        const show = (part) => {
          line.textContent = `Adding ${f.name} (${done + 1} of ${done + 1 + queue.length})... ${Math.floor(part * 100)}%`;
          const blocks = Math.max(0, Math.floor(((bar.clientWidth - 6) / 12) * part));
          if (bar.children.length !== blocks) bar.replaceChildren(...Array.from({ length: blocks }, () => el("i", { class: "block" })));
        };
        show(0);
        try {
          const { item } = await send("/api/library/add?name=" + encodeURIComponent(f.name), f, show);
          try {
            const p = await makePreview(f, item.kind, item.ext);
            if (p) await send("/api/library/preview?id=" + item.id, p);
          } catch (e) { /* this browser can't draw it (often TIFF or HEIC): it shows an icon instead */ }
          await load();
        } catch (e) { refused.push(`${f.name}: ${e.message}`); }
        done++;
      }
      adding = false;
      status.classList.add("hidden");
      if (refused.length) problems(refused);
      else if (done) LOS.sound("ding");
    }
    const problems = (list) => LOS.msgBox({ title: "Library", icon: "warn",
      text: `${plural(list.length, "file")} couldn't be added.`,
      body: el("div", { class: "scrollbox", style: { maxHeight: "160px" } }, ...list.map((t) => el("div", { text: t }))) });

    // -- deleting
    async function remove(ids, after) {
      const names = lib.items.filter((i) => ids.includes(i.id)).map((i) => i.name);
      if (!names.length) return;
      const ok = await LOS.confirm(`Delete ${names.length === 1 ? names[0] : plural(names.length, "file")} from the Library?\n\nThis can't be undone.`,
        { ok: "Delete", icon: "warn", title: "Delete from Library" });
      if (!ok) return;
      try {
        await LOS.api("/api/library/delete", { ids });
        if (after) after();
        await load();
      } catch (e) { LOS.error(e, "Library"); }
    }

    // -- one file
    async function details(item) {
      const editable = ["txt", "md"].includes(item.ext) && item.size <= 1024 * 1024;
      if (editable) return textDialog(item);
      const stem = item.name.slice(0, -item.ext.length - 1);
      const name = el("input", { type: "text", value: stem, maxlength: 120, "aria-label": "Name" });
      const facts = [["Type", item.ext.toUpperCase()], ["Size", size(item.size)],
        ...(item.width ? [["Pixels", `${item.width} x ${item.height}`], ...printSizes(item)] : []),
        ["Added", when(item.added * 1000)], ...(item.made_with ? [["Made with AI", item.made_with], ...(item.made_from ? [["Started from", item.made_from]] : []), ["Your words", item.prompt]] : [])];
      const close = async () => {
        if (name.value.trim() && name.value.trim() !== stem) {
          try { await LOS.api("/api/library/rename", { id: item.id, name: name.value }); }
          catch (e) { return LOS.error(e, "Library"); }
          load();
        }
        d.close(true);
      };
      const d = LOS.WM.open({ title: item.name, icon: ICON[item.kind], modal: true, width: 460, resizable: false,
        body: el("div", { class: "lib-detail" }, picture(item, true),
          item.preview || item.kind !== "picture" ? null :
            el("p", { class: "hint", text: "This browser can't show a preview, but the file is stored exactly as you added it." }),
          el("label", { class: "namerow" }, "Name:", name, "." + item.ext),
          el("dl", { class: "facts" }, ...facts.flatMap(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })])),
          el("div", { class: "buttons" },
            el("button", { class: "btn", text: "Delete", onclick: () => remove([item.id], () => d.close(true)) }),
            el("a", { class: "btn", href: url(item) + "?download", download: item.name, text: "Download" }),
            item.kind === "picture" && usable(item) && LOS.changeWithAI ? el("button", { class: "btn", text: "Change with AI", onclick: () => {
              d.close(true);
              LOS.changeWithAI({ name: item.name, get: () => listingPhoto(item) });
            } }) : null,
            el("button", { class: "btn default", text: "OK", onclick: close }))) });
    }

    async function textDialog(item) {
      let text = "";
      if (item) {
        try {
          const r = await fetch(url(item));
          if (!r.ok) throw new Error("That text couldn't be opened.");
          text = await r.text();
        } catch (e) { return LOS.error(e, "Library"); }
      }
      const stem = item ? item.name.slice(0, -item.ext.length - 1) : "";
      const name = el("input", { type: "text", value: stem, maxlength: 120, placeholder: "Name (optional)", "aria-label": "Name" });
      const area = el("textarea", { "aria-label": "Text", placeholder: "A quote, a title, a caption..." });
      area.value = text;
      const save = async () => {
        try {
          if (item) {
            if (area.value !== text) await LOS.api("/api/library/text", { id: item.id, text: area.value });
            if (name.value.trim() && name.value.trim() !== stem) await LOS.api("/api/library/rename", { id: item.id, name: name.value });
          } else await LOS.api("/api/library/text", { name: name.value, text: area.value });
          d.close(true);
          load();
        } catch (e) { LOS.error(e, "Library"); }
      };
      const d = LOS.WM.open({ title: item ? item.name : "New text", icon: "text", modal: true, width: 460, resizable: false,
        body: el("div", { class: "lib-detail" }, el("label", { class: "namerow", style: { marginBottom: "8px" } }, "Name:", name), area,
          item && item.made_with ? el("p", { class: "hint", text: `Written with AI: ${item.made_with}` }) : null,
          el("div", { class: "buttons" },
            item ? el("button", { class: "btn", text: "Delete", onclick: () => remove([item.id], () => d.close(true)) }) : null,
            item ? el("a", { class: "btn", href: url(item) + "?download", download: item.name, text: "Download" }) : null,
            el("button", { class: "btn", text: "Cancel", onclick: () => d.close(true) }),
            el("button", { class: "btn default", text: "Save", onclick: save }))) });
      LOS.focus(area);
    }

    reload = load;
    load();
    return w;
  }
})();
