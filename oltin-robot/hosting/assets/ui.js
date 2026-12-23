// Panelning asboblari: sahifa bo'laklari, sonlar, vaqt, grafik. Robot haqida hech narsa bilmaydi.
'use strict';

// --- sahifa bo'laklari -----------------------------------------------------------------

/** Element yasaydi. Matn doim matnligicha qo'shiladi, hech qachon HTML bo'lib o'qilmaydi. */
function h(tag, props, ...kids) {
  const svg = tag === 'svg' || tag === 'path';
  const el = svg ? document.createElementNS('http://www.w3.org/2000/svg', tag) : document.createElement(tag);
  for (const [name, value] of Object.entries(props ?? {})) {
    if (value == null || value === false) continue;
    if (name === 'style') Object.assign(el.style, value);
    else if (name.startsWith('on') || name === 'value' || name === 'checked') el[name] = value;
    else el.setAttribute(name, value === true ? '' : value);
  }
  el.append(...kids.flat(Infinity).filter((k) => k != null && k !== false && k !== ''));
  return el;
}

/** Og'ir bo'lak (grafik): dep o'zgarmaguncha qayta chizilmaydi. */
function memo(key, dep, build) {
  const el = h('div', { 'data-key': key });
  el.dep = JSON.stringify(dep);
  el.build = build;
  return el;
}

function grow(el) {
  if (el.nodeType !== 1) return el;
  for (const x of [el, ...el.querySelectorAll('[data-key]')]) {
    if (x.build) x.append(x.build());
    x.build = null;
  }
  return el;
}

const HANDLERS = ['onclick', 'oninput', 'onchange', 'onsubmit'];

/** old ni now ko'rinishiga keltiradi. Fokus, yozilayotgan matn va surilgan joy o'zgarmaydi. */
function patch(old, now) {
  if (old.nodeName !== now.nodeName || old.dataset?.key !== now.dataset?.key || (now.build && old.dep !== now.dep)) {
    old.replaceWith(grow(now));
    return;
  }
  if (now.build) return;
  if (old.nodeType === 3) {
    if (old.data !== now.data) old.data = now.data;
    return;
  }
  for (const { name } of [...old.attributes]) if (name !== 'style' && !now.hasAttribute(name)) old.removeAttribute(name);
  for (const { name, value } of now.attributes) {
    if (name !== 'style' && old.getAttribute(name) !== value) old.setAttribute(name, value);
  }
  if (old.style.cssText !== now.style.cssText) old.style.cssText = now.style.cssText;
  for (const name of HANDLERS) old[name] = now[name];
  if (old.nodeName === 'INPUT' && !('own' in old.dataset)) { // data-own: qiymatini faqat odam o'zgartiradi
    old.checked = now.checked;
    if (old !== document.activeElement && old.value !== now.value) old.value = now.value;
  }
  const named = new Map([...old.children].filter((x) => x.dataset.key).map((x) => [x.dataset.key, x]));
  let at = old.firstChild;
  for (const kid of [...now.childNodes]) {
    const key = kid.dataset?.key;
    const same = key ? named.get(key) : at && !at.dataset?.key ? at : null;
    if (!same) {
      old.insertBefore(grow(kid), at);
      continue;
    }
    if (same === at) at = at.nextSibling;
    else old.insertBefore(same, at);
    patch(same, kid);
  }
  while (at) {
    const next = at.nextSibling;
    at.remove();
    at = next;
  }
}

// --- sonlar va vaqt -----------------------------------------------------------------------

function num(x, digits = 2, sign = false) {
  if (!Number.isFinite(x)) return '–';
  const [whole, rest] = Math.abs(x).toFixed(digits).split('.');
  const body = whole.replace(/\B(?=(\d{3})+$)/g, '\u00a0') + (rest ? '.' + rest : '');
  const zero = !/[1-9]/.test(body);
  return (zero ? '' : x < 0 ? '\u2212' : sign ? '+' : '') + body;
}

const two = (n) => String(n).padStart(2, '0');

