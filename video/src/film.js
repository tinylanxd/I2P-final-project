const LANG = new URLSearchParams(location.search).get('lang') || 'en', EN = LANG === 'en';
const T = EN ? {
  chat: ['What should we eat today?', 'Anything.', 'Up to you.', 'You pick.'],
  slogan: ['Can’t decide?', '*Let it pick.'],
  s3: ['Choose', 'how far.', '*Then draw.'], s4: ['OK.', 'Ramen', 'it is.'],
  s5l: ['Swipe left', 'to skip'], s5r: ['Swipe right', 'to save'],
  s6: ['Find places', '*nearby.'], s7: ['Good food?', '*Save it.'], s8: ['Pick one', 'with', 'friends.'],
  brand: 'Food Map', cta: '*Scan to find out.', sub: 'Open it on your phone and sign up.',
  pros: ['No app store. Just open it.', 'English & 中文'],
  note: 'Store info © OpenStreetMap contributors.<br>Not affiliated with the stores shown.'
} : {
  chat: ['今天吃什麼？', '都可以', '隨便', '你決定'],
  slogan: ['不知道吃什麼，', '*就抽一間。'],
  s3: ['選好距離，', '*開始抽。'], s4: ['好，', '就吃拉麵。'],
  s5l: ['左滑', '略過'], s5r: ['右滑', '收下'],
  s6: ['附近的店，', '*一鍵搜尋。'], s7: ['吃過的好店，', '*隨手記下來。'], s8: ['揪朋友，', '一起抽。'],
  brand: '美食地圖', cta: '*掃一下，抽一間。', sub: '手機打開，註冊就能用。',
  pros: ['不用下載，打開就能用', '中文、英文都可以'],
  note: '店家資料 © OpenStreetMap 貢獻者<br>與畫面中的店家無合作關係'
};
document.documentElement.lang = EN ? 'en' : 'zh-Hant';
if (EN) document.documentElement.style.fontFeatureSettings = '"palt"';
const DURATION = 45, K = 732 / 390;
const clamp = x => Math.min(1, Math.max(0, x));
const out = x => 1 - Math.pow(1 - clamp(x), 4);
const io = x => { x = clamp(x); return x < .5 ? 4 * x ** 3 : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const back = x => { x = clamp(x); return 1 + 2.4 * Math.pow(x - 1, 3) + 1.4 * Math.pow(x - 1, 2); };
const el = (tag, cls, parent, css) => { const e = document.createElement(tag); if (cls) e.className = cls; Object.assign(e.style, css || {}); parent.append(e); return e; };

const scenes = [];
function scene(start, end, yellow, build) {
  const root = el('section', 's' + (yellow ? ' y' : ''), document.body);
  scenes.push({ start, end, root, draw: build(root) });
}
// 標題：每行由下往上滑出；行首 * 代表用強調色。超過 max 寬度會自動縮小。
function headline(root, lines, css, size, max, at) {
  const box = el('div', 'h', root, { fontSize: size + 'px', ...css });
  const spans = lines.map(l => { const s = el('span', l[0] === '*' ? 'a' : '', el('div', '', box)); s.innerHTML = l.replace('*', '').replace('’', '<i style="font-style:normal;margin-right:-.2em">’</i>'); return s; });
  const w = Math.max(...spans.map(s => s.offsetWidth));
  if (w > max) box.style.fontSize = size * max / w + 'px';
  if (css.top === 'mid') box.style.top = 540 - box.offsetHeight / 2 + 'px';
  return t => spans.forEach((s, i) => s.style.transform = `translateY(${(1 - out((t - at - i * .14) / .55)) * 115}%)`);
}
const note = (root, css) => { el('p', 'note', root, css).innerHTML = T.note; };
// 手機：frames=[秒, 圖檔]，scroll=[秒, 捲動 px]（往下一個值平滑移動 .8 秒），taps=[秒, x, y]
function phone(root, css, frames, scroll, taps) {
  const p = el('div', 'phone', root, css), scr = el('div', 'screen', p);
  const files = [...new Set(frames.map(f => f[1]))], imgs = {};
  files.forEach(f => { imgs[f] = el('img', '', scr); imgs[f].src = `shots/${LANG}/${f}.png`; });
  const dots = taps.map(() => el('div', 'tap', scr));
  return { p, draw(t) {
    let cur = frames[0][1]; frames.forEach(f => { if (t >= f[0]) cur = f[1]; });
    let y = scroll[0][1]; scroll.slice(1).forEach(([at, v, d]) => y += (v - y) * io((t - at) / (d || .8)));
    files.forEach(f => { imgs[f].style.visibility = f === cur ? 'inherit' : 'hidden'; imgs[f].style.transform = `translateY(${-y * K}px)`; });
    taps.forEach(([at, x, ty], i) => { const q = (t - at + .3) / .7;
      Object.assign(dots[i].style, { left: x * K + 'px', top: (ty - y) * K + 'px', opacity: q > 0 && q < 1 ? Math.min(1, q * 5, (1 - q) * 3) : 0, transform: `scale(${1.5 - .7 * out(q * 2)})` }); });
  } };
}
const slideIn = (ph, t, at = .1, rot = 0) => ph.p.style.transform = `translateY(${(1 - out((t - at) / .8)) * 1100}px) rotate(${rot}deg)`;
// 海報的大頭針：形狀取自 poster/assets/logo.svg
const shape = '<circle cx="512" cy="430" r="270"/><path d="M296 592H728L512 880Z"/>';
const fork = '<rect x="410" y="260" width="36" height="180" rx="18"/><rect x="494" y="260" width="36" height="180" rx="18"/><rect x="578" y="260" width="36" height="180" rx="18"/><path d="M410 395H614V415a70 70 0 0 1-70 70H480a70 70 0 0 1-70-70Z"/><rect x="488" y="450" width="48" height="190" rx="24"/>';
function pin(root, h, css, thick) {
  const s = el('div', 'pin', root, { height: h + 'px', width: h * .75 + 'px', transformOrigin: '50% 100%', ...css });
  let side = ''; if (thick) for (let i = 26; i > 0; i--) side += `<g fill="#ffc53d" transform="translate(${-i * 1.1} ${-i * .5})">${shape}</g>`;
  s.innerHTML = `<svg viewBox="242 160 540 720" width="100%" height="100%" style="overflow:visible">${side}${thick ? `<g fill="none" stroke="#1f2d5c" stroke-width="10">${shape}</g>` : ''}<g fill="#fff">${shape}</g><g fill="#1f2d5c">${fork}</g></svg>`;
  return s;
}

function build() {
  const M = window.META;
  scene(0, 5, false, r => {
    const at = [.25, 1.5, 2.3, 2.95], bs = T.chat.map((c, i) => { const b = el('div', 'bub' + (i ? '' : ' me'), r, i ? { left: '120px', top: 100 + i * 220 + 'px', transformOrigin: '0 100%' } : { right: '120px', top: '90px', transformOrigin: '100% 100%' }); b.textContent = c; return b; });
    return t => bs.forEach((b, i) => { const q = (t - at[i]) / .4; b.style.transform = `scale(${q <= 0 ? 0 : back(q)})`; });
  });
  scene(5, 9, false, r => {
    const sh = el('div', '', r, { position: 'absolute', left: '1645px', top: '968px', width: '150px', height: '36px', borderRadius: '50%', background: '#0f1838' });
    const p = pin(r, 620, { left: '1487px', top: '366px' }, true);
    const h = headline(r, T.slogan, { left: '110px', top: '150px' }, 200, 1480, .55);
    return t => { h(t); const q = clamp((t - .1) / .5), hit = t - .6;
      p.style.transform = `translateY(${-(1 - q * q) * 1300}px) rotate(${-28 + (hit > 0 ? Math.sin(hit * 16) * 7 * Math.exp(-hit * 4) : 0)}deg)`;
      sh.style.transform = `scale(${q * q})`; };
  });
  scene(9, 15, false, r => {
    const h = headline(r, T.s3, { left: '110px', top: 'mid' }, 168, 860, .3); note(r);
    const ph = phone(r, { left: '1030px' }, [[0, 'pick0'], [2.1, 'pick1']], [[0, M.distance[1] - 190], [2.7, M.draw[1] - 400]], [[1.9, M.distance[0], M.distance[1]], [4.6, M.draw[0], M.draw[1]]]);
    return t => { h(t); slideIn(ph, t); ph.draw(t); };
  });
  scene(15, 20, true, r => {
    const h = headline(r, T.s4, { left: '970px', top: 'mid' }, 176, 850, .75); note(r, { left: '974px' });
    const ph = phone(r, { left: '110px' }, [[0, 'result']], [[0, 420], [.15, M.resultCard[1] - 265, .9]], []);
    return t => { h(t); ph.draw(t); ph.p.style.transform = `scale(${1 + .03 * io((t - 1) / 3.5)})`; };
  });
  scene(20, 25, false, r => {
    const l = headline(r, T.s5l, { left: '70px', top: 'mid', opacity: .5 }, 150, 430, .3);
    const g = headline(r, T.s5r.map(x => '*' + x), { left: EN ? '1410px' : '1480px', top: 'mid' }, 150, 430, .3); note(r, { left: '74px', fontSize: '20px' });
    const fr = [[0, 'swipe0_00']];
    [[1.4, 0], [3.5, 1]].forEach(([at, k]) => { for (let i = 0; i < 21; i++) fr.push([at + .8 * Math.pow(i / 20, .7), `swipe${k}_${String(i).padStart(2, '0')}`]); fr.push([at + .87, k ? 'swipe_end' : 'swipe1_00']); });
    const ph = phone(r, { left: '570px', top: '40px', transformOrigin: '50% 0' }, fr, [[0, 150]], []);
    const f = el('div', 'tap', ph.p.firstChild);
    return t => { l(t); g(t); slideIn(ph, t); ph.draw(t); let o = 0;
      [1.4, 3.5].forEach(at => { const q = (t - at) / .8; if (q > -.4 && q < 1) { o = Math.min(1, (q + .4) * 4, (1 - q) * 5); f.style.left = (50 + 320 * Math.pow(clamp(q), 1 / .7)) * K + 'px'; f.style.top = 390 * K + 'px'; } }); f.style.opacity = o; };
  });
  scene(25, 30, false, r => {
    const h = headline(r, T.s6, { left: '110px', top: 'mid' }, 168, 860, .2); note(r);
    const ph = phone(r, { left: '1030px' }, [[0, 'near0'], [1.5, 'near1']], [[0, 50], [1.8, M.firstNear[2] - 30, 1], [3, M.firstNear[2] + 620, 1.9]], [[1.3, M.search[0], M.search[1]]]);
    return t => { h(t); slideIn(ph, t); ph.draw(t); };
  });
  scene(30, 35, false, r => {
    const h = headline(r, T.s7, { left: '960px', top: 'mid' }, 168, 870, .2); note(r, { left: '964px' });
    const ph = phone(r, { left: '80px' }, [[0, 'new0'], [.95, 'new1'], [1.05, 'new2'], [1.15, 'new3'], [1.25, 'new4'], [1.6, 'new5'], [2.25, 'new6'], [3.1, 'list']],
      [[0, 50], [1.65, M.address[1] - 260, .45], [2.4, M.submit[1] - 380, .45], [3.1, 60, .001]],
      [[.85, M.name[0], M.name[1]], [1.5, M.category[0], M.category[1]], [2.15, M.address[0], M.address[1]], [2.95, M.submit[0], M.submit[1]]]);
    return t => { h(t); slideIn(ph, t); ph.draw(t); };
  });
  scene(35, 40, true, r => {
    const h = headline(r, T.s8, { left: '970px', top: 'mid' }, 176, 850, .2); note(r, { left: '974px' });
    const ph = phone(r, { left: '110px' }, [[0, 'friends0'], [1.3, 'friends1'], [2.6, 'friends2']], [[0, 60], [1.6, M.drawFriends[1] - 420, .7], [2.6, M.fr0[2] - 40, .7], [3.4, M.fr2[2] - 230, 1.3]], [[1.2, M.friend[0], M.friend[1]], [2.5, M.drawFriends[0], M.drawFriends[1]]]);
    return t => { h(t); slideIn(ph, t); ph.draw(t); };
  });
  scene(40, 45, false, r => {
    const p = pin(r, 210, { left: '116px', top: '110px' }), b = headline(r, [T.brand], { left: '310px', top: '116px' }, 170, 770, .15);
    const c = headline(r, [T.cta], { left: '112px', top: '400px' }, 128, 960, .3), s = headline(r, [T.sub], { left: '1170px', top: '890px', fontWeight: 500 }, 40, 640, .45);
    // 產品優勢：黃色打勾，兩行依序出現
    const pros = T.pros.map((x, i) => { const y = 670 + i * 130;
      const k = el('div', '', r, { position: 'absolute', left: '116px', top: y + 4 + 'px', width: '72px', height: '72px' });
      k.innerHTML = '<svg viewBox="0 0 72 72"><circle cx="36" cy="36" r="36" fill="#ffc53d"/><path d="M20 37l11 11 21-23" fill="none" stroke="#1f2d5c" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/></svg>';
      const at = .8 + i * .5, h = headline(r, [x], { left: '216px', top: y + 'px', fontWeight: 700 }, 66, 860, at);
      return t => { h(t); k.style.transform = `scale(${t < at ? 0 : back((t - at) / .35)})`; }; });
    const q = el('div', '', r, { position: 'absolute', left: '1170px', top: '220px', width: '640px', height: '640px', padding: '20px', background: '#fff', borderRadius: '40px' });
    el('img', '', q, { width: '100%', display: 'block', imageRendering: 'pixelated' }).src = 'qrcode.png';
    return t => { b(t); c(t); s(t); pros.forEach(f => f(t)); p.style.transform = `translateY(${-(1 - out(t / .5)) * 500}px)`; q.style.transform = `scale(${t < .25 ? 0 : back((t - .25) / .45)})`; };
  });
}
// 轉場：下一幕由右側推入，蓋過前一幕
const WIPE = .4;
window.seek = t => scenes.forEach((s, i) => {
  const on = t >= s.start && t < s.end + (i < scenes.length - 1 ? WIPE : 1);
  s.root.style.visibility = on ? 'visible' : 'hidden';
  if (!on) return;
  s.root.style.transform = i ? `translateX(${(1 - out((t - s.start) / WIPE)) * 1920}px)` : '';
  s.draw(t - s.start);
});
window.ready = (async () => {
  await new Promise((ok, no) => { const m = document.createElement('script'); m.src = `shots/${LANG}/meta.js`; m.onload = ok; m.onerror = no; document.head.append(m); });
  await document.fonts.load('900 100px "Noto Sans TC"', '美A'); build();
  await Promise.all([...document.images].map(i => i.decode())); seek(0);
  if (!navigator.webdriver) { const t0 = performance.now(); (function f() { seek((performance.now() - t0) / 1000 % DURATION); requestAnimationFrame(f); })(); }
})();
