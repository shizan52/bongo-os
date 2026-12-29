// files.js - the laptop's folders: look, fetch, send, rename, delete
'use strict'
let dir = 'D:/', items = [], sel = new Set(), cur = -1, sortBy = 0, sortUp = true, lsN = 0, spots = []
const KIND = /* icons */ [['image', /\.(jpe?g|png|gif|webp|svg|bmp|heic|avif)$/i], ['music-notes', /\.(mp3|flac|ogg|opus|m4a|wav|aac)$/i], ['film-strip', /\.(mp4|mkv|webm|mov|avi|m4v)$/i], ['file-zip', /\.(zip|7z|rar|tar|gz|xz|zst|tgz)$/i], ['file-text', /\.(txt|md|pdf|docx?|odt|rtf|csv|xlsx?|pptx?)$/i]] /* */
const PLACE = /* icons */ { desktop: 'desktop', documents: 'file-text', downloads: 'download-simple', pictures: 'image', music: 'music-notes', videos: 'film-strip', drive: 'hard-drive', usb: 'usb', system: 'hard-drives', folder: 'folder', file: 'file' } /* */
const when = t => { const d = new Date(t * 1000), n = new Date(); return d.toDateString() === n.toDateString() ? 'Today ' + d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: d.getFullYear() === n.getFullYear() ? undefined : 'numeric' }) }
const join = (d, n) => d.replace(/\/?$/, '/') + n, R = $('#rows')

enter.files = () => { open(dir); if (st.status.state === 'online') lap({ m: 'places' }).then(r => { spots = r; showSpots(); crumbs() }).catch(() => 0) }
leave.files = () => B.classList.remove('acting')
on('status', s => { if (view === 'files' && s.state === 'online' && !items.length) enter.files() })
function showSpots() { $('#places').replaceChildren(...spots.map(p => el('button', { class: p.p === dir ? 'here' : null, title: p.n, onclick: () => open(p.p) }, I(PLACE[p.k] || 'folder'), el('span', {}, p.n)))) }
async function open(p, focus) {
  const n = ++lsN; let r
  try { r = await lap({ m: 'ls', path: p }) } catch (e) { if (n !== lsN) return; if (p === dir) { items = []; R.replaceChildren(el('p', { class: 'empty' }, e.message)) } else toast(e.message); return }
  if (n !== lsN) return; const same = dir === r.path; dir = r.path; items = r.items; const old = new Set(sel); sel = new Set(); if (same) items.forEach(x => old.has(x[0]) && sel.add(x[0])); if (focus) sel = new Set([focus])
  sort(); cur = items.findIndex(x => sel.has(x[0])); showSpots(); rows(!same); acts()
  crumbs()
}
function crumbs() {
  const spot = spots.filter(s => dir === s.p || dir.startsWith(join(s.p, ''))).sort((a, b) => b.p.length - a.p.length)[0], base = spot ? spot.p : dir.slice(0, 3), rest = dir.slice(base.length).split('/').filter(Boolean)
  const k = [el('button', { onclick: () => open(base) }, spot?.n || base)]; let q = base; for (const x of rest) { q = join(q, x); const to = q; k.push(I('caret-right'), el('button', { onclick: () => open(to) }, x)) } $('#crumbs').replaceChildren(...k)
}
function sort() { const f = sortUp ? 1 : -1, c = new Intl.Collator('en', { numeric: true, sensitivity: 'base' }); items.sort((a, b) => b[1] - a[1] || (sortBy ? (a[sortBy] - b[sortBy]) * f : 0) || c.compare(a[0], b[0]) * (sortBy ? 1 : f)); document.querySelectorAll('#heads button').forEach(b => b.classList.toggle('here', +b.dataset.s === sortBy)) }
$('#heads').onclick = e => { const b = e.target.closest('button'); if (!b) return; const s = +b.dataset.s; if (s === sortBy) sortUp = !sortUp; else { sortBy = s; sortUp = !s } sort(); rows() }
function rows(top) {
  if (!items.length) R.replaceChildren(el('p', { class: 'empty' }, 'Nothing is in this folder. Drop files here to send them to the laptop.'))
  else R.replaceChildren(...items.map((x, i) => el('div', { class: 'f' + (x[1] ? ' d' : '') + (sel.has(x[0]) ? ' sel' : ''), role: 'option', 'aria-selected': sel.has(x[0]), 'data-n': i }, I(x[1] ? 'folder' : KIND.find(k => k[1].test(x[0]))?.[0] || 'file'), el('span', {}, x[0]), el('span', {}, x[1] ? '' : bytes(x[2])), el('span', {}, when(x[3])))))
  if (top) R.scrollTop = 0; else if (cur > 0) R.children[cur]?.scrollIntoView({ block: 'nearest' })
}
const marks = () => { for (const r of R.children) { if (r.dataset.n) { const s = sel.has(items[r.dataset.n][0]); r.classList.toggle('sel', s); r.setAttribute('aria-selected', s) } } acts() }
const chosen = () => items.filter(x => sel.has(x[0]))
function pickAt(i, e) {
  if (i < 0 || i >= items.length) return; const n = items[i][0]
  if (e?.shiftKey && cur >= 0) { const [a, b] = cur < i ? [cur, i] : [i, cur]; if (!e.ctrlKey) sel.clear(); for (let k = a; k <= b; k++) sel.add(items[k][0]); marks(); R.children[i].scrollIntoView({ block: 'nearest' }); return }
  if (e?.ctrlKey || e?.metaKey) sel.has(n) ? sel.delete(n) : sel.add(n); else sel = new Set([n])
  cur = i; marks(); R.children[i].scrollIntoView({ block: 'nearest' })
}
R.addEventListener('pointerdown', e => { const r = e.target.closest('.f'); R.focus(); if (!r) { if (e.offsetX < R.clientWidth) { sel.clear(); marks() } return } const i = +r.dataset.n; if (e.button === 2 && sel.has(items[i][0])) return; pickAt(i, e) })
R.addEventListener('dblclick', e => { const r = e.target.closest('.f'); if (r) enterItem(items[r.dataset.n]) })
R.addEventListener('contextmenu', e => { const c = chosen(), r = e.target.closest('.f'), at = { x: e.clientX, y: e.clientY }; e.preventDefault(); if (!r || !c.length) return menu(at, [{ i: 'folder', t: 'New folder', go: make }, { i: 'upload-simple', t: 'Send files here', go: () => $('#pick').click() }]); menu(at, verbs(c)) })
const enterItem = x => x[1] ? open(join(dir, x[0])) : fetchThem([x], true)
const opens = new Set()
async function fetchThem(list, show) { for (const x of list) { const id = await tryIt(ask('save', { path: join(dir, x[0]) })); if (show && id) opens.add(id) } }
on('job', j => { if (j.state === 'done' && opens.delete(j.id)) tryIt(ask('job.show', { job: j.id, yes: true })) })
const verbs = c => [
  c.length === 1 && c[0][1] && { i: 'folder', t: 'Open', k: 'Enter', go: () => enterItem(c[0]) }, c.length === 1 && !c[0][1] && { i: 'laptop', t: 'Open on the laptop', go: () => tryIt(order('file ' + join(dir, c[0][0])), 'Opened on the laptop') },
  { i: 'download-simple', t: 'Save to this computer', go: () => fetchThem(c) }, '-', c.length === 1 && { i: 'pencil-simple', t: 'Rename', k: 'F2', go: () => rename(c[0]) }, { i: 'trash', t: 'Delete', k: 'Del', red: true, go: () => away(c) }]
