/* Freedom's start page */
const $ = s => document.querySelector(s)
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e }
const icon = n => { const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); const u = document.createElementNS('http://www.w3.org/2000/svg', 'use'); u.setAttribute('href', 'icons.svg#' + n); s.append(u); return s }
const FIRST = [
  { t: 'Google', u: 'https://www.google.com/', p: 'google' }, { t: 'YouTube', u: 'https://www.youtube.com/', p: 'youtube' },
  { t: 'Facebook', u: 'https://www.facebook.com/', p: 'facebook' }, { t: 'Gmail', u: 'https://mail.google.com/', p: 'gmail' },
  { t: 'WhatsApp', u: 'https://web.whatsapp.com/', p: 'whatsapp' }, { t: 'Translate', u: 'https://translate.google.com/?sl=auto&tl=bn', p: 'translate' },
  { t: 'Maps', u: 'https://www.google.com/maps', p: 'maps' }, { t: 'Wikipedia', u: 'https://www.wikipedia.org/', p: 'wikipedia' },
  { t: 'Prothom Alo', u: 'https://www.prothomalo.com/', p: 'prothomalo' }
]
const show = { tiles: true, recent: true, cards: true, suggest: true, panel: true }
let tiles = FIRST

const favicon = (u, size) => '/_favicon/?pageUrl=' + encodeURIComponent(u) + '&size=' + size
/* go somewhere in this tab (or a new one): also Chromium's own pages, which a plain link may not open */
function open (url, e) {
  if (e && (e.ctrlKey || e.metaKey || e.button === 1)) chrome.tabs.create({ url, active: e.shiftKey })
  else chrome.tabs.getCurrent(t => chrome.tabs.update(t.id, { url }))
}
function toast (text) { const t = $('#toast'); t.textContent = text; t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true }, 5000) }
function bongo (what) {
  if (what === 'tor') return open(chrome.runtime.getURL('tor.html'))
  chrome.runtime.sendMessage({ do: what }, r => { if (chrome.runtime.lastError || (r && r.error)) toast('Bongo OS did not answer: ' + ((r && r.error) || chrome.runtime.lastError.message)) })
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-open],[data-do]')
  if (b) { if (b.dataset.open) open(b.dataset.open, e); else bongo(b.dataset.do) }
  if (!e.target.closest('#look,#look-box')) { $('#look-box').hidden = true; $('#look').setAttribute('aria-expanded', 'false') }
})
document.addEventListener('auxclick', e => { const b = e.target.closest('[data-open]'); if (b && e.button === 1) open(b.dataset.open, e) })

