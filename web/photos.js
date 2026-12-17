/* Adding photos to a listing: the box used by Add Listings and by a listing's Photos tab. */
(function () {
  "use strict";
  const { el } = LOS;
  const MAX = 20;
  const tooMany = () => LOS.msgBox({ icon: "warn", text: `A listing can have at most ${MAX} photos.` });

  /** Add, reorder and remove it.photos: [{ name, url, path }]. it.have: how many the listing has
   *  on Etsy already. uploading(n): told +1 when a photo starts uploading and -1 when it's done. */
  LOS.photoBox = function (it, uploading) {
    const room = () => MAX - (it.have || 0) - it.photos.length;
    const file = el("input", { type: "file", accept: "image/*", multiple: true, class: "hidden",
      onchange: () => { LOS.addPhotos(it, [...file.files], uploading); file.value = ""; } });
    const fromLibrary = async () => {
      if (room() <= 0) return tooMany();
      const chosen = await LOS.pickFromLibrary({ max: room(),
        hint: "Photos are added in the order you choose them." + (it.have ? "" : " A listing's first photo is its main one.") });
      if (chosen.length) LOS.addPhotos(it, chosen, uploading);
    };
    const thumbs = el("div", { class: "thumbs" });
    const total = el("span", { class: "hint" });
    // only the photos are redrawn when one arrives, so it can't interrupt typing
    const draw = it.drawPhotos = () => {
      const move = (from, to) => { it.photos.splice(to, 0, it.photos.splice(from, 1)[0]); draw(); };
      total.textContent = `${(it.have || 0) + it.photos.length}/${MAX} photos`;
      thumbs.replaceChildren(...it.photos.map((p, i) => el("div", { class: "thumb" },
        p.url ? el("img", { src: p.url, alt: p.name }) : el("div", { class: "sunken", style: { width: "64px", height: "64px" } }),
        el("div", { text: it.have ? `New photo ${i + 1}` : i === 0 ? "Main photo" : `Photo ${i + 1}` }),
        p.uploading ? el("div", { class: "hint", text: p.waiting ? "getting it ready..." : "uploading..." }) : el("div", { class: "row" },
          el("button", { class: "btn small", text: "◀", disabled: i === 0, "aria-label": "Move left", onclick: () => move(i, i - 1) }),
          el("button", { class: "btn small", text: "✕", "aria-label": "Remove photo", onclick: () => { it.photos.splice(i, 1); draw(); } }),
          el("button", { class: "btn small", text: "▶", disabled: i === it.photos.length - 1, "aria-label": "Move right", onclick: () => move(i, i + 1) })))));
    };
    draw();
    const area = el("div", { class: "dropzone", style: { textAlign: "left" } }, thumbs,
      el("div", { class: "row", style: { marginTop: "4px" } },
        el("button", { class: "btn small", text: "Add photos...", onclick: () => file.click() }), file,
        el("button", { class: "btn small", text: "From Library...", onclick: fromLibrary }), total,
        el("span", { class: "hint desktop-only", text: "· or drop photos here" })));
    LOS.dropTarget(area, (files) => LOS.addPhotos(it, files, uploading));
    return area;
  };

  LOS.dropTarget = function (node, onFiles) {
    node.addEventListener("dragover", (e) => { e.preventDefault(); node.classList.add("over"); });
    node.addEventListener("dragleave", () => node.classList.remove("over"));
    node.addEventListener("drop", (e) => {
      e.preventDefault(); e.stopPropagation(); node.classList.remove("over");
      const files = [...e.dataTransfer.files].filter((f) => f.type.startsWith("image/"));
      if (files.length) onFiles(files);
    });
  };

  const readFile = (f) => new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error(`${f.name} couldn't be read. Try adding it again.`));
    reader.readAsDataURL(f);
  });

  /** files: from this device, or chosen with LOS.pickFromLibrary (those are fetched by get()). */
  let turn = Promise.resolve();
  LOS.addPhotos = function (it, files, uploading) {
    const redraw = () => it.drawPhotos && it.drawPhotos();
    for (const f of files) {
      if ((it.have || 0) + it.photos.length >= MAX) { tooMany(); break; }
      const p = { name: f.name, url: f.get ? f.preview : URL.createObjectURL(f), uploading: true, waiting: !!f.get, path: null };
      it.photos.push(p);
      uploading(1);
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
        uploading(-1);
        redraw();
      };
      // print files are big: open them one at a time, so a phone doesn't run out of memory
      if (f.get) turn = turn.then(upload);
      else upload();
    }
    redraw();
  };

  /** A photo added earlier that hasn't gone to Etsy yet: its picture, as a link for <img>. */
  LOS.uploadedPhoto = async function (path) {
    const r = await fetch("/api/new-photo?name=" + encodeURIComponent(path.split("/").pop()), { headers: { "X-Token": window.LOS_TOKEN } });
    return r.ok ? URL.createObjectURL(await r.blob()) : null;
  };
})();