function acts() {
  const c = chosen(), a = $('#act'); a.classList.toggle('on', !!c.length); B.classList.toggle('acting', !!c.length && view === 'files'); if (!c.length) return a.replaceChildren(); const n = c.reduce((s, x) => s + x[2], 0)
  a.replaceChildren(el('span', {}, c.length === 1 ? c[0][0] : c.length + ' chosen' + (n ? ', ' + bytes(n) : '')), !c.some(x => x[1]) && c.length === 1 ? el('button', { class: 'line', onclick: () => tryIt(order('file ' + join(dir, c[0][0])), 'Opened on the laptop') }, 'Open on the laptop') : '', el('button', { class: 'main', onclick: () => fetchThem(c) }, 'Save to this computer'), el('button', { class: 'flat', 'aria-label': 'More', onclick: e => menu(e.currentTarget, verbs(c)) }, I('dots-three')))
}
async function make() { const n = await question('New folder', '', { yes: 'Make it', input: 'New folder' }); if (n) { const r = await tryIt(lap({ m: 'mkdir', path: dir, name: n })); if (r) open(dir, r) } }
async function rename(x) { const n = await question('Rename', '', { yes: 'Rename', input: x[0] }); if (n && n !== x[0]) { if (await tryIt(lap({ m: 'rename', path: join(dir, x[0]), name: n }))) open(dir, n) } R.focus() }
async function away(c) { const w = c.length === 1 ? '"' + c[0][0] + '"' : c.length + ' things'; if (await question('Delete ' + w + '?', 'It goes to the laptop\u2019s Recycle Bin and can be taken back there.', { yes: 'Delete', red: true })) { await tryIt(lap({ m: 'trash', paths: c.map(x => join(dir, x[0])) }), w + ' is in the Recycle Bin'); sel.clear(); open(dir) } R.focus() }
$('#mk').onclick = make; $('#up').onclick = () => $('#pick').click(); $('#pick').onchange = e => { send([...e.target.files].map(f => [f, f.name])); e.target.value = '' }

