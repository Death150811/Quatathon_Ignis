/* Заставка: что делает TRACE Lite, за 13 секунд.
 *
 * Шаги: обычный день → один крупный перевод → деньги идут дальше → одно дело с причинами.
 * Цифры приходят из Python и проверяются тестом по демо-файлу, здесь ничего не придумано.
 * Кадр полностью задаётся временем t (render), поэтому сцену можно поставить на паузу,
 * открыть на любом шаге и записать в видео покадрово.
 */

const NS = "http://www.w3.org/2000/svg";
const W = 1200, H = 440;
const NARROW = 640; // уже этого текст внутри рисунка не прочитать: итог выводится под ним
const INTRO = 1.2; // сцена начинается уже с движением, без пустого ожидания
export const STEPS = [0, 2, 4.8, 9.2]; // начало каждого шага, секунды
export const END = 12.8;

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
const ease = (v) => (v < 0.5 ? 4 * v ** 3 : 1 - (-2 * v + 2) ** 3 / 2);
const between = (t, a, b) => ease(clamp((t - a) / (b - a)));
const mix = (a, b, k) => a + (b - a) * k;
const rub = (v) => v.toLocaleString("ru-RU").replace(/\s/g, "\u202f") + "\u00a0₸";

function random(seed) { // одинаковые «случайные» точки при каждом запуске
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let x = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

function el(tag, attrs, parent, text) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  if (text !== undefined) node.textContent = text;
  parent.appendChild(node);
  return node;
}

