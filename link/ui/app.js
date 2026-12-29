// app.js - the talk with the program behind this page, and what every view uses
'use strict'
const $ = s => document.querySelector(s), B = document.body
const el = (t, a, ...k) => { const e = document.createElement(t); for (const n in a || {}) n.startsWith('on') ? e.addEventListener(n.slice(2), a[n]) : n === 'html' ? e.innerHTML = a[n] : a[n] === false || a[n] == null ? 0 : e.setAttribute(n, a[n] === true ? '' : a[n]); e.append(...k.flat().filter(x => x != null && x !== false)); return e }
const I = n => el('i', { 'aria-hidden': 'true' }, ICONS[n])
document.querySelectorAll('i[data-i]').forEach(e => { e.textContent = ICONS[e.dataset.i]; e.setAttribute('aria-hidden', 'true') })

let sock, nid = 0, st = null
const waits = new Map(), hears = {}
const on = (ev, f) => (hears[ev] ||= []).push(f)
const fire = (ev, v) => (hears[ev] || []).forEach(f => f(v))
const ask = (m, more) => new Promise((ok, no) => {
  if (!sock || sock.readyState !== 1) return no(new Error('Bongo Link is starting.'))
  waits.set(++nid, [ok, no]); sock.send(JSON.stringify({ id: nid, m, ...more }))
})
const lap = q => ask('laptop', { q })                       // a question for the laptop's helper
const order = q => lap({ m: 'order', q })

function dial() {
  sock = new WebSocket('ws://' + location.host + '/ws')
  sock.onopen = async () => { st = await ask('state'); fire('state', st) }
  sock.onmessage = e => {
    const d = JSON.parse(e.data)
    if (d.ev) { if (d.ev === 'status' && st) { st.status = d.v } if (d.ev === 'settings' && st) st.settings = d.v; fire(d.ev, d.v); return }
    const w = waits.get(d.id); waits.delete(d.id); if (w) d.e != null ? w[1](new Error(d.e)) : w[0](d.r)
  }
  sock.onclose = () => { waits.forEach(w => w[1](new Error('Bongo Link was closed.'))); waits.clear(); setTimeout(dial, 700) }
}

let toastT
const toast = t => { $('#toast').textContent = t; $('#toast').classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => $('#toast').classList.remove('on'), Math.max(2600, t.length * 60)) }
const tryIt = async (p, okText) => { try { const r = await p; if (okText) toast(okText); return r } catch (e) { toast(e.message) } }

function menu(at, items) {
  const m = $('#menu'); m.replaceChildren(...items.filter(Boolean).map(x => x === '-' ? el('hr') : el('button', { role: 'menuitem', class: x.red ? 'red' : null, onclick: () => { hide(); x.go() } }, x.i && I(x.i), x.t, x.k && el('small', {}, x.k))))
  const hide = () => { m.style.display = 'none'; removeEventListener('pointerdown', out, true); removeEventListener('keydown', key, true); m.at?.focus?.() }
  const out = e => { if (!m.contains(e.target)) { hide() } }
  const key = e => {
    const l = [...m.querySelectorAll('button')], i = l.indexOf(document.activeElement)
    if (e.key === 'Escape') hide(); else if (e.key === 'ArrowDown') l[(i + 1) % l.length].focus(); else if (e.key === 'ArrowUp') l[(i - 1 + l.length) % l.length].focus(); else return
    e.preventDefault(); e.stopPropagation()
  }
  m.style.display = 'block'; const r = at instanceof Element ? at.getBoundingClientRect() : { left: at.x, right: at.x, bottom: at.y, top: at.y }
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - m.offsetWidth - 8)) + 'px'; m.style.top = (r.bottom + 6 + m.offsetHeight > innerHeight ? Math.max(8, r.top - m.offsetHeight - 6) : r.bottom + 6) + 'px'
  m.at = at instanceof Element ? at : null; m.querySelector('button')?.focus({ preventScroll: true }); setTimeout(() => { addEventListener('pointerdown', out, true); addEventListener('keydown', key, true) })
}
// a question in the middle; resolves to the text, true, or null
const question = (title, text, { yes = 'OK', no = 'Cancel', input, red } = {}) => new Promise(done => {
  const w = $('#ask'), f = el('form', { method: 'dialog' }), box = input != null && el('input', { value: input, spellcheck: 'false' })
  const end = v => { w.style.display = 'none'; done(v) }
  f.append(el('h3', {}, title), text ? el('p', {}, text) : '', box || '', el('div', { class: 'row' }, el('button', { type: 'button', class: 'line', onclick: () => end(null) }, no), el('button', { class: 'main' + (red ? ' red' : '') }, yes)))
  f.onsubmit = e => { e.preventDefault(); end(box ? box.value.trim() : true) }; f.onkeydown = e => { e.stopPropagation(); if (e.key === 'Escape') end(null) }
  w.firstElementChild.replaceWith(f); w.style.display = 'grid'; if (box) { box.focus(); const d = input.lastIndexOf('.'); box.setSelectionRange(0, d > 0 ? d : input.length) } else f.querySelector('.main').focus()
})