let typed = '', typedT = 0
R.addEventListener('keydown', e => {
  const c = chosen(), k = e.key; if (k === 'ArrowDown' || k === 'ArrowUp') pickAt(Math.max(0, Math.min(items.length - 1, cur + (k === 'ArrowDown' ? 1 : -1))), { shiftKey: false })
  else if (k === 'Home') pickAt(0); else if (k === 'End') pickAt(items.length - 1); else if (k === 'Enter' && c.length === 1) enterItem(c[0]); else if (k === 'F2' && c.length === 1) rename(c[0]); else if (k === 'Delete' && c.length) away(c); else if (k === 'F5') open(dir)
  else if (k === 'Backspace') { if (!/^[A-Z]:\/$/.test(dir)) open(dir.replace(/[^/]+\/?$/, '')) } else if (k === 'a' && (e.ctrlKey || e.metaKey)) { sel = new Set(items.map(x => x[0])); marks() } else if (k === 'Escape') { sel.clear(); marks() }
  else if (k.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) { typed = performance.now() - typedT > 900 ? k : typed + k; typedT = performance.now(); const i = items.findIndex(x => x[0].toLowerCase().startsWith(typed.toLowerCase())); if (i >= 0) pickAt(i) } else return
  e.preventDefault()
})

// sending: one after the other; a break only makes it wait
let upN = 0, line = Promise.resolve()
const online = () => new Promise(ok => { const t = () => st?.status.state === 'online' ? ok() : setTimeout(t, 400); t() })
function up(f, to, id) {
  const m = { name: f.name, size: f.size, done: 0, state: 'wait' }; let x, off = false; m.stop = () => { off = true; x?.abort(); m.state = 'stop'; move(id, m) }; move(id, m)
  return async () => {
    for (let n = 0; n < 6 && !off; n++) {
      await online(); if (off) return; m.state = 'run'; m.done = 0; move(id, m); let t = 0
      const why = await new Promise(ok => { x = new XMLHttpRequest(); x.open('POST', '/put?path=' + encodeURIComponent(to)); x.upload.onprogress = e => { m.done = e.loaded; const p = performance.now(); if (p - t > 150) { t = p; move(id, m) } }; x.onload = () => ok(x.status === 200 ? '' : x.responseText.trim() || 'The laptop did not take it.'); x.onerror = () => ok('The connection ended.'); x.onabort = () => ok('stop'); x.send(f) })
      if (off) return; if (!why) { m.state = 'done'; return move(id, m) }
      if (!/connection|not connected|reach/i.test(why)) { m.state = 'fail'; m.why = why; return move(id, m) }
      m.state = 'wait'; move(id, m); await new Promise(r => setTimeout(r, 900))
    }
    if (!off) { m.state = 'fail'; m.why = 'The connection broke too often.'; move(id, m) }
  }
}
function send(list, to = dir) { if (!list.length) return; for (const [f, rel] of list) { const go = up(f, join(to, rel), 'u' + ++upN); line = line.then(go) } line = line.then(() => { if (view === 'files' && dir === to) open(dir) }) }
async function walk(e, base, out) { if (e.isFile) out.push([await new Promise((a, b) => e.file(a, b)), base + e.name]); else { const r = e.createReader(); for (;;) { const l = await new Promise((a, b) => r.readEntries(a, b)); if (!l.length) break; for (const x of l) await walk(x, base + e.name + '/', out) } } }
let dragN = 0
const F = $('#files'), target = e => { const r = e.target.closest?.('.f.d'); return r ? join(dir, items[r.dataset.n][0]) : dir }
F.addEventListener('dragenter', e => { e.preventDefault(); dragN++; F.classList.add('drag') })
F.addEventListener('dragover', e => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; $('#drop b').textContent = target(e).replace(/^D:\/(?=.)/, '') })
F.addEventListener('dragleave', () => { if (--dragN <= 0) { dragN = 0; F.classList.remove('drag') } })
addEventListener('dragover', e => e.preventDefault())
addEventListener('drop', async e => {
  e.preventDefault(); dragN = 0; F.classList.remove('drag'); if (!st?.laptops.length || view === 'set') return; const to = view === 'files' ? target(e) : 'D:/Desktop', es = [...e.dataTransfer.items].map(i => i.webkitGetAsEntry?.()).filter(Boolean), out = []
  for (const x of es) await walk(x, '', out).catch(() => toast('"' + x.name + '" could not be read.')); send(out, to); if (view !== 'files' && out.length) toast('It goes to the laptop\u2019s desktop')
})