export function createStory(root, data, options = {}) {
  const narrow = root.clientWidth > 0 && root.clientWidth < NARROW;
  root.classList.toggle("narrow", narrow);
  root.innerHTML = `
    <p class="caption" aria-live="polite"></p>
    <svg viewBox="0 0 ${W} ${H}" role="img"></svg>
    ${narrow ? '<div class="verdict"><strong></strong> оценка из 100<ul></ul><p></p></div>' : ""}
    <div class="bar">
      <button type="button" class="play"></button>
      <ol class="steps">${data.captions.map((c, i) =>
        `<li><button type="button" data-step="${i}"><i></i><span>${c.step}</span></button></li>`).join("")}</ol>
    </div>`;
  const caption = root.querySelector(".caption"), svg = root.querySelector("svg");
  const button = root.querySelector(".play"), steps = [...root.querySelectorAll("[data-step]")];
  svg.setAttribute("aria-label", data.captions.map((c) => c.text).join(" "));

  // Фон: счета и обычные переводы между ними.
  const next = random(7), dots = [], columns = 15, rows = 7;
  for (let i = 0; i < columns * rows; i++) {
    dots.push({
      x: 46 + ((i % columns) + 0.5 + (next() - 0.5) * 0.7) * ((W - 92) / columns),
      y: 20 + (Math.floor(i / columns) + 0.5 + (next() - 0.5) * 0.7) * ((H - 40) / rows),
      r: 3.4 + next() * 2.4,
    });
  }
  const n = data.accounts.length;
  const picks = [48, 41, 69, 21, 88, 43].slice(0, n); // какие точки окажутся участниками цепочки
  const others = dots.map((d, i) => ({ ...d, i })).filter((d) => !picks.includes(d.i));
  const field = el("g", {}, svg), lines = el("g", { class: "lines" }, field);
  const moves = Array.from({ length: 74 }, () => {
    const a = others[Math.floor(next() * others.length)];
    let b = others[Math.floor(next() * others.length)];
    for (let k = 0; k < 12 && (b === a || Math.hypot(a.x - b.x, a.y - b.y) > 330); k++) {
      b = others[Math.floor(next() * others.length)];
    }
    return { a, b, period: 2.6 + next() * 2.2, shift: next() * 5,
      line: el("line", { x1: a.x, y1: a.y, x2: b.x, y2: b.y }, lines),
      coin: el("circle", { r: 2.6, class: "small" }, field) };
  });
  others.forEach((d) => el("circle", { cx: d.x, cy: d.y, r: d.r, class: "other" }, field));

  // Цепочка: точки съезжаются в лестницу.
  const chain = el("g", {}, svg);
  const edge = narrow ? 110 : 96; // крупным подписям нужно больше места у края
  const goal = data.accounts.map((_, i) => ({ x: edge + i * ((W - 2 * edge) / (n - 1)), y: narrow ? 52 + i * 62 : 74 + i * 26 }));
  const biggest = Math.max(...data.transfers.map((x) => x.amount));
  const links = data.transfers.map((x) => ({
    ...x, path: el("path", { class: "moved", "stroke-width": 24 * x.amount / biggest }, chain),
    coin: el("circle", { r: 6, class: "coin" }, chain),
    sum: el("text", { class: "sum" }, chain, rub(x.amount)),
    wait: x.pause === null ? null : el("text", { class: "wait" }, chain, `через ${x.pause} мин`),
  }));
  const nodes = data.accounts.map((name, i) => ({
    from: dots[picks[i]], to: goal[i],
    dot: el("circle", { class: "node" }, chain),
    text: el("text", { class: "id" }, chain, name),
    time: el("text", { class: "time" }, chain, i ? data.transfers[i - 1].clock : data.transfers[0].day),
  }));

  // Итог: оценка и причины.
  const card = el("g", narrow ? { display: "none" } : {}, svg);
  const score = el("text", { x: 96, y: 372, class: "score" }, card, "0");
  el("text", { x: 96, y: 404, class: "small-text" }, card, "оценка из 100");
  const reasons = data.reasons.map((text, i) => {
    const g = el("g", {}, card);
    el("circle", { cx: 306, cy: 317 + i * 34, r: 4.5, class: "bullet" }, g);
    el("text", { x: 324, y: 323 + i * 34, class: "reason" }, g, text);
    return g;
  });
  const human = el("text", { x: 324, y: 426, class: "human" }, card, data.human);
  const verdict = root.querySelector(".verdict");
  if (verdict) {
    verdict.querySelector("strong").textContent = data.score;
    for (const text of data.reasons) {
      verdict.querySelector("ul").appendChild(document.createElement("li")).textContent = text;
    }
    verdict.querySelector("p").textContent = data.human;
  }

  let position = 0, playing = false, frame = 0, started = 0;

  function render(now) {
    position = clamp(now, 0, END);
    const time = position + INTRO;
    const quiet = between(time, 3.0, 4.2), gone = between(time, 6.0, 7.2);
    field.style.opacity = mix(mix(1, 0.42, quiet), 0.18, gone);
    for (const m of moves) {
      const phase = ((time + m.shift) % m.period) / m.period;
      const on = phase < 0.62, k = ease(clamp(phase / 0.62));
      m.coin.setAttribute("cx", mix(m.a.x, m.b.x, k)); m.coin.setAttribute("cy", mix(m.a.y, m.b.y, k));
      m.coin.style.opacity = on ? Math.sin(Math.PI * phase / 0.62) : 0;
      m.line.style.opacity = on ? 0.55 * Math.sin(Math.PI * phase / 0.62) : 0;
    }
    const line = between(time, 6.0, 7.3); // съезжаются в лестницу
    const at = nodes.map((p) => ({ x: mix(p.from.x, p.to.x, line), y: mix(p.from.y, p.to.y, line) }));
    const marked = between(time, 3.2, 3.9), judged = between(time, 10.4, 11.2);
    const arrival = links.map((_, i) => (i === 0 ? 4.9 : 7.3 + i * 0.68));
    nodes.forEach((p, i) => {
      const seen = i < 2 ? marked : between(time, arrival[i - 1] - 0.55, arrival[i - 1]);
      p.dot.setAttribute("cx", at[i].x); p.dot.setAttribute("cy", at[i].y);
      p.dot.setAttribute("r", mix(p.from.r, 12, Math.max(seen, line * 0.6)));
      p.dot.style.fill = `color-mix(in srgb, var(--high) ${judged * 100}%, `
        + `color-mix(in srgb, var(--muted) ${seen * 100}%, var(--edge)))`;
      p.dot.style.opacity = i < 2 ? 1 : mix(mix(1, 0.42, quiet), 1, line);
      p.text.setAttribute("x", at[i].x); p.text.setAttribute("y", at[i].y + (narrow ? 54 : 34));
      p.time.setAttribute("x", at[i].x); p.time.setAttribute("y", at[i].y + 54);
      p.text.style.opacity = seen; p.time.style.opacity = i ? seen * line : line;
    });
    links.forEach((x, i) => {
      const done = i === 0 ? between(time, 3.6, 4.9) : between(time, arrival[i] - 0.68, arrival[i]);
      const a = at[i], b = at[i + 1], dx = (b.x - a.x) * 0.5;
      x.path.setAttribute("d", `M${a.x},${a.y}C${a.x + dx},${a.y} ${b.x - dx},${b.y} ${b.x},${b.y}`);
      x.path.setAttribute("pathLength", 1);
      x.path.setAttribute("stroke-dasharray", "1 1"); x.path.setAttribute("stroke-dashoffset", 1 - done);
      x.path.style.visibility = done > 0 ? "visible" : "hidden";
      const flying = done > 0 && done < 1;
      x.coin.style.opacity = flying ? 1 : 0;
      if (flying) {
        const q = x.path.getPointAtLength(x.path.getTotalLength() * done);
        x.coin.setAttribute("cx", q.x); x.coin.setAttribute("cy", q.y);
      }
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      x.sum.setAttribute("x", mx + (narrow ? 76 : 8)); x.sum.setAttribute("y", my - 24); x.sum.style.opacity = clamp((done - 0.4) * 2.4);
      if (x.wait) { x.wait.setAttribute("x", mx - 8); x.wait.setAttribute("y", my + 40); x.wait.style.opacity = clamp((done - 0.4) * 2.4); }
    });
    const counted = between(time, 10.4, 11.8);
    card.style.opacity = clamp((time - 10.3) * 3);
    if (verdict) verdict.style.opacity = card.style.opacity;
    score.textContent = Math.round(data.score * counted);
    reasons.forEach((g, i) => {
      const k = between(time, 11.0 + i * 0.55, 11.6 + i * 0.55);
      g.style.opacity = k; g.setAttribute("transform", `translate(${(1 - k) * 14},0)`);
    });
    human.style.opacity = between(time, 12.9, 13.5);

    let step = 0;
    STEPS.forEach((s, i) => { if (position >= s) step = i; });
    if (caption.textContent !== data.captions[step].text) caption.textContent = data.captions[step].text;
    steps.forEach((b, i) => {
      const until = STEPS[i + 1] ?? END;
      b.style.setProperty("--done", `${clamp((position - STEPS[i]) / (until - STEPS[i])) * 100}%`);
      b.toggleAttribute("aria-current", i === step);
    });
  }

  const face = () => {
    button.textContent = playing ? "Пауза" : position >= END ? "Ещё раз" : "Смотреть";
    button.dataset.state = playing ? "pause" : "play";
  };
  function tick(now) {
    render((now - started) / 1000);
    if (position >= END) { playing = false; face(); return; }
    frame = requestAnimationFrame(tick);
  }
  function play(from = position >= END ? 0 : position) {
    playing = true; started = performance.now() - from * 1000; face();
    cancelAnimationFrame(frame); frame = requestAnimationFrame(tick);
  }
  function pause() { playing = false; cancelAnimationFrame(frame); face(); }
  button.addEventListener("click", () => (playing ? pause() : play()));
  steps.forEach((b, i) => b.addEventListener("click", () => play(STEPS[i])));

  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (calm || options.still) { render(END); face(); } else if (options.manual) { render(0); face(); } else play(0);
  return { seek: (t) => { render(t); face(); }, play, pause, duration: END, destroy: pause };
}

const alive = new WeakSet();

export default function ({ data, parentElement }) {
  const root = parentElement.querySelector(".story");
  if (alive.has(root)) return; // страница перерисовалась, сцена продолжается
  alive.add(root);
  const story = createStory(root, data);
  return () => { story.destroy(); alive.delete(root); };
}