function clock(ts) {
  const d = new Date(ts * 1000);
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
}

function date(ts) {
  const d = new Date(ts * 1000);
  const year = d.getFullYear() === new Date().getFullYear() ? '' : `.${d.getFullYear()}`;
  return `${two(d.getDate())}.${two(d.getMonth() + 1)}${year}`;
}

function when(ts) {
  return date(ts) === date(Date.now() / 1000) ? clock(ts) : `${date(ts)} ${clock(ts)}`;
}

/** Davomiylik so'z bilan: 3 daqiqa, 2 soat 10 daqiqa, 5 kun. */
function span(seconds) {
  const m = Math.floor(seconds / 60);
  if (m < 1) return `${Math.max(0, Math.floor(seconds))} soniya`;
  if (m < 60) return `${m} daqiqa`;
  if (m < 1440) return `${Math.floor(m / 60)} soat${m % 60 ? ` ${m % 60} daqiqa` : ''}`;
  return `${Math.floor(m / 1440)} kun`;
}

const capital = (text) => (text ? text[0].toUpperCase() + text.slice(1) : '');
const percent = (part) => `${part * 100}%`;

// --- izoh, xabar, savol -------------------------------------------------------------------

const tipBox = h('div', { class: 'tip', hidden: true });
const toasts = h('div', { class: 'toasts', role: 'status' });
document.addEventListener('DOMContentLoaded', () => document.body.append(tipBox, toasts));

function tip(x, y, rows) {
  tipBox.hidden = !rows;
  if (!rows) return;
  tipBox.replaceChildren(...rows.map((r, i) => h(i ? 'div' : 'strong', {}, r)));
  const { width, height } = tipBox.getBoundingClientRect();
  tipBox.style.left = `${Math.min(Math.max(8, x - width / 2), document.documentElement.clientWidth - width - 8)}px`;
  tipBox.style.top = `${y - height - 8 > 0 ? y - height - 8 : y + 28}px`;
}

function toast(text, bad = false) {
  const el = h('div', { class: bad ? 'toast bad' : 'toast' }, text);
  toasts.append(el);
  setTimeout(() => el.remove(), bad ? 9000 : 5000);
}

/** Bajarishdan oldin so'raydi. Xato bo'lsa, oyna yopilmaydi va sababini ko'rsatadi. */
function ask({ title, text, yes, danger = false, password = null, run }) {
  const error = h('p', { class: 'error', role: 'alert' });
  const field = password && h('input', { type: 'password', required: true, autocomplete: 'current-password' });
  const submit = async (e) => {
    e.preventDefault();
    go.disabled = true;
    error.textContent = '';
    try {
      await run(field?.value);
      box.close();
    } catch (x) {
      error.textContent = x.message;
      go.disabled = false;
    }
  };
  const go = h('button', { class: danger ? 'main danger' : 'main' }, yes);
  const box = h('dialog', { 'aria-labelledby': 'savol', onclose: () => box.remove() },
    h('form', { onsubmit: submit },
      h('h2', { id: 'savol' }, title),
      h('p', {}, text),
      field && h('label', { class: 'field' }, password, field),
      error,
      h('div', { class: 'row' },
        h('button', { type: 'button', onclick: () => box.close() }, 'Bekor qilish'), go))); // birinchi tugma: fokus shunga tushadi
  document.body.append(box);
  box.showModal();
}

// --- grafik ------------------------------------------------------------------------------

/** Grafik ustida sichqoncha, barmoq yoki strelka bilan yurish. at(ulush) → {x, rows}, step(ulush, ±1) → ulush. */
function scrub(plot, at, step) {
  const line = h('i', { class: 'cross', hidden: true });
  let pos = null;
  const show = (part) => {
    const s = at(Math.min(1, Math.max(0, part)));
    pos = s.x;
    line.hidden = false;
    line.style.left = percent(pos);
    const box = plot.getBoundingClientRect();
    tip(box.left + pos * box.width, box.top, s.rows);
  };
  const hide = () => {
    pos = null;
    line.hidden = true;
    tip();
  };
  plot.tabIndex = 0;
  plot.onpointermove = plot.onpointerdown = (e) => {
    const box = plot.getBoundingClientRect();
    show((e.clientX - box.left) / box.width);
  };
  plot.onpointerleave = plot.onblur = hide;
  plot.onkeydown = (e) => {
    const side = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!side) return;
    e.preventDefault();
    show(step(pos ?? 1, side));
  };
  plot.append(line);
}

