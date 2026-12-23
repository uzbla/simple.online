// Panel: robot holatini o'qiydi, ko'rsatadi va unga buyruq yuboradi.
'use strict';

const EVERY = 3000; // brauzer panelni shuncha millisoniyada bir so'raydi
const SILENT = 60; // robot shuncha soniya jim tursa, ulanmagan hisoblanadi
const PAGE = 50; // jurnalda bir yo'la ko'rsatiladigan savdolar
const DEMO_DAYS = 30, DEMO_TRADES = 30; // haqiqiy pulga o'tishdan oldin demoda yig'iladigan eng kam tajriba
const LUCK = 4; // 12 ta tasodifiy bozorda 124 variantdan ko'pi bilan shunchasi sinovdan o'tgan
const TABS = [['holat', 'Holat'], ['savdolar', 'Savdolar'], ['strategiyalar', 'Strategiyalar'], ['xabarlar', 'Xabarlar'],
  ['sozlama', 'Sozlama']];
const VERDICT = { otdi: ["O'tdi", '✓', 'good'], otmadi: ["O'tmadi", '✕', 'bad'], kam: ['Savdo kam', '?', 'dim'] };

const S = {
  data: null, catalog: null, results: null, reports: new Map(), trades: new Map(), events: [],
  journal: null, rev: 0, event: 0, reportsAt: 0, resultsAt: -1, skew: 0, lost: '',
  told: null, // natijasi aytilgan buyruqlar
  draft: {}, // saqlanmagan sozlamalar; sonlar yozilganicha, matn bo'lib turadi
  search: '', only: 'hammasi', level: 'hammasi', opened: new Set(), rows: PAGE,
};
let csrf = document.body.dataset.csrf;

// --- server ------------------------------------------------------------------------------