/* ---- search box ---- */
const q = $('#q'), hints = $('#hints'), box = $('#search')
let rows = [], at = -1, typed = '', ticket = 0
const isAddress = t => /^[a-z][a-z0-9+.-]*:\/\/\S+$/i.test(t) || /^(localhost|\d{1,3}(\.\d{1,3}){3})(:\d+)?([/?#]\S*)?$/i.test(t) || /^[^\s/]+\.[a-z][a-z0-9-]{1,}(:\d+)?([/?#]\S*)?$/i.test(t)
const plain = t => t.normalize('NFC').toLowerCase()                                 // Bangla letters such as য় have two spellings
const toURL = t => /^[a-z][a-z0-9+.-]*:\/\//i.test(t) ? t : 'http://' + t       // the browser itself tries https first
function go (text, e) {
  text = text.trim()
  if (!text) return
  if (isAddress(text)) open(toURL(text), e)
  else chrome.search.query({ text, disposition: e && e.ctrlKey ? 'NEW_TAB' : 'CURRENT_TAB' })
}
function draw () {
  hints.textContent = ''; hints.hidden = !rows.length; box.classList.toggle('open', !!rows.length)
  rows.forEach((r, i) => {
    const li = el('li', i === at ? 'on' : '')
    if (r.url) { const im = el('img'); im.src = favicon(r.url, 32); li.append(im) } else li.append(icon(r.go ? 'globe' : 'search'))
    li.append(el('span', '', r.text))
    if (r.url) li.append(el('span', 'sub', r.url.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '')))
    li.addEventListener('mousedown', e => { e.preventDefault(); if (e.button < 2) r.url ? open(r.url, e) : go(r.text, e) })
    hints.append(li)
  })
}
async function suggest () {
  const text = q.value.trim(), my = ++ticket
  typed = q.value; at = -1; $('#clear').hidden = !q.value
  if (!text) { rows = []; return draw() }
  const seen = new Set(), here = []
  const [bm, hi] = await Promise.all([chrome.bookmarks.search(text).catch(() => []), chrome.history.search({ text, maxResults: 12, startTime: 0 }).catch(() => [])])
  if (my !== ticket) return
  for (const x of [...bm.slice(0, 2), ...hi.sort((a, b) => b.typedCount * 3 + b.visitCount - a.typedCount * 3 - a.visitCount)]) {
    if (here.length >= 3 || !/^https?:/.test(x.url || '') || seen.has(x.url)) continue
    seen.add(x.url); here.push({ text: x.title || x.url, url: x.url })
  }
  const first = { text, go: isAddress(text) }
  rows = [first, ...here]; draw()
  if (!show.suggest) return
  await new Promise(resolve => setTimeout(resolve, 90))
  if (my !== ticket) return
  try {
    const r = await fetch('https://suggestqueries.google.com/complete/search?client=firefox&ie=utf-8&oe=utf-8&q=' + encodeURIComponent(text), { credentials: 'omit' })
    const list = JSON.parse(await r.text())[1]
    if (my !== ticket) return
    rows = [first, ...here, ...list.filter(s => typeof s === 'string' && plain(s) !== plain(text)).slice(0, 8 - here.length).map(s => ({ text: s }))]
    at = -1; draw()
  } catch (e) {}
}
q.addEventListener('input', suggest)
q.addEventListener('focus', () => { if (q.value.trim() && !rows.length) suggest() })
q.addEventListener('blur', () => { ticket++; rows = []; draw() })
q.addEventListener('keydown', e => {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    if (!rows.length) return
    e.preventDefault()
    at = (at + (e.key === 'ArrowDown' ? 1 : -1) + rows.length + 1) % (rows.length + 1)
    if (at === rows.length) at = -1
    q.value = at < 0 ? typed : rows[at].text
    ;[...hints.children].forEach((li, i) => li.classList.toggle('on', i === at))
  } else if (e.key === 'Escape') { if (rows.length) { rows = []; at = -1; draw() } else { q.value = ''; $('#clear').hidden = true } }
})
box.addEventListener('submit', e => { e.preventDefault(); const r = rows[at]; r && r.url ? open(r.url) : go(q.value) })
$('#clear').addEventListener('click', () => { q.value = ''; suggest(); q.focus() })