function niceTicks(lo, hi, count = 4) {
  const raw = (hi - lo) / count || 1;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].find((k) => k * power >= raw * 0.999) * power;
  const out = [];
  for (let k = Math.ceil(lo / step - 1e-9); k * step <= hi + step * 1e-9; k++) out.push(k * step);
  return { step, ticks: out };
}

/**
 * Yig'ilgan natija chizig'i, noldan boshlanadi. points: [[vaqt, qiymat], …], show: qiymatni matn qiladi.
 * split: shu vaqtdan o'ngdagi qism alohida nomlanadi ({ts, text}).
 */
function lineChart({ points, show, label, split = null }) {
  const all = [[points[0][0], 0], ...points];
  const [t0, t1] = [all[0][0], all.at(-1)[0]];
  const values = all.map((p) => p[1]);
  const { step, ticks } = niceTicks(Math.min(...values), Math.max(...values));
  const lo = Math.min(...values, ticks[0]), hi = Math.max(...values, ticks.at(-1), lo + step);
  const X = (t) => (t1 > t0 ? (t - t0) / (t1 - t0) : 0.5);
  const Y = (v) => (hi - v) / (hi - lo);
  const path = all.map(([t, v], i) => `${i ? 'L' : 'M'}${(X(t) * 1000).toFixed(1)} ${(Y(v) * 100).toFixed(2)}`).join('');
  const zero = (Y(0) * 100).toFixed(2);
  const last = all.at(-1);
  const plot = h('div', { class: 'plot', role: 'img', 'aria-label': `${label}. Oxirgi qiymat ${show(last[1])}` },
    ticks.map((v) => h('i', { class: Math.abs(v) < step / 1e6 ? 'grid zero' : 'grid', style: { top: percent(Y(v)) } })),
    split && [h('i', { class: 'split', style: { left: percent(X(split.ts)) } }),
      h('span', { class: 'split-name', style: { left: percent(X(split.ts)) } }, split.text)],
    h('svg', { viewBox: '0 0 1000 100', preserveAspectRatio: 'none', 'aria-hidden': true },
      h('path', { class: 'area', d: `${path}L${X(t1) * 1000} ${zero}L${X(t0) * 1000} ${zero}Z` }),
      h('path', { class: 'line', d: path })),
    h('i', { class: 'end', style: { left: percent(X(last[0])), top: percent(Y(last[1])) } }));
  const near = (part) => {
    let best = 1;
    for (let i = 1; i < all.length; i++) if (Math.abs(X(all[i][0]) - part) <= Math.abs(X(all[best][0]) - part)) best = i;
    return best;
  };
  const mark = h('i', { class: 'end', hidden: true });
  plot.append(mark);
  scrub(plot, (part) => {
    const [t, v] = all[near(part)];
    mark.hidden = false;
    Object.assign(mark.style, { left: percent(X(t)), top: percent(Y(v)) });
    return { x: X(t), rows: [show(v), when(t), split && (t >= split.ts ? split.text : null)].filter(Boolean) };
  }, (part, side) => X(all[Math.min(all.length - 1, Math.max(1, near(part) + side))][0]));
  const wide = h('div', { class: 'axis-x' }, h('span', {}, date(t0)), h('span', {}, date(t1)));
  return h('figure', { class: 'chart' },
    h('div', { class: 'axis-y', 'aria-hidden': true }, ticks.map((v) => h('span', { style: { top: percent(Y(v)) } }, show(v, step)))),
    plot, wide);
}
