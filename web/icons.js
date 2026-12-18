/* The icons: original pixel art drawn on a 16x16 grid. The logo comes from brand.js. */
(function () {
  const S = (inner) => `<svg viewBox="0 0 16 16" shape-rendering="crispEdges" aria-hidden="true">${inner}</svg>`;
  const R = (x, y, w, h, c) => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${c}"/>`;
  const box = (x, y, w, h, fill, line = "#000") =>
    R(x, y, w, h, line) + R(x + 1, y + 1, w - 2, h - 2, fill);
  const px = (pts, c) => pts.map(([x, y]) => R(x, y, 1, 1, c)).join("");
  const K = "#000", W = "#fff", G = "#c0c0c0", D = "#808080", N = "#000080", B = "#1084d0",
    A = "#ffb627", A2 = "#c8860a", BR = "#8b5a2b", SP = "#3a2208", GR = "#008000", RD = "#c00000",
    Y = "#ffd700", TL = "#008080";

  const spots = R(5, 6, 2, 1, SP) + R(9, 9, 2, 1, SP) + R(6, 10, 1, 1, SP) + R(10, 5, 1, 1, SP) + R(8, 7, 1, 1, SP);

  const I = {
    logo: window.BRAND.flask,
    shop: S(
      R(1, 2, 14, 4, K) + [0, 1, 2, 3, 4, 5].map(i => R(2 + i * 2, 3, 2, 2, i % 2 ? W : A)).join("") +
      R(2, 6, 12, 9, K) + R(3, 6, 10, 8, G) +
      box(3, 8, 6, 5, "#7fd4ff") + R(5, 10, 1, 1, SP) + R(7, 9, 1, 1, SP) +
      R(10, 8, 3, 6, BR) + R(12, 11, 1, 1, Y)),
    frame: S(box(1, 2, 14, 12, BR) + R(3, 4, 10, 8, A) + spots + R(2, 3, 12, 1, "#a8743e")),
    floppy: S(box(2, 2, 12, 12, N) + R(5, 3, 6, 4, G) + R(9, 4, 1, 2, N) + R(4, 9, 8, 4, W) +
      R(5, 10, 6, 1, D) + R(3, 3, 1, 1, K)),
    review: S(
      box(3, 2, 10, 13, BR) + R(4, 4, 8, 10, W) + box(6, 1, 4, 3, D) +
      R(5, 5, 6, 1, D) + px([[5, 9], [6, 10], [7, 11], [8, 10], [9, 9], [10, 8], [11, 7]], GR) +
      px([[5, 10], [6, 11], [7, 12], [8, 11], [9, 10], [10, 9], [11, 8]], GR)),
    add: S(
      R(2, 1, 9, 14, K) + R(3, 2, 7, 12, W) + R(5, 4, 4, 1, D) + R(5, 6, 4, 1, D) + R(5, 8, 3, 1, D) +
      R(9, 8, 7, 3, K) + R(11, 6, 3, 7, K) + R(10, 9, 5, 1, "#3c3") + R(12, 7, 1, 5, "#3c3")),
    history: S(
      `<circle cx="8" cy="8" r="6.6" fill="${A}" stroke="${K}" stroke-width="1"/>` +
      `<circle cx="8" cy="8" r="5" fill="${W}"/>` +
      R(8, 4, 1, 4, K) + R(8, 8, 3, 1, K) + R(8, 3, 1, 1, RD) + R(12, 8, 1, 1, D) +
      R(3, 8, 1, 1, D) + R(8, 12, 1, 1, D)),
    control: S(
      box(1, 2, 14, 12, G) + R(2, 3, 12, 1, N) +
      R(4, 6, 1, 6, K) + R(8, 6, 1, 6, K) + R(12, 6, 1, 6, K) +
      box(3, 9, 3, 2, RD) + box(7, 6, 3, 2, GR) + box(11, 8, 3, 2, B)),
    trends: S(
      R(2, 2, 1, 12, K) + R(2, 13, 12, 1, K) + box(4, 9, 3, 4, RD) + box(7, 6, 3, 7, GR) +
      box(10, 3, 3, 10, B) + px([[3, 11], [6, 8], [9, 5], [12, 2]], A2)),
    studio: S(
      `<path d="M8 2 C3 2 1 5 1 8 C1 12 4 14 8 14 C10 14 10 12 9 11 C8 10 9 9 11 9 C14 9 15 7 15 6 C15 3 12 2 8 2Z" fill="#e8c27a" stroke="${K}" stroke-width=".8"/>` +
      R(4, 5, 2, 2, RD) + R(7, 4, 2, 2, B) + R(10, 5, 2, 2, GR) + R(4, 9, 2, 2, Y)),
    orders: S(
      box(2, 6, 12, 9, A2) + box(1, 4, 14, 3, A) + R(7, 4, 2, 11, BR) + R(3, 9, 3, 1, "#7a4a0a")),
    library: S(R(1, 1, 14, 14, BR) + R(2, 2, 12, 5, "#5a3715") + R(2, 9, 12, 5, "#5a3715") +
      R(3, 2, 2, 5, RD) + R(5, 3, 2, 4, A) + R(7, 2, 2, 5, TL) + R(10, 3, 3, 4, W) + R(11, 4, 1, 1, GR) + R(10, 6, 3, 1, B) +
      R(3, 10, 3, 4, "#7fd4ff") + R(4, 11, 1, 1, Y) + R(7, 9, 2, 5, N) + R(9, 10, 2, 4, GR) + R(11, 9, 2, 5, A)),
    help: S(
      box(3, 1, 11, 14, N) + R(4, 13, 9, 1, W) + R(3, 1, 2, 14, "#00005a") +
      R(7, 4, 4, 1, W) + R(10, 5, 1, 2, W) + R(8, 7, 2, 1, W) + R(8, 8, 1, 1, W) + R(8, 10, 1, 1, W)),
    folder: S(R(1, 3, 6, 2, K) + R(2, 4, 4, 1, "#ffe680") + box(1, 5, 14, 9, Y) + R(2, 6, 12, 1, "#fff2a8")),
    computer: S(box(2, 1, 12, 9, G) + box(3, 2, 10, 7, TL) + R(4, 3, 3, 1, "#6fe0e0") +
      R(6, 10, 4, 1, D) + box(1, 11, 14, 4, G) + R(3, 13, 10, 1, D)),
    globe: S(`<circle cx="8" cy="8" r="6.6" fill="${B}" stroke="${K}" stroke-width="1"/>` +
      R(4, 4, 3, 2, "#2ea043") + R(5, 6, 2, 3, "#2ea043") + R(9, 8, 3, 2, "#2ea043") + R(10, 10, 2, 2, "#2ea043") +
      R(9, 3, 2, 1, "#2ea043")),
    paper: S(box(3, 1, 10, 14, W) + R(5, 4, 6, 1, D) + R(5, 6, 6, 1, D) + R(5, 8, 4, 1, D)),
    info: S(`<circle cx="8" cy="8" r="7" fill="${B}" stroke="${K}" stroke-width=".8"/>` +
      R(7, 3, 2, 2, W) + R(7, 6, 2, 6, W) + R(6, 6, 1, 1, W) + R(6, 11, 4, 1, W)),
    question: S(`<circle cx="8" cy="8" r="7" fill="${B}" stroke="${K}" stroke-width=".8"/>` +
      R(6, 3, 4, 1, W) + R(5, 4, 2, 1, W) + R(9, 4, 2, 2, W) + R(8, 6, 2, 1, W) + R(7, 7, 2, 2, W) + R(7, 10, 2, 2, W)),
    warn: S(`<path d="M8 1 L15 14 L1 14 Z" fill="${Y}" stroke="${K}" stroke-width=".9"/>` +
      R(7, 5, 2, 5, K) + R(7, 11, 2, 2, K)),
    error: S(`<circle cx="8" cy="8" r="7" fill="${RD}" stroke="${K}" stroke-width=".8"/>` +
      px([[5, 5], [6, 6], [7, 7], [8, 8], [9, 9], [10, 10], [10, 5], [9, 6], [6, 9], [5, 10],
          [6, 5], [7, 6], [9, 8], [10, 9], [9, 5], [8, 6], [6, 8], [5, 9]], W)),
    refresh: S(`<path d="M12.5 6 A5 5 0 1 0 13 9.5" fill="none" stroke="${GR}" stroke-width="2"/>` +
      `<path d="M10 2 L14 6 L9 7 Z" fill="${GR}"/>`),
    download: S(R(6, 1, 4, 7, GR) + `<path d="M3 7 L13 7 L8 12 Z" fill="${GR}"/>` + box(1, 12, 14, 3, G)),
    send: S(box(1, 6, 6, 5, G) + R(2, 7, 4, 3, TL) + `<circle cx="12" cy="8" r="3.4" fill="${B}" stroke="${K}" stroke-width=".7"/>` +
      R(7, 8, 3, 1, RD) + R(8, 7, 1, 3, RD)),
    price: S(`<path d="M1 8 L6 3 L15 3 L15 13 L6 13 Z" fill="${A}" stroke="${K}" stroke-width=".9"/>` +
      R(4, 7, 2, 2, W) + R(9, 5, 1, 6, K) + R(10, 5, 2, 1, K) + R(8, 8, 3, 1, K) + R(9, 10, 4, 1, K)),
    tags: S(`<path d="M1 7 L5 3 L12 3 L12 11 L5 11 Z" fill="#9cf" stroke="${K}" stroke-width=".9"/>` +
      `<path d="M4 10 L8 6 L15 6 L15 14 L8 14 Z" fill="${A}" stroke="${K}" stroke-width=".9"/>` + R(7, 9, 2, 2, W)),
    find: S(`<circle cx="6.5" cy="6.5" r="4.3" fill="#cfefff" stroke="${K}" stroke-width="1.4"/>` +
      `<path d="M9.6 9.6 L14.5 14.5" stroke="${BR}" stroke-width="2.6"/>` + R(4, 4, 2, 1, W)),
    section: S(R(1, 3, 6, 2, K) + box(1, 5, 14, 9, Y) + `<path d="M5 9 L10 9 L10 7 L13 10 L10 13 L10 11 L5 11 Z" fill="${GR}"/>`),
    hide: S(`<path d="M1 8 C4 3 12 3 15 8 C12 13 4 13 1 8 Z" fill="${W}" stroke="${K}" stroke-width=".9"/>` +
      `<circle cx="8" cy="8" r="2.4" fill="${D}"/>` + `<path d="M2 14 L14 2" stroke="${RD}" stroke-width="1.8"/>`),
    live: S(`<path d="M1 8 C4 3 12 3 15 8 C12 13 4 13 1 8 Z" fill="${W}" stroke="${K}" stroke-width=".9"/>` +
      `<circle cx="8" cy="8" r="2.6" fill="${GR}"/>` + R(8, 7, 1, 1, W)),
    trash: S(box(4, 4, 9, 11, G) + box(3, 2, 11, 3, G) + R(7, 1, 3, 1, K) +
      R(6, 6, 1, 7, D) + R(8, 6, 1, 7, D) + R(10, 6, 1, 7, D)),
    props: S(box(2, 1, 10, 13, W) + R(4, 4, 6, 1, D) + R(4, 6, 6, 1, D) +
      `<circle cx="11.5" cy="11.5" r="3.5" fill="${B}" stroke="${K}" stroke-width=".7"/>` + R(11, 9, 1, 1, W) + R(11, 11, 1, 3, W)),
    stock: S(box(1, 8, 7, 7, A2) + box(8, 8, 7, 7, A2) + box(4, 2, 7, 7, A) + R(7, 2, 1, 7, BR)),
    text: S(box(2, 1, 12, 14, W) + R(4, 4, 8, 1, K) + R(4, 6, 8, 1, K) + R(4, 8, 8, 1, K) + R(4, 10, 5, 1, K) +
      R(10, 10, 3, 3, GR) + R(11, 11, 1, 1, W)),
    key: S(`<circle cx="5" cy="8" r="3.3" fill="${Y}" stroke="${K}" stroke-width=".9"/>` + R(4, 7, 2, 2, K) +
      R(8, 7, 7, 2, K) + R(9, 8, 5, 0.01, Y) + R(12, 9, 1, 2, K) + R(14, 9, 1, 3, K)),
    display: S(box(1, 1, 14, 10, G) + R(2, 2, 12, 8, TL) + R(3, 7, 4, 2, A) + R(8, 4, 5, 5, "#5b1a7a") +
      R(6, 12, 4, 1, D) + R(4, 13, 8, 2, G)),
    sound: S(R(2, 6, 3, 4, K) + `<path d="M5 6 L9 2 L9 14 L5 10 Z" fill="${K}"/>` +
      `<path d="M11 5 Q13 8 11 11" stroke="${K}" fill="none" stroke-width="1.2"/>` +
      `<path d="M12.5 3 Q16 8 12.5 13" stroke="${K}" fill="none" stroke-width="1.2"/>`),
    shutdown: S(`<circle cx="8" cy="9" r="5.5" fill="none" stroke="${RD}" stroke-width="2"/>` +
      R(5, 2, 6, 4, G) + R(7, 1, 2, 8, RD)),
    // the phone menu button: three chunky bars with a 3D shadow
    burger: `<svg viewBox="0 0 11 10" shape-rendering="crispEdges">${R(0, 0, 10, 2, K)}${R(1, 2, 10, 1, D)}` +
      `${R(0, 4, 10, 2, K)}${R(1, 6, 10, 1, D)}${R(0, 8, 10, 2, K)}</svg>`,
    // title bar glyphs
    min: `<svg viewBox="0 0 8 7" shape-rendering="crispEdges">${R(1, 5, 6, 2, K)}</svg>`,
    max: `<svg viewBox="0 0 9 8" shape-rendering="crispEdges">${R(0, 0, 9, 8, K)}${R(1, 2, 7, 5, G)}</svg>`,
    restore: `<svg viewBox="0 0 8 8" shape-rendering="crispEdges">${R(2, 0, 6, 5, K)}${R(3, 2, 4, 2, G)}${R(0, 3, 6, 5, K)}${R(1, 5, 4, 2, G)}</svg>`,
    close: `<svg viewBox="0 0 8 7" shape-rendering="crispEdges">${px([[0, 0], [1, 0], [6, 0], [7, 0], [1, 1], [2, 1], [5, 1], [6, 1],
      [2, 2], [3, 2], [4, 2], [5, 2], [3, 3], [4, 3], [2, 4], [3, 4], [4, 4], [5, 4], [1, 5], [2, 5], [5, 5], [6, 5],
      [0, 6], [1, 6], [6, 6], [7, 6]], K)}</svg>`,
  };
  window.ICONS = I;
  // The new look draws Lucide line icons (lineicons.js); the Classic look keeps this pixel art.
  window.icon = (name) => document.documentElement.classList.contains("t26") && window.LINE_ICONS
    ? LINE_ICONS[name] || LINE_ICONS.paper : I[name] || I.paper;
})();