async function call(query, body) {
  const options = body && { method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json', 'X-CSRF': csrf } };
  let answer;
  try {
    answer = await fetch(`api.php${query}`, { cache: 'no-store', ...options });
  } catch {
    throw new Error("Panel serveriga ulanib bo'lmadi. Internetni tekshiring.");
  }
  if (answer.status === 401) {
    location.reload(); // sessiya tugagan, kirish sahifasi ochiladi
    return new Promise(() => {});
  }
  const json = await answer.json().catch(() => null);
  if (!answer.ok || !json) throw new Error(json?.matn ?? `Server xatosi (${answer.status})`);
  return json;
}

async function load() {
  let d = await call(`?q=holat&rev=${S.rev}&event=${S.event}`);
  if (d.journal !== S.journal) { // boshqa hisob yoki robot bazasi yangilangan
    if (S.rev || S.event) d = await call('?q=holat&rev=0&event=0');
    Object.assign(S, { journal: d.journal, trades: new Map(), events: [], results: null, resultsAt: -1, reportsAt: -1 });
  }
  if (d.catalog && d.catalog !== S.catalog?.version) S.catalog = (await call('?q=katalog')).catalog;
  if (d.reports !== S.reportsAt) S.reports = new Map((await call('?q=hisobot')).reports.map((r) => [r.key, r]));
  if (d.rev !== S.resultsAt) S.results = await call('?q=natija');
  for (const t of d.trades) S.trades.set(t.id, t);
  Object.assign(S, { data: d, rev: d.rev, event: d.event, reportsAt: d.reports, resultsAt: d.rev, skew: d.now - Date.now() / 1000,
    events: [...S.events, ...d.events].slice(-500) });
  tellResults(d.commands);
}

let active = null, timer = 0;

function poll() {
  active ??= load().then(() => { S.lost = ''; }, (e) => { S.lost = e.message; }).then(() => {
    active = null;
    render();
    clearTimeout(timer);
    if (!document.hidden) timer = setTimeout(poll, EVERY);
  });
  return active;
}

/** Hozirgi so'rov tugashini kutib, yangisini yuboradi: natijada shu damgacha qilingan hamma ish ko'rinadi. */
async function refresh() {
  await active;
  await poll();
}

async function send(amal, more = {}) {
  const answer = await call('', { amal, ...more });
  csrf = answer.csrf ?? csrf;
  await refresh();
}

/** Tugma bosilganda: bajaradi, natijasini yoki xatosini pastda ko'rsatadi. */
async function act(run, done) {
  try {
    await run();
    if (done) toast(done);
  } catch (e) {
    toast(e.message, true);
  }
}

const SENT = 'Robotga yuborildi';
const pending = (c) => ['navbatda', 'yuborildi'].includes(c.state);

function tellResults(commands) {
  const done = commands.filter((c) => !pending(c));
  if (S.told) for (const c of done.filter((x) => !S.told.has(x.id)).reverse()) toast(c.result || 'Buyruq bajarilmadi', c.state !== 'bajarildi');
  S.told = new Set([...(S.told ?? []), ...done.map((c) => c.id)]);
}

// --- hisob-kitob ---------------------------------------------------------------------------

const status = () => S.data.status ?? {};
const now = () => Date.now() / 1000 + S.skew;
const silence = () => now() - S.data.seen;
const robotNow = () => (status().ts ?? S.data.seen) + silence();
const unit = () => ({ USD: '$' })[status().account?.currency] ?? status().account?.currency ?? '$';
const money = (x, sign = false) => `${num(x, 2, sign)}\u00a0${unit()}`;
const tone = (x) => (x > 0.004 ? 'good' : x < -0.004 ? 'bad' : '');
const signed = (x) => h('span', { class: tone(x) }, money(x, true));
const inR = (x) => `${num(x, 1, true)}R`;
const strategy = (sid) => S.catalog?.strategies.find((x) => x.sid === sid);
const title = (sid) => `${sid}. ${strategy(sid)?.name ?? 'strategiya'}`;
const isOpen = (t) => ['yuborilmoqda', 'kutmoqda', 'ochiq'].includes(t.state);
const newest = (field) => (a, b) => (b[field] ?? 0) - (a[field] ?? 0) || b.id - a.id;

function saved(key) {
  const raw = S.data.settings.values[key] ?? S.catalog?.defaults?.[key];
  return key === 'strategies' ? (S.catalog?.keys ?? []).filter((k) => (raw ?? []).includes(k)) : raw;
}

const field = (key) => S.catalog?.fields.find((f) => f.key === key);
const parse = (raw) => (/^\d+([.,]\d+)?$/.test(raw.trim()) ? Number(raw.trim().replace(',', '.')) : NaN);
const value = (key) => S.draft[key] ?? saved(key);

// Sinov faqat shu hisobda qilingan bo'lsa hisobga olinadi: spred va komissiya har hisobda boshqacha
const proof = (key) => (S.reports.get(key)?.here ? S.reports.get(key) : null);
const passed = () => (S.catalog?.keys ?? []).filter((k) => proof(k)?.verdict === 'otdi');
const wide = () => S.catalog.keys.filter(proof).length > 20; // ko'p variant sinalsa, omad bilan o'tganlari ham chiqadi
const lucky = () => (wide() && passed().length <= LUCK ? ` Tasodifiy narxlarda ham ${LUCK} tagachasi o'tishi mumkin, `
  + 'asosiy sinov demoda.' : '');
const same = (a, b) => a.length === b.length && a.every((k) => b.includes(k));
// Birga sinov qaysi sozlama bilan o'tkazilgan bo'lsa, faqat shunga guvoh: risk oshsa, pasayish ham oshadi
const outdated = (all) => Object.entries(all.settings ?? {}).some(([key, x]) =>
  (Array.isArray(x) ? !same(x, saved(key)) : x !== saved(key)));
// Risk ikki barobar kamaysa, eng kichik lot uchun ikki barobar ko'p balans kerak
const needs = (r) => Math.ceil(r.min_balance * (r.risk_pct ?? saved('risk_pct')) / saved('risk_pct'));

/** Yozilgan son yaramasa, nima yozish kerakligini aytadi. */
function mistake(f, raw) {
  const x = parse(raw), whole = f.kind === 'butun';
  if (x >= f.lo && x <= f.hi && (!whole || Number.isInteger(x))) return null;
  return `${f.lo} dan ${f.hi} gacha ${whole ? 'butun ' : ''}son yozing`;
}

function change(key, x) {
  const back = typeof x === 'string' ? parse(x) === saved(key) : JSON.stringify(x) === JSON.stringify(saved(key));
  if (back) delete S.draft[key];
  else S.draft[key] = x;
  render();
}

function changes() {
  let count = 0, wrong = null;
  const values = {};
  for (const [key, x] of Object.entries(S.draft)) {
    if (key === 'strategies') {
      const before = new Set(saved(key)), after = new Set(x);
      count += [...before].filter((k) => !after.has(k)).length + x.filter((k) => !before.has(k)).length;
    } else count++;
    values[key] = typeof x === 'string' ? parse(x) : x;
    if (typeof x === 'string' && mistake(field(key), x)) wrong = `${field(key).label}: ${mistake(field(key), x)}`;
  }
  return { count, wrong, values };
}

/** Robot hozir nima qilyapti: sarlavha, izoh va rang. */
function condition() {
  const d = S.data, s = status();
  const reasons = (s.reasons ?? []).map(capital);
  if (!d.seen) return { title: 'Robot hali ulanmagan', lines: [], tone: 'off' };
  if (silence() > SILENT) {
    return { title: 'Robot javob bermayapti', tone: 'bad', lines: [`Oxirgi aloqa ${span(silence())} oldin. Robot turgan `
      + "kompyuter yoniqligini, internetni va robot oynasi ochiqligini tekshiring. Ochiq savdolarning SL va TP si brokerda turibdi."] };
  }
  const wait = !!s.running === d.settings.running ? [] : [`${SENT}, javobi kutilyapti.`];
  const paused = d.switched ? "Panelga boshqa hisob yoki boshqa kompyuterdagi robot ulandi, shuning uchun savdo to'xtatildi. "
    + "Hammasi joyida bo'lsa, «Ishga tushirish» ni bosing." : 'Yangi savdo ochilmaydi. Ochiq savdolar kuzatib boriladi.';
  const count = s.settings?.values?.strategies?.length;
  switch (s.state) {
    case 'yoqilmoqda': return { title: 'Yoqilyapti', lines: reasons, tone: 'off' };
    case 'xato': return { title: 'Savdo qila olmayapti', lines: reasons, tone: 'bad' };
    case 'toxtatilgan': return { title: "To'xtatilgan", tone: 'off',
      lines: wait.length ? wait : [paused, ...reasons] };
    case 'limit': return { title: "Limit to'ldi", lines: [...wait, ...reasons], tone: 'warn' };
    case 'kutmoqda': return { title: 'Kutyapti', lines: [...wait, ...reasons], tone: 'warn' };
    case 'ishlayapti': return { title: 'Ishlayapti', tone: 'good',
      lines: [...wait, count === 0 ? "Birorta ham strategiya yoqilmagan." : `${count ?? '–'} ta strategiya signal kutyapti.`, ...reasons] };
  }
  return { title: 'Robot ulangan', lines: reasons, tone: 'off' };
}

// --- buyruqlar ---------------------------------------------------------------------------------

const lateNote = () => (silence() > SILENT ? " Robot hozir javob bermayapti: buyruq u 10 daqiqa ichida ulansagina bajariladi. "
  + "Shoshilinch bo'lsa, savdoni MT5 ning o'zida yoping." : '');

function switchRobot(on) {
  const run = () => send('yurish', { on }).then(() => toast(SENT));
  if (on && status().account?.demo === false) {
    const chosen = saved('strategies'), good = passed(), weak = chosen.filter((k) => !good.includes(k)).length;
    ask({ title: 'Robotni ishga tushirish', yes: 'Ishga tushirish', run, danger: true,
      text: `Bu haqiqiy pulli hisob. Robot ${money(status().account.balance)} balansdagi haqiqiy pul bilan savdo qiladi.`
        + (weak ? ` Yoqilgan ${chosen.length} ta strategiyadan ${weak} tasi shu hisobda sinovdan o'tmagan.` : '') });
  } else act(run);
}

function closeAll() {
  ask({ title: 'Hammasini yopish', yes: 'Hammasini yopish', danger: true, run: () => send('hammasini_yop').then(() => toast(SENT)),
    text: `Robot to'xtaydi va uning hamma ochiq savdosi bozor narxida yopiladi. Qo'lda ochgan savdolaringizga tegilmaydi.${lateNote()}` });
}

function closeTrade(t) {
  const order = t.state === 'kutmoqda';
  ask({ title: title(t.sid), danger: true, yes: order ? 'Orderni bekor qilish' : 'Savdoni yopish',
    run: () => send('yop', { savdo: t.id }).then(() => toast(SENT)),
    text: (order ? 'Kutayotgan order bekor qilinadi.' : 'Savdo hozirgi bozor narxida yopiladi.') + lateNote() });
}

const test = (kalitlar) => act(() => send('test', { kalitlar }), SENT);
const testAll = () => h('button', { onclick: () => test([...S.catalog.keys, 'JAMI']) }, 'Hammasini sinash');
const testChosen = (on) => h('button', { onclick: () => test([...on, 'JAMI']) }, 'Yoqilganlarini sinash');

/** Sinovdan o'tganlarini yoqadi, keyin ularni birga sinaydi: robot sozlamani buyruqdan oldin oladi. */
function onlyPassed() {
  const good = passed();
  return h('button', { onclick: () => ask({ title: "Faqat o'tganlarini yoqish", yes: 'Yoqish',
    text: `O'tgan ${good.length} ta strategiya yoqiladi, qolganlari o'chiriladi. Ochiq savdolar kuzatib boriladi. Keyin robot `
      + "o'tganlarini birga sinab ko'radi.",
    run: async () => {
      await send('sozlama', { values: { strategies: good } });
      delete S.draft.strategies;
      await send('test', { kalitlar: ['JAMI'] });
      toast(SENT);
    } }) }, "Faqat o'tganlarini yoqish");
}

/** Test qayergacha borgani. */
function testing() {
  const t = status().test;
  return t && { ...t, busy: ['tarix', 'hisoblanmoqda'].includes(t.state),
    say: { tarix: `MT5 dan tarix olinyapti: ${num(t.bars, 0)} ta sham`, hisoblanmoqda: `Hisoblanyapti: ${t.done} / ${t.total}`,
      tugadi: `Oxirgi test: ${t.total} tasi tugadi.`, xato: `Test to'xtadi: ${t.text}` }[t.state]
      ?? `Test to'xtatildi: ${t.done} / ${t.total} tasi tugagan.` };
}

function save() {
  return act(async () => {
    await send('sozlama', { values: changes().values });
    S.draft = {};
    render();
  }, 'Saqlandi');
}

// --- yuqori qism ---------------------------------------------------------------------------------

function band(tab) {
  const c = condition(), s = status(), d = S.data;
  return h('header', { class: 'band' }, h('div', { class: 'wide' },
    h('div', { class: 'top' },
      h('strong', { class: 'brand' }, 'Oltin robot'),
      h('nav', { 'aria-label': "Bo'limlar" }, TABS.map(([id, name]) =>
        h('a', { href: `#${id}`, 'aria-current': id === tab ? 'page' : null }, name)))),
    h('div', { class: 'state' },
      h('div', { class: 'say' }, h('h1', { class: c.tone }, c.title), c.lines.map((x) => h('p', {}, x)),
        s.account?.demo === false && h('p', { class: 'real' }, 'Haqiqiy pulli hisob')),
      s.price && h('p', { class: 'price' }, h('b', {}, num(s.price.bid)), h('span', {}, `${s.price.symbol}, spred ${num(s.price.spread)}`)),
      !!d.seen && h('div', { class: 'row' },
        h('button', { class: d.settings.running ? '' : 'gold', onclick: () => switchRobot(!d.settings.running) },
          d.settings.running ? "To'xtatish" : 'Ishga tushirish'),
        h('button', { onclick: closeAll }, 'Hammasini yopish'))),
    tab === 'holat' && s.day && dayLine(s)));
}

/** Savdo kuni: sessiyalar, yangiliklar, savdolar va robot yangi savdo ochmaydigan oraliqlar. */
function dayLine(s) {
  const { from, to } = s.day, at = robotNow();
  const filter = value('news_filter'), before = parse(String(value('news_before'))) * 60, after = parse(String(value('news_after'))) * 60;
  const events = s.news?.events ?? [];
  const news = events.filter((e) => e.ts >= from && e.ts < to);
  const quiet = [...s.day.quiet, ...(filter ? news.map((e) => ({ from: e.ts - before, to: e.ts + after, why: e.title })) : [])];
  const trades = [...S.trades.values()].filter((t) => t.opened && t.state !== 'bekor' && t.opened < to && (t.closed ?? at) > from)
    .map((t) => ({ sid: t.sid, side: t.side, from: t.opened, to: t.closed, usd: t.closed ? t.result_usd : null }));
  const next = events.find((e) => e.ts > at);
  const text = at < from ? `Bozor yopiq, ${when(from)} da ochiladi.`
    : next && s.news.ready ? `Keyingi muhim yangilik ${when(next.ts)}: ${next.title}.`
      : next ? "Yangiliklar taqvimi olinmadi, chizilgani odatiy vaqtlar."
        : "Bu haftada boshqa muhim yangilik yo'q.";
  return h('section', { id: 'kun', 'aria-label': 'Savdo kuni' },
    memo('kun', [s.day, quiet, trades, Math.floor(at / 60)], () => drawDay({ from, to, at, sessions: s.day.sessions, quiet, news, trades })),
    h('p', { class: 'note' }, text, ' ', "Xira joylarda yangi savdo ochilmaydi."));
}

function drawDay({ from, to, at, sessions, quiet, news, trades }) {
  const X = (ts) => Math.min(1, Math.max(0, (ts - from) / (to - from)));
  const place = (x) => ({ left: percent(X(x.from)), width: percent(X(x.to ?? at) - X(x.from)) });
  const inside = (x, ts) => x.from <= ts && ts < (x.to ?? at);
  const hours = [];
  for (let ts = Math.ceil(from / 3600) * 3600; ts <= to; ts += 3600) if (new Date(ts * 1000).getHours() % 4 === 0) hours.push(ts);
  const mark = (t) => (t.usd === null ? 'trade' : `trade ${t.usd < 0 ? 'bad' : 'good'}`);
  const edge = (x) => (x < 0.04 ? 'first' : x > 0.96 ? 'last' : null);
  const plot = h('div', { class: 'plot', role: 'img', 'aria-label': `Savdo kuni ${when(from)} dan ${when(to)} gacha` },
    hours.map((ts) => h('i', { class: 'hour', style: { left: percent(X(ts)) } })),
    sessions.map((x) => h('div', { class: 'lane' }, h('div', { class: inside(x, at) ? 'session on' : 'session', style: place(x) }, h('span', {}, x.name)))),
    h('div', { class: 'lane thin' }, trades.map((t) => h('i', { class: mark(t), style: place(t) }))),
    quiet.map((x) => h('i', { class: 'quiet', style: place(x) })),
    news.map((x) => h('i', { class: 'news', style: { left: percent(X(x.ts)) } })),
    at >= from && at <= to && h('i', { class: 'now', style: { left: percent(X(at)) } }));
  scrub(plot, (part) => {
    const ts = from + part * (to - from);
    return { x: part, rows: [clock(ts), sessions.filter((x) => inside(x, ts)).map((x) => x.name).join(', '),
      ...quiet.filter((x) => inside(x, ts)).map((x) => `Savdo ochilmaydi: ${x.why}`),
      ...trades.filter((x) => inside(x, ts)).map((t) => `${title(t.sid)}, ${t.side > 0 ? 'BUY' : 'SELL'}`
        + (t.usd === null ? '' : ` ${money(t.usd, true)}`))].filter(Boolean) };
  }, (part, side) => part + side * 900 / (to - from));
  return h('div', { class: 'day' }, h('div', { class: 'hours', 'aria-hidden': true },
    hours.map((ts) => h('span', { class: edge(X(ts)), style: { left: percent(X(ts)) } }, clock(ts)))), plot);
}

// --- Holat ------------------------------------------------------------------------------------------

function overview() {
  if (!S.data.seen) return guide();
  return [renew(), figures(), h('div', { class: 'cols' }, h('div', {}, openTrades(), goLive(), latest()), h('div', {}, limits(), newsList()))];
}

/** Panel yangilangan, kompyuterdagi robot esa eski qolgan bo'lsa. */
function renew() {
  const have = status().version, latest = document.body.dataset.version;
  if (!have || have.localeCompare(latest, undefined, { numeric: true }) >= 0) return null;
  return h('section', { id: 'yangilash', class: 'alert' }, h('b', {}, 'Robotni yangilang'),
    h('p', {}, `Kompyuterda ${have} versiya turibdi, yangisi ${latest}. `, robotLink(document.body.dataset.robot) || 'Yangi robot dasturini oling',
      ", robot oynasini yoping va ZIP ni eski robot papkasining ustiga oching (fayllar almashtirilsin). Keyin ",
      file('3-ishga-tushirish.bat'), " ni oching. Kalit, sozlama va savdolar tarixi o'z joyida qoladi."));
}

/** Demo hisobdan haqiqiy hisobgacha bo'lgan yo'l, qo'llanmaning 16-bo'limi bo'yicha. */
function goLive() {
  if (status().account?.demo !== true || !S.catalog) return null;
  const tested = testedStep(), watched = watchedStep();
  const need = tested.done && num(Math.max(...saved('strategies').map((k) => needs(proof(k)))), 0);
  const steps = [['Haqiqiy narxda sinash', tested], ['Demo hisobda kuzatish', { ...watched, done: tested.done && watched.done }],
    ['Haqiqiy hisobni ulash', { text: "MT5 da haqiqiy hisobga kiring (hedging turi). Robot papkasidagi sozlama.ini da "
      + "haqiqiy_hisob = ha deb yozing va robotni qayta oching. Siz «Ishga tushirish» ni bosmaguningizcha savdo boshlanmaydi. "
      + "Yo'qotsangiz ham hayotingizga ta'sir qilmaydigan puldan boshlang."
      + (need ? ` Yoqilganlariga kamida ${need}\u00a0${unit()} balans kerak, kamroq bo'lsa signallarning bir qismi o'tkazib yuboriladi.`
        : '') }]];
  const at = steps.findIndex(([, x]) => !x.done);
  return h('section', { id: 'otish' }, h('h2', {}, "Haqiqiy hisobga o'tish"), h('ol', { class: 'path' }, steps.map(([name, x], i) =>
    h('li', { class: x.done ? 'done' : null, 'aria-current': i === at ? 'step' : null },
      h('span', { class: 'mark', 'aria-label': x.done ? 'Bajarildi' : null }, x.done ? '✓' : i + 1),
      h('div', { class: 'what' }, h('b', {}, name), h('span', {}, x.text)), x.button))));
}

function testedStep() {
  const on = saved('strategies'), good = passed(), all = proof('JAMI'), t = testing();
  const left = S.catalog.keys.filter((k) => !proof(k)).length, weak = on.filter((k) => !good.includes(k)).length;
  if (t?.busy) return { text: t.say };
  if (left === S.catalog.keys.length) return { button: testAll(), text: "Robot hamma strategiyani MT5 dagi oltin tarixida, spred va "
    + "komissiya bilan sinaydi." };
  if (!good.length) return left ? { button: testAll(), text: "Sinalganlaridan o'tgani yo'q. Qolganlarini ham sinab ko'ring." }
    : { text: "Birorta strategiya ham o'tmadi. Haqiqiy pulga o'tishga hozircha asos yo'q." };
  if (weak || !on.length) return { button: onlyPassed(), text: `Yoqilgan ${on.length} tadan ${weak} tasi sinovdan o'tmagan, hammasi bo'lib `
    + `${good.length} tasi o'tgan.` };
  if (!all || outdated(all)) return { button: testChosen(on), text: "Yoqilganlari alohida o'tgan. Endi ularni birga sinang." };
  if (all.verdict !== 'otdi') return { text: `Yoqilganlari alohida o'tgan, birga esa yo'q: ${all.why}.` };
  return { done: true, text: `Yoqilgan ${on.length} tasi alohida ham, birga ham o'tgan.${lucky()}` };
}

function watchedStep() {
  const on = saved('strategies'), live = (S.results?.strategies ?? []).filter((x) => on.includes(x.key));
  const count = live.reduce((n, x) => n + x.trades, 0), average = live.reduce((n, x) => n + x.r, 0) / count;
  const need = `Kamida ${DEMO_DAYS} kun va ${DEMO_TRADES} ta savdo yig'ilsin.`;
  if (!count) return { text: `Narxlar haqiqiy bozorniki, faqat pul haqiqiy emas. ${need}` };
  const days = Math.floor((now() - Math.min(...live.map((x) => x.first))) / 86400), tested = proof('JAMI')?.all?.avg_r;
  const enough = days >= DEMO_DAYS && count >= DEMO_TRADES, close = average >= (tested ?? 0) / 2;
  return { done: enough && close, text: `${days} kunda ${count} ta savdo, o'rtacha ${num(average, 2, true)}R`
    + (tested == null ? '.' : ` (sinovda ${num(tested, 2, true)}R edi).`)
    + (!enough ? ` ${need}` : average <= 0 ? " Natija zararda, haqiqiy pulga o'tmang."
      : close ? '' : ' Sinovdagidan ancha past, hozircha demoda qoling.') };
}

const file = (name) => h('b', { class: 'file' }, name);

function guide() {
  const secret = " Ichida maxfiy kalit bor, uni hech kimga bermang.";
  return h('section', { class: 'guide' }, h('h2', {}, 'Robotni ulash'),
    h('ol', {},
      h('li', {}, "Doim yoniq turadigan Windows kompyuter yoki VPS'da MT5 ni oching, demo hisobga kiring va Algo Trading tugmasini yoqing."),
      robotLink() ? h('li', {}, "O'sha kompyuterda shu panelni oching. ", robotLink(), ' va papkaga oching (Extract All).', secret)
        : h('li', {}, 'Panel bilan birga yuklab olgan ', file('robot'), " papkasini o'sha kompyuterga ko'chiring. ", iniLink(),
          " va uni shu papkaga qo'ying.", secret),
      h('li', {}, 'Papkadagi ', file('1-ornatish.bat'), " ni ishga tushiring. Qolganini o'zi qiladi: kerakli dasturlarni o'rnatadi, "
        + 'MT5 ga ulanishni tekshiradi va robotni ochadi. Robot oynasini yopmang. Windows «Windows protected your PC» desa, '
        + 'More info > Run anyway ni bosing.')),
    h('p', { class: 'dim' }, "Robot ulansa, bu sahifa o'zi yangilanadi. Ulanmasa, ", file('2-tekshirish.bat'), ' sababini aytadi.'));
}

/** Kaliti ichida turgan robot dasturi. Yangilash uchun kalitsizi beriladi: kompyuterdagi sozlama.ini almashib ketmasin. */
const robotLink = (href = 'api.php?q=robot') => document.body.dataset.robot // panel ZIP siz qo'yilgan bo'lsa, robot dasturi yo'q
  && h('a', { href, download: 'oltin-robot.zip' }, 'Robot dasturini yuklab oling');

const iniLink = () => h('a', { href: 'api.php?q=sozlama_ini', download: 'sozlama.ini' }, 'sozlama.ini faylini yuklab oling');

function figures() {
  const s = status(), a = s.account;
  const floating = (s.open ?? []).reduce((sum, x) => sum + x.profit, 0);
  return h('dl', { class: 'figures' }, [
    [a?.demo === false ? 'Balans' : 'Balans, demo hisob', a ? money(a.balance) : '–'],
    ['Ochiq savdolar', signed(floating)],
    ['Bugun', signed(s.risk?.day?.result ?? NaN)],
    ['Shu oy', signed(s.risk?.month?.result ?? NaN)],
  ].map(([name, x]) => h('div', {}, h('dt', {}, name), h('dd', {}, x))));
}

const side = (t) => h('span', { class: t.side > 0 ? 'side buy' : 'side sell' }, t.side > 0 ? 'BUY' : 'SELL');

function terms(t) {
  return [t.tf, `${t.lots} lot`, `kirish ${num(t.entry)}`, `SL ${num(t.sl)}${t.breakeven ? ' (zararsiz)' : ''}`,
    t.tp == null ? "TP yo'q" : `TP ${num(t.tp)}`].join(', ');
}

function openTrades() {
  const profit = new Map((status().open ?? []).map((x) => [x.id, x.profit]));
  const waiting = S.data.commands.filter(pending);
  const list = [...S.trades.values()].filter(isOpen).sort(newest('id'));
  return h('section', { id: 'ochiq' }, h('h2', {}, 'Ochiq savdolar'),
    !list.length && h('p', { class: 'dim' }, "Ochiq savdo yo'q. Robot savdo ochsa, shu yerda ko'rinadi."),
    h('ul', { class: 'trades' }, list.map((t) => {
      const gain = profit.get(t.id), order = t.state === 'kutmoqda';
      const closing = t.closing || waiting.some((c) => c.name === 'hammasini_yop' || (c.name === 'yop' && c.args?.savdo === t.id));
      return h('li', { 'data-key': `t${t.id}` }, side(t),
        h('div', { class: 'what' }, h('b', {}, title(t.sid)), h('span', {}, terms(t)),
          order && h('span', {}, `Order kutyapti: narx ${num(t.entry)} ga yetsa ochiladi`), t.note && h('span', {}, t.note)),
        h('div', { class: 'gain' }, gain == null ? null : [h('b', {}, signed(gain)), h('span', {}, inR(gain / t.risk_usd))]),
        closing ? h('span', { class: 'dim' }, 'Yopilyapti') : h('button', { onclick: () => closeTrade(t) }, order ? 'Bekor qilish' : 'Yopish'));
    })));
}

function limits() {
  const r = status().risk;
  if (!r?.day) return null;
  const rows = [['Bugun', r.day], ['Shu hafta', r.week], ['Shu oy', r.month]];
  const full = status().settings?.values?.risk_pct;
  return h('section', { id: 'limitlar' }, h('h2', {}, 'Zarar limitlari'),
    h('ul', { class: 'meters' }, rows.map(([name, x]) => {
      const part = Math.min(1, x.loss_pct / x.limit_pct);
      return h('li', {}, h('span', {}, name), h('span', {}, `${num(x.loss_pct, 1)}% / ${x.limit_pct}%`),
        h('div', { class: `meter ${part >= 1 ? 'bad' : part >= 0.6 ? 'warn' : ''}`, role: 'meter', 'aria-label': `${name} zarar`,
          'aria-valuemin': 0, 'aria-valuemax': x.limit_pct, 'aria-valuenow': x.loss_pct }, h('i', { style: { width: percent(part) } })));
    })),
    h('p', { class: 'dim' }, `Ketma-ket zarar: ${r.streak} / ${r.streak_limit}. Hozir savdoga risk ${num(r.risk_pct, 2)}%`
      + (r.risk_pct < full ? ` (${r.drawdown_pct >= 10 ? 'balans 10% dan ko\'p pasaygani' : 'bayram kunlari'} uchun kamaytirilgan).` : '.')));
}

function newsList() {
  const at = robotNow(), n = status().news;
  const list = (n?.ready ? n.events : []).filter((e) => e.ts > at).slice(0, 5);
  return list.length > 0 && h('section', {}, h('h2', {}, 'Muhim yangiliklar'),
    h('ul', { class: 'log' }, list.map((e) => h('li', {}, h('time', {}, when(e.ts)), h('span', {}, e.title)))));
}

const logRow = (e) => h('li', { 'data-key': `e${e.id}`, class: e.level }, h('time', {}, when(e.ts)),
  h('span', {}, { xato: h('b', {}, 'Xato. '), ogoh: h('b', {}, 'Diqqat. ') }[e.level], capital(e.text)));

function latest() {
  return h('section', {}, h('h2', {}, "So'nggi xabarlar"),
    h('ul', { class: 'log' }, S.events.slice(-6).reverse().map(logRow)),
    S.events.length > 6 && h('p', {}, h('a', { href: '#xabarlar' }, 'Hamma xabarlar')));
}

// --- Savdolar ----------------------------------------------------------------------------------------

function journal() {
  const list = [...S.trades.values()].filter((t) => t.state === 'yopildi').sort(newest('closed'));
  const all = S.results?.strategies ?? [], sum = (name) => all.reduce((x, k) => x + k[name], 0);
  const count = sum('trades'), curve = S.results?.curve ?? [];
  if (!count) return h('section', {}, h('h2', {}, 'Natija'), h('p', { class: 'dim' }, "Hali yopilgan savdo yo'q."));
  return [
    h('section', {}, h('h2', {}, 'Natija'),
      h('dl', { class: 'figures' }, [['Jami', signed(sum('usd'))], ['Yopilgan savdolar', count],
        ['Yutuq', `${num(sum('wins') / count * 100, 0)}%`], ["O'rtacha", `${num(sum('r') / count, 2, true)}R`],
      ].map(([name, x]) => h('div', {}, h('dt', {}, name), h('dd', {}, x)))),
      curve.length > 1 && memo('natija', curve, () => lineChart({ points: curve, label: "Yig'ilgan natija", show: (v, step) =>
        (step ? num(v, step < 1 ? 1 : 0) : money(v, true)) }))),
    h('section', { id: 'yopilgan' }, h('h2', {}, 'Yopilgan savdolar'),
      h('p', {}, h('a', { href: `api.php?q=csv&tz=${-new Date().getTimezoneOffset()}`, download: 'oltin-savdolar.csv' }, "Excel uchun yuklab olish (CSV)")),
      h('table', {}, h('thead', {}, h('tr', {}, ['Yopildi', 'Savdo', 'Sabab', 'Natija'].map((x) => h('th', { scope: 'col' }, x)))),
        h('tbody', {}, list.slice(0, S.rows).map((t) => h('tr', { 'data-key': `y${t.id}` },
          h('td', {}, when(t.closed)),
          h('td', { class: 'what' }, h('b', {}, title(t.sid)), h('span', {}, side(t), ' ', terms(t))),
          h('td', {}, t.reason),
          h('td', { class: 'gain' }, h('b', {}, signed(t.result_usd)), h('span', {}, inR(t.result_r))))))),
      list.length > S.rows && h('button', { onclick: () => { S.rows += PAGE; render(); } }, "Yana ko'rsatish")),
  ];
}

// --- Strategiyalar ------------------------------------------------------------------------------------

function tabs(name, options) {
  return h('div', { class: 'tabs', role: 'radiogroup' }, options.map(([id, text]) => h('label', {},
    h('input', { type: 'radio', name, checked: S[name] === id, onchange: () => { S[name] = id; render(); } }), h('span', {}, text))));
}

const empty = (text) => h('section', {}, h('p', { class: 'dim' }, text));

function strategies() {
  const c = S.catalog;
  if (!c) return empty("Strategiyalar ro'yxatini robot yuboradi. Avval uni ulang.");
  const on = new Set(value('strategies')), q = S.search.trim().toLowerCase();
  const either = new Set([...on, ...saved('strategies')]); // hozirgina o'chirilgani saqlanguncha ro'yxatda turadi
  const fits = (x) => (/^\d+$/.test(q) ? String(x.sid).startsWith(q) : `${x.name} ${x.rule} ${c.groups[x.group]}`.toLowerCase().includes(q));
  const keys = (x) => x.tfs.map((tf) => `${x.sid}:${tf}`);
  const chosen = { hammasi: () => true, yoqilgan: (x) => keys(x).some((k) => either.has(k)),
    otgan: (x) => keys(x).some((k) => S.reports.get(k)?.verdict === 'otdi') }[S.only];
  const list = c.strategies.filter((x) => fits(x) && chosen(x));
  return [tester(on), h('section', { id: 'strategiyalar' }, h('h2', {}, 'Strategiyalar'),
    h('p', { class: 'dim' }, "Raqamlari qo'llanmadagidek. Belgilangan taymfreymlarda robot savdo qiladi."),
    S.reports.size > 0 && h('p', { class: 'dim' }, 'Tarixdagi sinov: ', Object.values(VERDICT).map(([text, mark, color], i) =>
      [i ? ', ' : '', h('span', { class: color }, mark), ' ', text.toLowerCase()]), '.'),
    h('div', { class: 'row filters' }, tabs('only', [['hammasi', 'Hammasi'], ['yoqilgan', 'Yoqilgan'], ['otgan', "Sinovdan o'tgan"]]),
      h('input', { type: 'search', placeholder: 'Nomi yoki raqami', 'aria-label': 'Strategiyani qidirish', value: S.search,
        oninput: (e) => { S.search = e.target.value; render(); } })),
    !list.length && h('p', { class: 'dim' }, "Mos strategiya topilmadi."),
    Object.entries(c.groups).map(([g, name]) => [g, name, list.filter((x) => x.group === g)]).filter((x) => x[2].length).map(([g, name, rows]) =>
      h('div', { 'data-key': `g${g}`, class: 'group' }, h('h3', {}, name), h('ul', {}, rows.map((x) => strategyRow(x, on))))))];
}

function strategyRow(x, on) {
  const open = S.opened.has(x.sid);
  const live = (S.results?.strategies ?? []).filter((r) => r.key.split(':')[0] === String(x.sid));
  const count = live.reduce((n, r) => n + r.trades, 0), r = live.reduce((n, k) => n + k.r, 0);
  return h('li', { id: `s${x.sid}`, 'data-key': `s${x.sid}` },
    h('button', { class: 'name', 'aria-expanded': String(open), onclick: () => {
      S.opened[open ? 'delete' : 'add'](x.sid);
      render();
    } }, h('span', { class: 'n' }, x.sid), x.name),
    h('span', { class: 'live' }, count ? `${count} ta savdo, ${num(r, 1, true)}R` : ''),
    h('span', { class: 'tfs' }, x.tfs.map((tf) => {
      const key = `${x.sid}:${tf}`, v = VERDICT[S.reports.get(key)?.verdict];
      return h('label', { title: v?.[0] }, h('input', { type: 'checkbox', checked: on.has(key), onchange: (e) => {
        const keys = new Set(value('strategies'));
        keys[e.target.checked ? 'add' : 'delete'](key);
        change('strategies', S.catalog.keys.filter((k) => keys.has(k)));
      } }), tf, v && h('span', { class: v[2], 'aria-label': v[0] }, v[1]));
    })),
    open && h('div', { class: 'more' }, h('p', {}, x.rule), h('p', {}, x.plan, '.'),
      h('p', { class: 'dim' }, [x.sides?.length === 1 ? 'Faqat BUY.' : "SELL uchun shartlar aynan teskarisi.",
        { trend: ' Bozor holati filtri yoqilgan bo\'lsa, faqat trendda ishlaydi.', yon: ' Bozor holati filtri yoqilgan bo\'lsa, faqat yon bozorda ishlaydi.' }[x.regime]]),
      x.tfs.map((tf) => report(tf, S.reports.get(`${x.sid}:${tf}`))),
      h('button', { onclick: () => test(x.tfs.map((tf) => `${x.sid}:${tf}`)) }, 'Tarixda sinash')));
}

const MEASURES = [['Savdolar', (x) => x.trades], ['Yutuq', (x) => `${num(x.winrate, 0)}%`], ["O'rtacha natija", (x) => `${num(x.avg_r, 2, true)}R`],
  ['Foyda / zarar', (x) => num(x.profit_factor)], ['Eng katta pasayish', (x) => `${num(x.drawdown_pct, 0)}%`]];

function report(name, r) {
  if (!r) return h('p', {}, h('b', {}, name), ' Hali sinalmagan.');
  const [text, , color] = VERDICT[r.verdict] ?? ['Natija', '', ''];
  const balance = status().account?.balance;
  return h('div', { class: 'report' },
    h('p', {}, h('b', {}, name, ' '), h('b', { class: color }, text), r.why ? `: ${r.why}` : '.'),
    r.first && h('div', { class: 'proof' },
      h('table', {}, h('thead', {}, h('tr', {}, ['', 'Asosiy davr, 70%', 'Tekshiruv, 30%'].map((x) => h('th', { scope: 'col' }, x)))),
        h('tbody', {}, MEASURES.map(([label, show]) => h('tr', {}, h('th', { scope: 'row' }, label), h('td', {}, show(r.first)), h('td', {}, show(r.last)))))),
      r.curve?.length > 1 && memo(`c${r.key}`, r.curve, () => lineChart({ points: r.curve, label: `${name}: yig'ilgan natija`,
        show: (v, step) => `${num(v, step && step >= 1 ? 0 : 1, !step)}R`, split: { ts: r.split, text: 'Tekshiruv' } }))),
    r.from && h('p', { class: 'dim' }, `Tarix ${date(r.from)} dan ${date(r.to)} gacha, ${when(r.at)} da sinalgan.`,
      needs(r) > balance ? ` Kamida ${num(needs(r), 0)}\u00a0${unit()} balans kerak: hozirgisi bilan signallarining bir qismi `
        + "o'tkazib yuboriladi." : ''));
}

/** Sinov xulosasi: nechtasi o'tdi va endi nima qilish mumkin. */
function outcome() {
  const known = S.catalog.keys.filter((k) => S.reports.has(k)), here = known.filter(proof), good = passed();
  if (!known.length) return null;
  if (!here.length) return h('p', { class: 'warn' }, "Natijalar boshqa hisobda olingan. Spred va komissiya har xil bo'lishi mumkin, "
    + 'shu hisobda qaytadan sinang.');
  const count = (verdict) => here.filter((k) => proof(k).verdict === verdict).length;
  const parts = [[good.length, "tasi o'tdi"], [count('otmadi'), "tasi o'tmadi"], [count('kam'), 'tasida savdo kam']]
    .filter(([n]) => n).map(([n, text]) => `${n} ${text}`).join(', ');
  return h('div', { class: 'outcome' },
    h('p', {}, `Sinalgan ${here.length} tadan ${good.length ? '' : "o'tgani yo'q: "}${parts}.`,
      good.length > 0 && (lucky() || (wide() && " Bir qismi tasodifan o'tgan bo'lishi mumkin, avval demoda kuzating."))),
    good.length > 0 && !same(good, saved('strategies')) && onlyPassed());
}

function tester(on) {
  const t = testing(), all = S.reports.get('JAMI');
  return h('section', { id: 'test' }, h('h2', {}, 'Tarixda sinash'),
    h('p', { class: 'dim' }, "Robot MT5 dagi oltin tarixini olib, strategiyalarni shunda sinaydi. Jonli savdo bunga to'xtamaydi. "
      + "O'tgan natija kelajakdagi foydani kafolatlamaydi."),
    t && h('p', { class: t.state === 'xato' ? 'bad' : '' }, t.say),
    t?.busy && h('div', { class: 'meter', role: 'meter', 'aria-label': 'Test', 'aria-valuemin': 0, 'aria-valuemax': t.total, 'aria-valuenow': t.done },
      h('i', { style: { width: percent(t.total ? t.done / t.total : 0) } })),
    h('div', { class: 'row' }, t?.busy ? h('button', { onclick: () => act(() => send('test_toxtat'), SENT) }, "Testni to'xtatish")
      : [testChosen(on), testAll()]),
    !t?.busy && outcome(),
    all && [outdated(all) && h('p', { class: 'warn' }, "Bu natija eskirgan: yoqilgan strategiyalar yoki risk sozlamalari o'zgargan. "
      + 'Qaytadan sinang.'),
      report('Yoqilganlari birga:', all)]);
}

// --- Xabarlar --------------------------------------------------------------------------------------------

function messages() {
  const levels = { hammasi: null, savdolar: ['savdo', 'signal'], muammolar: ['xato', 'ogoh'] }[S.level];
  const list = S.events.filter((e) => !levels || levels.includes(e.level)).reverse();
  return h('section', { id: 'xabarlar' }, h('h2', {}, 'Xabarlar'),
    tabs('level', [['hammasi', 'Hammasi'], ['savdolar', 'Savdolar'], ['muammolar', 'Muammolar']]),
    list.length ? h('ul', { class: 'log' }, list.map(logRow))
      : h('p', { class: 'dim' }, S.level === 'muammolar' ? "Muammo bo'lmagan." : "Hali xabar yo'q."));
}

// --- Sozlama -----------------------------------------------------------------------------------------------

function settings() {
  const c = S.catalog, notes = status().settings?.notes ?? [];
  const groups = [...new Set((c?.fields ?? []).map((f) => f.group))];
  return [
    !c && empty("Risk va limitlar ro'yxatini robot yuboradi. Avval uni ulang."),
    notes.length > 0 && h('section', { class: 'alert' }, h('b', {}, 'Robot sozlamani tuzatdi'), notes.map((x) => h('p', {}, x))),
    groups.map((g) => h('section', { 'data-key': `f${g}` }, h('h2', {}, g), h('div', { class: 'fields' }, c.fields.filter((f) => f.group === g).map(setting)))),
    h('section', {}, h('h2', {}, 'Robotni ulash'),
      h('p', {}, S.data.seen ? `Robot oxirgi marta ${span(silence())} oldin ulangan${status().version ? `, versiyasi ${status().version}` : ''}.`
        : 'Robot hali ulanmagan.'),
      robotLink() && h('p', {}, robotLink(), ". Boshqa kompyuterga o'rnatganda kerak bo'ladi, kaliti ichida."),
      h('p', {}, iniLink(), ". Kalit yangilansa, robot papkasidagi eskisini shunga almashtiring. Uni hech kimga bermang."),
      h('button', { onclick: () => ask({ title: 'Yangi kalit yaratish', yes: 'Yangi kalit yaratish', danger: true, password: 'Panel paroli',
        text: "Robotdagi eski sozlama.ini ishlamay qoladi. Keyin yangisini yuklab olib, robot papkasiga qo'ying.",
        run: (parol) => send('kalit', { parol }).then(() => toast("Yangi kalit yaratildi. Endi sozlama.ini ni qayta yuklab oling")) }) },
      'Yangi kalit yaratish')),
    h('section', {}, h('h2', {}, 'Panel paroli'), h('form', { class: 'fields', onsubmit: changePassword },
      [['eski', 'Hozirgi parol', 'current-password'], ['yangi', 'Yangi parol', 'new-password']].map(([name, text, auto]) =>
        h('label', { class: 'field' }, text, h('input', { type: 'password', name, required: true, autocomplete: auto, 'data-own': true }))),
      h('div', { class: 'row' }, h('button', {}, 'Parolni almashtirish'),
        h('button', { type: 'button', onclick: () => act(() => call('', { amal: 'chiqish' }).then(() => location.reload())) }, 'Paneldan chiqish')))),
  ];
}

function changePassword(e) {
  e.preventDefault();
  const form = e.target;
  return act(async () => {
    await send('parol', { eski: form.eski.value, yangi: form.yangi.value });
    form.reset();
  }, 'Parol almashtirildi');
}

function setting(f) {
  const x = value(f.key), id = `izoh-${f.key}`;
  if (f.kind === 'belgi') {
    return h('div', { class: 'field check' }, h('label', {},
      h('input', { type: 'checkbox', id: f.key, checked: !!x, 'aria-describedby': id, onchange: (e) => change(f.key, e.target.checked) }), f.label),
    h('p', { id, class: 'dim' }, f.hint));
  }
  const wrong = typeof x === 'string' ? mistake(f, x) : null;
  return h('div', { class: 'field' }, h('label', { for: f.key }, f.label),
    h('div', { class: 'with-unit' }, h('input', { id: f.key, inputmode: 'decimal', autocomplete: 'off', value: String(x ?? ''),
      'aria-describedby': id, 'aria-invalid': wrong ? 'true' : null, oninput: (e) => change(f.key, e.target.value) }), h('span', {}, f.unit)),
    h('p', { id, class: wrong ? 'error' : 'dim' }, wrong ?? f.hint));
}

function saveBar() {
  const { count, wrong } = changes();
  return count > 0 && h('div', { class: 'save', 'data-key': 'save' }, h('span', { class: wrong && 'error' }, wrong ?? `${count} ta o'zgarish saqlanmagan`),
    h('button', { onclick: () => { S.draft = {}; render(); } }, 'Bekor qilish'),
    h('button', { class: 'main', disabled: !!wrong, onclick: save }, 'Saqlash'));
}

// --- sahifa -----------------------------------------------------------------------------------------------------

const VIEWS = { holat: overview, savdolar: journal, strategiyalar: strategies, xabarlar: messages, sozlama: settings };

function render() {
  const id = location.hash.slice(1), tab = VIEWS[id] ? id : 'holat';
  const lost = S.lost && h('p', { class: 'lost', role: 'alert' }, S.lost);
  if (!S.data) {
    patch(root, h('div', { id: 'app' }, lost));
    return;
  }
  patch(root, h('div', { id: 'app' }, band(tab), lost, h('main', { class: 'wide', 'data-key': tab }, VIEWS[tab]()), saveBar()));
  document.title = `${condition().title} – Oltin robot`;
}

const root = document.getElementById('app');
if (root) {
  window.addEventListener('hashchange', () => { render(); scrollTo(0, 0); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  refresh();
}
