/* «Лента денег»: рабочий стол дела, устроенный как программа видеомонтажа.
 *
 * Сверху схема: счета и деньги, которые идут между ними. Снизу таймлайн: слева направо время, у
 * каждого счёта своя дорожка. Полоса — деньги лежат на счёте, лента — переходят на другой счёт,
 * толщина — сумма, цвет — роль счёта. Обе части показывают один и тот же момент времени.
 *
 * Картинка полностью задаётся положением курсора (seek), а не историей кадров: её можно
 * перематывать, ставить на паузу и рендерить покадрово в видео.
 */

const NS = "http://www.w3.org/2000/svg";
const LABELS = 152; // место под номера счетов слева
const RULER = 36;

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const rub = (v) => Math.round(v).toLocaleString("ru-RU").replace(/\s/g, "\u202f") + "\u00a0₸";
const short = (v) =>
  v >= 1e6 ? (v / 1e6).toFixed(1).replace(".", ",") + "\u00a0млн"
  : v >= 1e5 ? Math.round(v / 1e3) + "\u00a0тыс"
  : v >= 1e4 ? String(Math.round(v / 100) / 10).replace(".", ",") + "\u00a0тыс"
  : Math.round(v).toLocaleString("ru-RU");

function el(tag, attrs = {}, parent = null, text = null) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== null) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}

/* Длинный номер (например, IBAN) не помещается у дорожки: оставляем начало и конец. */
const brief = (a) => (a.length > 13 ? `${a.slice(0, 5)}…${a.slice(-5)}` : a);