const leave = {}, enter = {}
let view = 'home'
function go(v) {
  if (v === view || !st) return
  if (v !== 'home' && v !== 'set' && !st.laptops.length) return
  leave[view]?.(); view = v; B.dataset.view = v; document.querySelectorAll('#tabs button').forEach(b => b.classList.toggle('here', b.dataset.go === v)); enter[v]?.()
}
document.querySelectorAll('[data-go]').forEach(b => b.onclick = () => go(b.dataset.go)); $('#tabs button').classList.add('here')
$('#back').onclick = () => go('home'); $('#gear').onclick = () => go(view === 'set' ? 'home' : 'set')
$('#who').onclick = () => {
  if (!st?.laptops.length) return
  menu($('#who'), [...st.laptops.map(l => ({ i: 'laptop', t: l.name, k: l.id === st.settings.current ? 'in use' : l.addr, go: async () => { await ask('use', { laptop: l.id }); st = await ask('state'); fire('state', st) } })), '-', { i: 'plus', t: 'Add another laptop', go: () => { go('home'); fire('add') } }])
}
const bytes = n => n < 1000 ? n + ' B' : n < 1e6 ? Math.round(n / 1e3) + ' kB' : n < 1e9 ? (n / 1e6).toFixed(n < 1e7 ? 1 : 0) + ' MB' : (n / 1e9).toFixed(1) + ' GB'

on('state', s => { B.classList.toggle('none', !s.laptops.length); fire('status', s.status); (s.jobs || []).filter(j => j.state === 'run' || j.state === 'wait').forEach(j => fire('job', j)) })
on('status', s => {
  if (!st) return
  const l = $('#live'); B.classList.toggle('online', s.state === 'online'); $('#whoName').textContent = st.laptops.find(x => x.id === st.settings.current)?.name || 'Bongo Link'
  l.className = { online: 'on', looking: 'look', lost: 'bad', refused: 'bad' }[s.state] || ''; l.textContent = { online: 'Connected', looking: 'Looking for it', lost: 'Not reachable', refused: 'Must be connected again' }[s.state] || ''
})
on('clip', c => { if (c.from === 'laptop') toast('Copied on the laptop: paste it here with Ctrl+V') })
addEventListener('contextmenu', e => { if (!/^(INPUT|PRE)$/.test(e.target.tagName)) e.preventDefault() })

// files on their way (from the laptop: jobs of the program; to the laptop: uploads of this page)
const moves = new Map()
function move(id, m) {
  let e = moves.get(id); if (!e) { e = el('div', { class: 'mv' }); moves.set(id, e); $('#moves').append(e) }
  e.className = 'mv ' + (m.state === 'fail' ? 'fail' : ''); const pct = m.size ? Math.min(100, 100 * m.done / m.size) : m.state === 'done' ? 100 : 8, end = m.state !== 'run' && m.state !== 'wait'
  const u = e.querySelector('u') || el('u'); u.style.width = (m.state === 'done' ? 100 : pct) + '%'
  e.replaceChildren(el('div', {}, el('b', {}, m.name), m.state === 'done' && m.show ? [el('button', { onclick: () => tryIt(ask('job.show', { job: m.job, yes: true })) }, 'Open'), el('button', { onclick: () => tryIt(ask('job.show', { job: m.job })) }, 'Show')] : !end && m.stop ? el('button', { onclick: m.stop }, 'Stop') : null),
    el('small', {}, { run: (m.size ? bytes(m.done) + ' of ' + bytes(m.size) : bytes(m.done)) + (m.to ? ' to ' + m.to : ''), wait: 'Waiting for the connection, then it goes on', done: m.show ? 'Saved in Downloads' : 'On the laptop now', fail: m.why, stop: 'Stopped' }[m.state]), u)
  if (end) setTimeout(() => { if (moves.get(id) === e) { moves.delete(id); e.remove() } }, m.state === 'fail' ? 12000 : m.show ? 9000 : 3500)
}
on('job', j => move('j' + j.id, { ...j, job: j.id, show: true, stop: () => ask('job.stop', { job: j.id }) }))