/* ---- shortcuts ---- */
let noIcon = null                                                      // what the browser answers for a site it has no icon for
const bytes = u => fetch(u).then(r => r.arrayBuffer()).then(b => String.fromCharCode(...new Uint8Array(b).slice(0, 4000)))
async function siteIcon (i, t) {
  const letter = () => { i.textContent = [...t.t.trim()][0] || '?'; i.style.color = 'hsl(' + [...t.t].reduce((a, c) => a * 31 + c.codePointAt(0), 7) % 360 + ' 65% 50%)' }
  const im = el('img'); im.alt = ''
  if (t.p) { im.src = 'img/site-' + t.p + '.png'; im.onerror = letter; i.append(im); return }
  letter()
  try {
    noIcon = noIcon || bytes(favicon('https://no-such-site.invalid/', 64))
    const [mine, none] = await Promise.all([bytes(favicon(t.u, 64)), noIcon])
    if (mine !== none) { im.src = favicon(t.u, 64); i.replaceChildren(im) }
  } catch (e) {}
}
function drawTiles () {
  const w = $('#tiles'); w.textContent = ''; w.hidden = !show.tiles
  tiles.forEach((t, n) => {
    const a = el('a', 'tile'); a.href = t.u; a.title = t.t + '\n' + t.u; a.draggable = true
    const i = el('i'); siteIcon(i, t)
    const b = el('button'); b.title = 'Change or remove'; b.append(icon('dots'))
    b.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); edit(n) })
    a.append(i, el('span', '', t.t), b)
    a.addEventListener('contextmenu', e => { e.preventDefault(); edit(n) })
    a.addEventListener('dragstart', e => { a.classList.add('drag'); e.dataTransfer.setData('text/x-tile', n) })
    a.addEventListener('dragend', () => a.classList.remove('drag'))
    a.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('text/x-tile')) { e.preventDefault(); a.classList.add('over') } })
    a.addEventListener('dragleave', () => a.classList.remove('over'))
    a.addEventListener('drop', e => { e.preventDefault(); const f = +e.dataTransfer.getData('text/x-tile'); const l = tiles.slice(); l.splice(n, 0, ...l.splice(f, 1)); save(l) })
    w.append(a)
  })
  if (tiles.length < 20) {
    const a = el('a', 'tile'); a.tabIndex = 0; const i = el('i'); i.append(icon('plus')); a.append(i, el('span', '', 'Add')); a.title = 'Add a shortcut'
    a.addEventListener('click', () => edit(-1)); a.addEventListener('keydown', e => { if (e.key === 'Enter') edit(-1) }); w.append(a)
  }
}
function save (l) { tiles = l; chrome.storage.local.set({ tiles }); drawTiles() }
let editing = -1
function edit (n) {
  const f = $('#edit form'); editing = n
  $('#edit h2').textContent = n < 0 ? 'New shortcut' : 'Change the shortcut'
  $('#del').hidden = n < 0; f.t.value = n < 0 ? '' : tiles[n].t; f.u.value = n < 0 ? '' : tiles[n].u
  $('#edit').showModal(); (n < 0 ? f.u : f.t).focus()
}
$('#no').addEventListener('click', () => $('#edit').close())
$('#del').addEventListener('click', () => { $('#edit').close(); save(tiles.filter((t, i) => i !== editing)) })
$('#edit form').u.addEventListener('blur', e => {                      // the name writes itself
  const f = $('#edit form'); if (f.t.value || !e.target.value) return
  const h = e.target.value.replace(/^[a-z]+:\/\//i, '').replace(/^www\./i, '').split(/[./]/)[0]; f.t.value = h.charAt(0).toUpperCase() + h.slice(1)
})
$('#edit form').addEventListener('submit', e => {
  const f = e.target, l = tiles.slice(); let u = f.u.value.trim(); if (!/^[a-z]+:\/\//i.test(u)) u = 'https://' + u
  try { u = new URL(u).href } catch (err) { e.preventDefault(); return toast('That is not a web address.') }
  const old = tiles[editing], t = { t: f.t.value.trim(), u }
  if (old && old.p && old.u === u) t.p = old.p
  editing < 0 ? l.push(t) : l[editing] = t
  save(l)
})

/* ---- recently closed ---- */
async function drawRecent () {
  const w = $('#recent .chips'); w.textContent = ''
  const got = (await chrome.sessions.getRecentlyClosed({ maxResults: 15 })).filter(s => s.tab && /^(https?|file):/.test(s.tab.url))
  const seen = new Set()
  for (const s of got) {
    if (seen.size >= 4 || seen.has(s.tab.url)) continue
    seen.add(s.tab.url)
    const a = el('a'); a.title = s.tab.url; const im = el('img'); im.src = favicon(s.tab.url, 32); a.append(im, el('span', '', s.tab.title || s.tab.url))
    a.addEventListener('click', () => chrome.sessions.restore(s.tab.sessionId)); w.append(a)
  }
  $('#recent').hidden = !show.recent || !seen.size
}
chrome.sessions.onChanged.addListener(drawRecent)

/* ---- what the page shows ---- */
$('#look').addEventListener('click', () => { const b = $('#look-box'); b.hidden = !b.hidden; $('#look').setAttribute('aria-expanded', String(!b.hidden)) })
$('#look-box').addEventListener('change', e => { show[e.target.name] = e.target.checked; chrome.storage.local.set({ show }); apply() })
$('#reset').addEventListener('click', () => { save(FIRST); toast('The first shortcuts are back.') })
function apply () { for (const k in show) $('#look-box')[k].checked = show[k]; $('#cards').hidden = !show.cards; drawTiles(); drawRecent() }
chrome.storage.local.get(['tiles', 'show'], s => { Object.assign(show, s.show); if (Array.isArray(s.tiles)) tiles = s.tiles; apply() })