export function waited(minutes) {
  if (minutes < 1) return "сразу";
  if (minutes < 90) return `${Math.floor(minutes)} мин`; // вниз, как в текстах правил
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} ч`;
  return `${Math.round(minutes / 1440)} дн.`;
}

/* Порядок дорожек: источники сверху (последний — выше), посредники по времени, получатели снизу
 * (первый — ниже). Так ленты почти не пересекают полосы. */
function orderAccounts(flows) {
  const first = new Map(), gives = new Set(), takes = new Set();
  flows.forEach((f, i) => {
    for (const a of [f.from, f.to]) if (!first.has(a)) first.set(a, i);
    gives.add(f.from); takes.add(f.to);
  });
  const opened = flows[0].from; // с него всё началось: всегда наверху, даже если деньги вернутся
  const group = (a) => (a === opened ? -1 : !takes.has(a) ? 0 : gives.has(a) ? 1 : 2);
  return [...first.keys()].sort((a, b) =>
    group(a) - group(b) || (group(a) === 1 ? first.get(a) - first.get(b) : first.get(b) - first.get(a)));
}

function geometry(flows, width, top) {
  const accounts = orderAccounts(flows);
  const lane = new Map(accounts.map((a, i) => [a, i]));
  const biggest = Math.max(...flows.map((f) => f.amount));

  // Своих денег у счёта столько, сколько он отправил сверх полученного.
  const own = new Map(), balance = new Map();
  for (const a of accounts) { own.set(a, 0); balance.set(a, 0); }
  for (const f of flows) {
    balance.set(f.from, balance.get(f.from) - f.amount);
    own.set(f.from, Math.max(own.get(f.from), -balance.get(f.from)));
    balance.set(f.to, balance.get(f.to) + f.amount);
  }
  // Толщина считается от самой толстой полосы, чтобы сборщик не занял пол-экрана.
  const held = new Map(own);
  let widest = Math.max(biggest, ...own.values());
  for (const f of flows) {
    held.set(f.from, held.get(f.from) - f.amount);
    held.set(f.to, held.get(f.to) + f.amount);
    widest = Math.max(widest, held.get(f.to));
  }
  const scale = Math.min(30 / biggest, 58 / widest);
  const thick = (amount) => Math.max(1.5, amount * scale);

  // По горизонтали паузы сжаты логарифмом: видно, где ждали дольше, но место не пропадает.
  const right = 118, usable = width - LABELS - right;
  const gaps = flows.map((f, i) => (i ? Math.max(0, f.minute - flows[i - 1].minute) : 0));
  const longest = Math.log1p(Math.max(...gaps, 1));
  const steps = gaps.map((g, i) => (i ? 1 + 0.9 * Math.log1p(g) / longest : 0.9));
  const total = steps.reduce((a, b) => a + b, 0) + 0.95;
  const unit = usable / total;
  const half = clamp(unit * 0.36, 5, 40);
  let cursor = LABELS;
  const xs = steps.map((s) => (cursor += s * unit));

  // Верх и низ каждой полосы меняются при каждом приходе и уходе денег.
  const band = new Map(accounts.map((a) => [a, {
    top: -thick(own.get(a)) / 2, bottom: thick(own.get(a)) / 2, started: own.get(a) > 0, steps: [],
  }]));
  for (const a of accounts) {
    const b = band.get(a);
    if (!b.started) { b.top = 0; b.bottom = 0; continue; }
    const start = xs[flows.findIndex((f) => f.from === a || f.to === a)];
    b.steps.push([Math.max(LABELS, start - half - Math.min(46, unit * 0.5)), b.top, b.bottom]);
  }
  const ribbons = flows.map((f, i) => {
    const w = thick(f.amount), from = band.get(f.from), to = band.get(f.to);
    const down = lane.get(f.to) > lane.get(f.from);
    const x0 = xs[i] - half, x1 = xs[i] + half;
    let y0, y1;
    if (down) { y0 = from.bottom - w / 2; from.bottom -= w; } else { y0 = from.top + w / 2; from.top += w; }
    if (from.bottom - from.top < 1) { const m = (from.top + from.bottom) / 2; from.top = from.bottom = m; }
    from.steps.push([x0, from.top, from.bottom]);
    if (!to.steps.length) { to.top = -w / 2; to.bottom = w / 2; y1 = 0; }
    else if (down) { to.top -= w; y1 = to.top + w / 2; }
    else { to.bottom += w; y1 = to.bottom - w / 2; }
    to.steps.push([x1, to.top, to.bottom]);
    return { flow: f, index: i, w, x0, x1, y0, y1 };
  });

  // Дорожки ставятся друг под другом с учётом настоящей толщины полос.
  let y = top;
  const centre = new Map(), edges = new Map();
  for (const a of accounts) {
    const all = band.get(a).steps;
    const up = Math.max(12, ...all.map((s) => -s[1])), low = Math.max(12, ...all.map((s) => s[2]));
    centre.set(a, y + up + 9);
    edges.set(a, [y, y + up + low + 18]);
    y += up + low + 18;
  }
  const height = y + 6;
  for (const r of ribbons) { r.y0 += centre.get(r.flow.from); r.y1 += centre.get(r.flow.to); }
  return { accounts, band, centre, edges, ribbons, xs, half, height, bottom: y, unit,
           end: width - right, balance, own };
}

function bandPath(steps, centre, end) {
  let top = "", bottom = "";
  steps.forEach(([x, t, b], i) => {
    const until = i + 1 < steps.length ? steps[i + 1][0] : (b - t > 0.5 ? end : x);
    top += `${i ? "L" : "M"}${x},${centre + t}L${until},${centre + t}`;
    bottom = `L${until},${centre + b}L${x},${centre + b}` + bottom;
  });
  return top + bottom + "Z";
}

/* Схема над таймлайном: счета-узлы, внутри каждого уровень денег в этот момент. */
function places(flows, accounts, width, height) {
  const opened = flows[0].from, side = 74, top = 60, bottom = height - 58;
  const spots = new Map();
  if (flows.some((f) => f.to === opened) && accounts.length < 9) { // деньги вернулись: рисуем круг
    const order = [...new Set(flows.flatMap((f) => [f.from, f.to]))];
    order.forEach((a, i) => {
      const turn = Math.PI + (2 * Math.PI * i) / order.length;
      spots.set(a, [width / 2 + Math.cos(turn) * Math.min(width / 2 - side, 300),
                    (top + bottom) / 2 + Math.sin(turn) * (bottom - top) / 2]);
    });
    return { spots, radius: 20 };
  }
  const depth = new Map();
  for (const f of flows) {
    if (!depth.has(f.from)) depth.set(f.from, depth.has(f.to) ? Math.max(0, depth.get(f.to) - 1) : 0);
    if (!depth.has(f.to)) depth.set(f.to, depth.get(f.from) + 1);
  }
  const columns = [];
  for (const a of accounts) (columns[depth.get(a)] ||= []).push(a);
  const last = Math.max(1, columns.length - 1), gap = (width - 2 * side) / last;
  const rows = Math.max(1, Math.floor((bottom - top) / 54) + 1); // узел с двумя строками подписи
  let radius = 20;
  columns.forEach((column, i) => {
    const lines = Math.ceil(column.length / rows), step = Math.min(gap / (lines + 0.4), 88);
    if (lines > 1) radius = 12;
    column.forEach((a, k) => {
      const line = Math.floor(k / rows), inLine = Math.min(rows, column.length - line * rows);
      const at = inLine === 1 ? 0.5 : (k % rows) / (inLine - 1);
      const wave = column.length === 1 && columns.length > 3 ? (i % 2 ? 24 : -24) : 0;
      const shift = i === last ? -line * step : line * step;
      spots.set(a, [side + i * gap + shift, top + (bottom - top) * at + wave]);
    });
  });
  return { spots, radius };
}

const ICONS = { // Adobe Spectrum workflow icons, Apache-2.0
  start: "m9.74902,15.95508c-.39404,0-.78711-.10645-1.14453-.31738l-6.25439-3.70117c-.69189-.40918-1.10449-1.13281-1.10449-1.93652s.4126-1.52734,1.10449-1.93652l6.25439-3.70117c.70508-.41602,1.55029-.42188,2.26025-.01758.71094.40625,1.13525,1.13574,1.13525,1.9541v7.40234c0,.81836-.42432,1.54785-1.13525,1.9541-.3501.19922-.7334.2998-1.11572.2998Zm7.00098.04492h-.5c-1.24072,0-2.25-1.00977-2.25-2.25v-7.5c0-1.24023,1.00928-2.25,2.25-2.25h.5c1.24072,0,2.25,1.00977,2.25,2.25v7.5c0,1.24023-1.00928,2.25-2.25,2.25Z",
  play: "M4.74902,18.00391c-.39795,0-.79541-.10742-1.15332-.32129-.68604-.41016-1.0957-1.13281-1.0957-1.93164V4.24902c0-.79883.40967-1.52148,1.0957-1.93164.68555-.40918,1.51514-.42969,2.21924-.0498l10.70117,5.75098c.73047.39258,1.18408,1.15234,1.18408,1.98145s-.45361,1.58887-1.18408,1.98145l-10.70117,5.75098c-.33643.18164-.70166.27148-1.06592.27148Z",
  pause: "m6.75,18h-2.5c-1.24072,0-2.25-1.00977-2.25-2.25V4.25c0-1.24023,1.00928-2.25,2.25-2.25h2.5c1.24072,0,2.25,1.00977,2.25,2.25v11.5c0,1.24023-1.00928,2.25-2.25,2.25Zm9,0h-2.5c-1.24072,0-2.25-1.00977-2.25-2.25V4.25c0-1.24023,1.00928-2.25,2.25-2.25h2.5c1.24072,0,2.25,1.00977,2.25,2.25v11.5c0,1.24023-1.00928,2.25-2.25,2.25Z",
  end: "m10.25098,15.95508c-.38281,0-.76562-.10059-1.11572-.2998-.71094-.40625-1.13525-1.13574-1.13525-1.9541v-7.40234c0-.81836.42432-1.54785,1.13525-1.9541.71143-.40332,1.55615-.39746,2.26025.01758l6.25439,3.70117c.69189.40918,1.10449,1.13281,1.10449,1.93652s-.4126,1.52734-1.10449,1.93652l-6.25439,3.70117c-.35742.21094-.75098.31738-1.14453.31738ZM3.75,16h-.5c-1.24072,0-2.25-1.00977-2.25-2.25v-7.5c0-1.24023,1.00928-2.25,2.25-2.25h.5c1.24072,0,2.25,1.00977,2.25,2.25v7.5c0,1.24023-1.00928,2.25-2.25,2.25Z",
  full: "M12.75,14.93652h-5.5c-1.24072,0-2.25-1.00928-2.25-2.25v-5.5c0-1.24072,1.00928-2.25,2.25-2.25h5.5c1.24072,0,2.25,1.00928,2.25,2.25v5.5c0,1.24072-1.00928,2.25-2.25,2.25ZM7.25,6.43652c-.41357,0-.75.33643-.75.75v5.5c0,.41357.33643.75.75.75h5.5c.41357,0,.75-.33643.75-.75v-5.5c0-.41357-.33643-.75-.75-.75h-5.5ZM4.5,19h-2.25c-.68945,0-1.25-.56055-1.25-1.25v-2.25c0-.41406.33594-.75.75-.75s.75.33594.75.75v2h2c.41406,0,.75.33594.75.75s-.33594.75-.75.75ZM17.75,19h-2.25c-.41406,0-.75-.33594-.75-.75s.33594-.75.75-.75h2v-2c0-.41406.33594-.75.75-.75s.75.33594.75.75v2.25c0,.68945-.56055,1.25-1.25,1.25ZM18.25,5.25c-.41406,0-.75-.33594-.75-.75v-2h-2c-.41406,0-.75-.33594-.75-.75s.33594-.75.75-.75h2.25c.68945,0,1.25.56055,1.25,1.25v2.25c0,.41406-.33594.75-.75.75ZM1.75,5.25c-.41406,0-.75-.33594-.75-.75v-2.25c0-.68945.56055-1.25,1.25-1.25h2.25c.41406,0,.75.33594.75.75s-.33594.75-.75.75h-2v2c0,.41406-.33594.75-.75.75Z",
};
const picture = (name) => `<svg viewBox="0 0 20 20" aria-hidden="true"><path d="${ICONS[name]}"/></svg>`;
const control = (name, title) =>
  `<button type="button" class="${name}" title="${title}" aria-label="${title}">${picture(name)}</button>`;
const ROLES = { "источник": "source", "посредник": "middle", "сборщик": "hub", "получатель": "sink" };

export function createTape(root, data, options = {}) {
  const flows = data.flows, info = data.accounts;
  const role = (a) => ROLES[info[a].role] || "other";
  const duration = options.duration ?? clamp(flows.length * 0.95 + 1.2, 5, 15) * 1000;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  root.innerHTML = `
    <div class="monitor"><svg class="stage" role="img" aria-label="Счета дела и движение денег между ними"></svg>
      <div class="hud"><output class="clock"></output><span class="step"></span></div></div>
    <p class="caption" aria-live="polite"></p>
    <div class="bar" role="group" aria-label="Управление показом">
      ${control("start", "К началу (Home)")}${control("play", "Проиграть (пробел)")}${control("end", "К концу (End)")}
      <input type="range" min="0" max="1000" value="1000" aria-label="Момент времени">
      ${control("full", "На весь экран (F)")}
    </div>
    <div class="window"><svg class="lanes" role="img"></svg></div>`;
  const [stage, clock, count, caption, button, range, box, svg] = [".stage", ".clock", ".step",
    ".caption", ".play", "input", ".window", ".lanes"].map((q) => root.querySelector(q));
  svg.setAttribute("aria-label", data.title || "Движение денег по счетам");
  svg.setAttribute("tabindex", 0);

  let narrow = false, names = null;
  let geo, parts, scene, position = calm || options.still ? 1 : 0, playing = false, frame = 0, started = 0;
  const fullscreen = () => root.getRootNode().fullscreenElement === root;

  function openable(node, a) {
    if (!options.onAccount) return;
    node.classList.add("link");
    node.setAttribute("tabindex", 0);
    node.setAttribute("role", "button");
    node.addEventListener("click", () => options.onAccount(a));
    node.addEventListener("keydown", (e) => e.key === "Enter" && options.onAccount(a));
  }

  function drawStage() {
    const width = Math.max(320, root.clientWidth || 900);
    const height = fullscreen() ? Math.max(260, innerHeight - geo.height - 130) : options.height ?? 290;
    const { spots, radius } = places(flows, geo.accounts, width, height);
    stage.replaceChildren();
    stage.setAttribute("viewBox", `0 0 ${width} ${height}`);
    stage.style.height = `${height}px`;
    const defs = el("defs", {}, stage), key = Math.random().toString(36).slice(2);
    const biggest = Math.max(...flows.map((f) => f.amount)), edges = el("g", {}, stage);
    const compact = spots.size > 14, crowded = radius < 20;
    // Между одной парой счетов бывает несколько переводов: каждая дуга выгнута сильнее прошлой.
    const pairs = new Map();
    const paths = flows.map((f, i) => {
      const [ax, ay] = spots.get(f.from), [bx, by] = spots.get(f.to);
      const far = Math.hypot(bx - ax, by - ay) || 1, ux = (bx - ax) / far, uy = (by - ay) / far;
      const pair = `${f.from}>${f.to}`, again = pairs.get(pair) || 0;
      pairs.set(pair, again + 1);
      const bend = Math.min(26, far * 0.12) + again * 16, start = radius + 4, stop = radius + 9;
      const d = `M${ax + ux * start},${ay + uy * start}Q${(ax + bx) / 2 + uy * bend},${(ay + by) / 2 - ux * bend}`
        + ` ${bx - ux * stop},${by - uy * stop}`;
      el("path", { d, class: "route" }, edges);
      const path = el("path", { d, class: `flow ${role(f.from)}`,
        "stroke-width": 2 + 5 * (f.amount / biggest) }, edges);
      const length = path.getTotalLength(), tip = path.getPointAtLength(length);
      const before = path.getPointAtLength(Math.max(0, length - 6));
      path.setAttribute("stroke-dasharray", `${length} ${length}`);
      const turn = Math.atan2(tip.y - before.y, tip.x - before.x) * 180 / Math.PI;
      const arrow = el("path", { d: "M-4,-6L7,0L-4,6Z", class: `arrow ${role(f.from)}`,
        transform: `translate(${tip.x},${tip.y}) rotate(${turn})` }, edges);
      el("title", {}, path, `${f.tid}: ${f.from} → ${f.to}\n${rub(f.amount)}, ${f.at}`);
      return { path, arrow, length, index: i };
    });
    const peak = new Map(geo.accounts.map((a) => [a, geo.own.get(a)])), held = new Map(peak);
    for (const f of flows) {
      held.set(f.from, held.get(f.from) - f.amount);
      held.set(f.to, held.get(f.to) + f.amount);
      peak.set(f.to, Math.max(peak.get(f.to), held.get(f.to)));
    }
    const nodes = new Map(geo.accounts.map((a, i) => {
      const [x, y] = spots.get(a), id = `n${key}${i}`;
      el("circle", { cx: x, cy: y, r: radius - 3 }, el("clipPath", { id }, defs));
      const node = el("g", { class: `node ${role(a)}` }, stage);
      el("title", {}, node, `${a}${info[a].role ? `, ${info[a].role}` : ""}, ${info[a].level} риск ${info[a].score}`);
      el("circle", { cx: x, cy: y, r: radius, class: "rim" }, node);
      const level = el("rect", { x: x - radius, width: radius * 2, y: y + radius, height: 0,
        "clip-path": `url(#${id})`, class: "level" }, node);
      el("circle", { cx: x + radius * 0.74, cy: y - radius * 0.74, r: 5.5, class: `dot ${info[a].level}` }, node);
      const label = el("text", { x, y: y + radius + 17, class: "id" }, node, compact ? "" : brief(a));
      const sum = el("text", { x, y: y + radius + 33, class: "held-sum" }, node);
      openable(node, a);
      return [a, { node, level, label, sum, y, peak: peak.get(a) }];
    }));
    const coin = el("g", { class: "coin" }, stage);
    el("circle", { r: 13, class: "glow" }, coin); el("circle", { r: 6 }, coin);
    const price = el("text", { y: -16 }, coin);
    scene = { paths, nodes, coin, price, radius, crowded, limit: 0.005 * biggest,
      senders: new Set(flows.map((f) => f.from).filter((a) => !flows.some((f) => f.to === a))) };
  }

  function draw() {
    const width = Math.max(560, root.clientWidth || 900);
    geo = geometry(flows, width, RULER + (data.alarm ? 26 : 6));
    drawStage();
    svg.replaceChildren();
    svg.setAttribute("viewBox", `0 0 ${width} ${geo.height}`);
    // На телефоне рисунок не сжимается, а прокручивается вбок: иначе подписи не прочитать.
    narrow = (root.clientWidth || width) < width;
    svg.style.width = narrow ? `${width}px` : "";
    svg.style.height = `${geo.height}px`;
    box.style.overflowX = narrow ? "auto" : "";
    const id = `clip${Math.random().toString(36).slice(2)}`, defs = el("defs", {}, svg);
    const clip = el("rect", { x: 0, y: 0, height: geo.height, width: 0 }, el("clipPath", { id }, defs));

    el("rect", { x: 0, y: 0, width, height: RULER, class: "ruler" }, svg);
    const lanes = el("g", {}, svg);
    names = el("g", {});
    const back = el("rect", { y: RULER, width: LABELS - 14, height: geo.height - RULER, class: "back" }, names);
    for (const a of geo.accounts) {
      const y = geo.centre.get(a), edge = geo.edges.get(a);
      el("rect", { x: LABELS - 14, width: width - LABELS + 14, y: edge[0], height: edge[1] - edge[0] - 2,
        class: "lane" }, lanes);
      const label = el("g", { class: `account ${role(a)}` }, names);
      el("rect", { x: 0, y: edge[0], width: LABELS - 16, height: edge[1] - edge[0] - 2, class: "head-box" }, label);
      el("rect", { x: 0, y: edge[0], width: 5, height: edge[1] - edge[0] - 2, class: "swatch" }, label);
      el("text", { x: 14, y: y + (info[a].role ? -1 : 5), class: "id" }, label, brief(a));
      if (info[a].role) el("text", { x: 14, y: y + 13, class: "role" }, label, info[a].role);
      el("circle", { cx: LABELS - 29, cy: y, r: 5, class: `dot ${info[a].level}` }, label);
      el("title", {}, label, `Счёт ${a}: ${info[a].level} риск ${info[a].score}`);
      openable(label, a);
    }

    const money = el("g", { "clip-path": `url(#${id})` }, svg);
    for (const a of geo.accounts) {
      el("path", { d: bandPath(geo.band.get(a).steps, geo.centre.get(a), geo.end),
        class: `held ${role(a)}` }, money);
    }
    const ribbons = geo.ribbons.map((r) => {
      const middle = (r.x0 + r.x1) / 2, paint = `${id}g${r.index}`;
      const fade = el("linearGradient", { id: paint, gradientUnits: "userSpaceOnUse",
        x1: r.x0, x2: r.x1, y1: 0, y2: 0 }, defs);
      el("stop", { offset: 0, class: `stop ${role(r.flow.from)}` }, fade);
      el("stop", { offset: 1, class: `stop ${role(r.flow.to)}` }, fade);
      // Чуть заметный наклон: у строго горизонтальной ленты браузер не рисует градиент.
      const path = el("path", {
        d: `M${r.x0},${r.y0}C${middle},${r.y0} ${middle},${r.y1 + 0.01} ${r.x1},${r.y1 + 0.01}`,
        "stroke-width": r.w, stroke: `url(#${paint})`, class: "moved" }, svg);
      const length = path.getTotalLength();
      path.setAttribute("stroke-dasharray", `${length} ${length}`);
      const about = `${r.flow.tid}: ${r.flow.from} → ${r.flow.to}\n${rub(r.flow.amount)}, ${r.flow.at}`
        + (r.flow.reason ? `\n${r.flow.reason}` : "");
      el("title", {}, path, about);
      return { ...r, path, length };
    });

    // Метка первого сигнала лежит под подписями, чтобы не перечёркивать суммы.
    let flag = null;
    if (data.alarm) {
      const x = geo.xs[data.alarm.index] + geo.half + 6, left = x > geo.end - 220;
      flag = el("g", { class: "alarm" }, svg);
      el("line", { x1: x, x2: x, y1: RULER + 18, y2: geo.bottom - 4 }, flag);
      el("path", { d: `M${x - 6},${RULER + 5}h12v8l-6,6l-6,-6Z` }, flag);
      flag.x = x;
      el("text", { x: x + (left ? -12 : 12), y: RULER + 17, "text-anchor": left ? "end" : "start" },
        flag, data.alarm.text);
    }

    // Подписи: сумма у каждой ленты, если хватает места, иначе только у крупных.
    const texts = el("g", {}, svg);
    const room = Math.floor((geo.end - LABELS) / 58);
    const named = new Set([...ribbons].sort((a, b) => b.flow.amount - a.flow.amount).slice(0, room).map((r) => r.index));
    for (const r of ribbons) {
      if (!named.has(r.index)) continue;
      const middle = (r.x0 + r.x1) / 2, side = r.w / 2 + 6;
      // Справа у края стоит подпись «в конце схемы»: рядом с ней сумму пишем слева от ленты.
      const flip = middle + side + 56 > geo.end
        && Math.abs((r.y0 + r.y1) / 2 - geo.centre.get(r.flow.to)) < 26;
      let start = middle + side;
      if (flag && start < flag.x + 4 && start + 62 > flag.x) start = flag.x + 8; // не на черте
      r.text = el("text", { x: flip ? middle - side : start, y: (r.y0 + r.y1) / 2 + 4,
        class: "sum", "text-anchor": flip ? "end" : "start" }, texts, short(r.flow.amount));
    }
    // Сколько деньги ждали на счёте до следующей отправки.
    const waits = [], since = new Map();
    ribbons.forEach((r) => {
      const came = since.get(r.flow.from);
      if (came !== undefined) {
        const left = ribbons[came].x1, space = r.x0 - left, y = geo.centre.get(r.flow.from);
        const text = waited(r.flow.minute - flows[came].minute);
        const half = text.length * 3.6;
        // Подпись ставится туда, где полосу не пересекает чужая лента.
        const free = [0.5, 0.25, 0.75].map((k) => left + space * k).find((x) =>
          x - half > left && x + half < r.x0 && !ribbons.some((o) =>
            Math.min(o.y0, o.y1) < y + 8 && Math.max(o.y0, o.y1) > y - 8
            && o.x0 < x + half + 6 && o.x1 + (o.text ? 40 : 0) > x - half - 6 && o !== r && o.index !== came));
        if (free) waits.push({ at: r.x0, node: el("text", { x: free, y: y + 4, class: "wait" }, texts, text) });
        since.delete(r.flow.from);
      }
      since.set(r.flow.to, r.index);
    });
    // Где деньги остались в конце.
    const rests = [];
    for (const a of geo.accounts) {
      const steps = geo.band.get(a).steps, [, t, b] = steps[steps.length - 1];
      const left = geo.balance.get(a) + geo.own.get(a);
      if (left > 0.01 * Math.max(...flows.map((f) => f.amount)) && b - t > 0.5) {
        const y = geo.centre.get(a) + (t + b) / 2;
        const node = el("g", { class: "rest" }, texts);
        el("text", { x: geo.end + 8, y: y - 1 }, node, short(left) + "\u00a0₸");
        el("text", { x: geo.end + 8, y: y + 13, class: "role" }, node, "в конце схемы");
        rests.push({ at: geo.end - 40, node });
      }
    }
    // Линейка времени.
    const axis = el("g", { class: "axis" }, svg);
    let free = 0, day = ""; // где кончилась прошлая подпись
    ribbons.forEach((r) => {
      const x = geo.xs[r.index];
      el("line", { x1: x, x2: x, y1: RULER - 7, y2: RULER }, axis);
      if (x < free || x + 40 > width) return;
      el("text", { x: x + 4, y: RULER - 11 }, axis, (r.flow.day === day ? "" : `${r.flow.day} `) + r.flow.clock);
      free = x + (r.flow.day === day ? 44 : 84);
      day = r.flow.day;
    });

    const head = el("g", { class: "head" }, svg);
    el("line", { y1: 14, y2: geo.bottom }, head);
    el("path", { d: "M-7,2h14v9l-7,8l-7,-8Z" }, head);
    svg.appendChild(names); // номера счетов остаются на месте, когда рисунок прокручен
    if (narrow) back.setAttribute("width", LABELS - 8);
    parts = { clip, ribbons, waits, rests, flag, head };
  }

  /* Время под курсором: между переводами оно идёт равномерно. */
  function minuteAt(x) {
    const xs = geo.xs, last = flows.length - 1;
    if (x <= xs[0]) return flows[0].minute;
    if (x >= xs[last]) return flows[last].minute;
    const i = xs.findIndex((v) => v > x), from = flows[i - 1].minute;
    return from + (flows[i].minute - from) * (x - xs[i - 1]) / (xs[i] - xs[i - 1]);
  }

  function seek(p) {
    position = clamp(p);
    const from = LABELS, x = from + (geo.end - from) * position;
    parts.clip.setAttribute("width", x);
    let current = -1, moving = null;
    const held = new Map(geo.own);
    for (const r of parts.ribbons) {
      const done = clamp((x - r.x0) / (r.x1 - r.x0)), arc = scene.paths[r.index];
      for (const [path, length] of [[r.path, r.length], [arc.path, arc.length]]) {
        path.setAttribute("stroke-dashoffset", length * (1 - done));
        path.style.visibility = done > 0 ? "visible" : "hidden";
        path.classList.toggle("now", done > 0 && done < 1);
      }
      arc.arrow.style.opacity = clamp((done - 0.8) * 5);
      if (r.text) r.text.style.opacity = clamp((done - 0.35) * 3);
      if (done > 0) current = r.index;
      if (done > 0 && done < 1) moving = [r, done];
      held.set(r.flow.from, held.get(r.flow.from) - r.flow.amount * done);
      held.set(r.flow.to, held.get(r.flow.to) + r.flow.amount * done);
    }
    for (const [a, n] of scene.nodes) {
      const now = held.get(a), full = n.peak > 0 ? clamp(now / n.peak) : 0, size = 2 * (scene.radius - 3);
      const shown = now > scene.limit;
      n.level.setAttribute("y", n.y + scene.radius - 3 - size * full);
      n.level.setAttribute("height", shown ? size * full : 0);
      n.node.classList.toggle("full", shown);
      n.sum.textContent = shown && !(scene.crowded && scene.senders.has(a)) ? short(now) + "\u00a0₸" : "";
    }
    for (const w of parts.waits) w.node.style.opacity = clamp((x - w.at + 26) / 26);
    for (const w of parts.rests) w.node.style.opacity = clamp((x - w.at) / 26);
    if (parts.flag) parts.flag.style.opacity = x >= geo.xs[data.alarm.index] + geo.half ? 1 : 0;
    const finished = position >= 1;
    if (narrow) box.scrollLeft = finished ? svg.clientWidth : x - box.clientWidth * 0.75;
    parts.head.setAttribute("transform", `translate(${x},0)`);
    scene.coin.style.opacity = moving ? 1 : 0;
    if (moving) {
      const arc = scene.paths[moving[0].index], point = arc.path.getPointAtLength(arc.length * moving[1]);
      scene.coin.setAttribute("transform", `translate(${point.x},${point.y})`);
      scene.price.textContent = short(moving[0].flow.amount) + "\u00a0₸";
    }
    const f = flows[Math.max(0, current)], passed = minuteAt(x);
    const now = new Date(Date.parse(data.began + "Z") + passed * 6e4).toISOString();
    clock.textContent = `${now.slice(8, 10)}.${now.slice(5, 7)}  ${now.slice(11, 16)}`;
    count.textContent = `${current + 1} из ${flows.length}`
      + (passed >= 1 ? `, прошло ${waited(passed).replace("сразу", "")}` : "");
    const text = finished ? data.summary : current < 0 ? data.start
      : `Перевод ${current + 1} из ${flows.length}: ${f.from} → ${f.to}, ${rub(f.amount)}`
        + (f.pause != null ? `. Деньги ждали ${waited(f.pause)}` : "");
    if (caption.textContent !== text) caption.textContent = text;
    range.value = Math.round(position * 1000);
    range.style.setProperty("--done", `${position * 100}%`);
  }

  const face = () => {
    const title = playing ? "Пауза (пробел)" : "Проиграть (пробел)";
    if (button.title === title && button.dataset.state) return;
    button.innerHTML = picture(playing ? "pause" : "play");
    button.title = title;
    button.setAttribute("aria-label", title);
    button.dataset.state = playing ? "pause" : "play";
  };
  function tick(now) {
    seek((now - started) / duration);
    if (position >= 1) { playing = false; face(); return; }
    frame = requestAnimationFrame(tick);
  }
  function play() {
    if (position >= 1) position = 0;
    playing = true; started = performance.now() - position * duration; face();
    cancelAnimationFrame(frame); frame = requestAnimationFrame(tick);
  }
  function pause() { playing = false; cancelAnimationFrame(frame); face(); }
  const show = (p) => { pause(); seek(p); };
  const toggle = () => (playing ? pause() : play());
  /* К предыдущему или следующему переводу. */
  function jump(way) {
    const stops = [0, ...geo.ribbons.map((r) => (r.x1 + 1 - LABELS) / (geo.end - LABELS))];
    const next = way > 0 ? stops.find((s) => s > position + 0.002) ?? 1
      : stops.reverse().find((s) => s < position - 0.002) ?? 0;
    show(next);
  }
  const screen = () => (fullscreen() ? document.exitFullscreen() : root.requestFullscreen?.());
  /* Клавиши видеомонтажа: пробел или K — пуск, J и L — предыдущий и следующий перевод. */
  const KEYS = { " ": toggle, k: toggle, "л": toggle, j: () => jump(-1), "о": () => jump(-1),
    l: () => jump(1), "д": () => jump(1), home: () => show(0), end: () => show(1), f: screen, "а": screen };
  function key(event) {
    const action = !event.ctrlKey && !event.metaKey && !event.altKey && KEYS[event.key.toLowerCase()];
    if (!action || event.composedPath()[0].tagName === "INPUT") return false;
    if (event.key === " " && event.composedPath()[0].tagName === "BUTTON") return false;
    event.preventDefault(); event.stopPropagation(); action();
    return true;
  }

  box.addEventListener("scroll", () => names.setAttribute("transform", `translate(${box.scrollLeft},0)`));
  root.querySelector(".start").addEventListener("click", () => show(0));
  root.querySelector(".end").addEventListener("click", () => show(1));
  const wide = root.querySelector(".full");
  wide.hidden = !document.fullscreenEnabled;
  wide.addEventListener("click", screen);
  button.addEventListener("click", toggle);
  range.addEventListener("input", () => show(range.value / 1000));
  root.addEventListener("keydown", key);
  // Курсор времени тянется прямо по таймлайну.
  let dragging = false;
  const drag = (e) => {
    const at = svg.getBoundingClientRect(), x = (e.clientX - at.left) * svg.viewBox.baseVal.width / at.width;
    show((x - LABELS) / (geo.end - LABELS));
  };
  svg.addEventListener("pointerdown", (e) => {
    if (narrow || e.button || e.target.closest(".account")) return;
    dragging = true; svg.setPointerCapture(e.pointerId); drag(e);
  });
  svg.addEventListener("pointermove", (e) => dragging && drag(e));
  for (const name of ["pointerup", "pointercancel"]) svg.addEventListener(name, () => { dragging = false; });

  draw(); seek(position); face();
  let high = innerHeight;
  const resize = new ResizeObserver(() => {
    const same = Math.abs((root.clientWidth || 0) - (resize.width || 0)) < 2;
    if (same && (!fullscreen() || high === innerHeight) && resize.full === fullscreen()) return;
    resize.width = root.clientWidth; resize.full = fullscreen(); high = innerHeight; draw(); seek(position);
  });
  resize.width = root.clientWidth; resize.full = false;
  resize.observe(root);
  // Один раз проигрывается само, когда рисунок на экране: виден почти весь или, если он выше
  // окна, занимает его половину.
  const seen = new IntersectionObserver(([now]) => {
    const half = now.rootBounds && now.intersectionRect.height >= now.rootBounds.height / 2;
    if (now.intersectionRatio >= 0.6 || half) { seen.disconnect(); if (!calm && !options.still && !options.manual) play(); }
  }, { threshold: [0.1, 0.2, 0.3, 0.4, 0.5, 0.6] });
  seen.observe(options.manual ? svg : root);

  return { seek: (p) => { seek(p); face(); }, play, pause, key, duration,
           get position() { return position; }, get playing() { return playing; },
           destroy() { pause(); resize.disconnect(); seen.disconnect(); } };
}

const alive = new WeakMap();

export default function ({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector(".tape");
  const signature = JSON.stringify(data);
  const old = alive.get(root);
  if (old && old.signature === signature) return; // страница перерисовалась, данные те же
  if (old) old.tape.destroy();
  const tape = createTape(root, data, { onAccount: (a) => setTriggerValue("account", a) });
  alive.set(root, { signature, tape });
  return () => { tape.destroy(); alive.delete(root); };
}
