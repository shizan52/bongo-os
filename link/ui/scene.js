// scene.js - the overview: the laptop with its live screen; while it is not there, its screen shows the delta at night and a light that looks for it
'use strict'
const town = (lon, lat) => [(lon - 88.01) / 4.66 * .719, (26.63 - lat) / 5.89]
const TOWNS = [[90.41, 23.81, 3], [91.78, 22.36, 2.2], [89.55, 22.82, 1.6], [88.6, 24.37, 1.6], [91.87, 24.9, 1.6], [90.37, 22.7, 1.3], [89.25, 25.74, 1.4], [90.41, 24.75, 1.4], [91.18, 23.46, 1.4], [89.37, 24.85, 1.3], [89.21, 23.17, 1.2], [88.64, 25.63, 1.1], [92, 21.45, 1.3], [89.24, 24, 1], [89.12, 23.9, .9], [91.1, 22.82, 1], [89.84, 23.6, 1], [89.92, 24.25, 1], [89.94, 24.93, .9], [91.11, 23.96, 1], [91.4, 23.02, .9], [89.07, 22.72, .8], [90.65, 22.69, .8], [90.42, 24, 1.8], [90.5, 23.62, 1.6], [88.46, 26.03, .8], [91.41, 24.38, .8], [90.35, 22.36, .7], [89.7, 24.45, .9], [88.93, 24.8, .8]].map(([a, b, s]) => [...town(a, b), s])
const mapC = $('#map'), still = matchMedia('(prefers-reduced-motion: reduce)').matches
let mapBase, mapMode = '', mapT = 0, mapRaf = 0
function shape(c, list, k, x0, y0, close) { c.beginPath(); for (const l of list) { for (let i = 0; i < l.length; i += 2) c[i ? 'lineTo' : 'moveTo'](x0 + l[i] * k, y0 + l[i + 1] * k); close && c.closePath() } }
function mapSize() {
  const r = devicePixelRatio, w = Math.round(mapC.clientWidth * r), h = Math.round(mapC.clientHeight * r); if (!w || mapC.width === w && mapC.height === h && mapBase) return
  mapC.width = w; mapC.height = h; const b = mapBase = document.createElement('canvas'); b.width = w; b.height = h
  const c = b.getContext('2d'), k = h * .9, x0 = (w - k * .719) / 2, y0 = h * .05, M = BONGO_MAP; b.k = [k, x0, y0]
  let g = c.createRadialGradient(w / 2, h * .5, 0, w / 2, h * .5, w * .62); g.addColorStop(0, '#12213d'); g.addColorStop(1, '#070d1a'); c.fillStyle = g; c.fillRect(0, 0, w, h)
  shape(c, [M.land, ...M.islands], k, x0, y0, true); g = c.createLinearGradient(0, y0, 0, y0 + k); g.addColorStop(0, '#174e49'); g.addColorStop(1, '#0d3440'); c.fillStyle = g; c.fill()
  c.save(); c.clip(); shape(c, M.rivers, k, x0, y0); c.strokeStyle = '#0a1a2e'; c.lineWidth = Math.max(1, k * .0045); c.lineJoin = 'round'; c.stroke(); c.restore()
  for (const [x, y, s] of TOWNS) { const X = x0 + x * k, Y = y0 + y * k, R = k * .017 * s; g = c.createRadialGradient(X, Y, 0, X, Y, R); g.addColorStop(0, '#ffdf9acc'); g.addColorStop(.25, '#ffc55266'); g.addColorStop(1, '#ffc55200'); c.fillStyle = g; c.fillRect(X - R, Y - R, 2 * R, 2 * R) }
}
function mapDraw(t) {
  mapRaf = 0; if (view !== 'home' || document.hidden || !mapMode) return
  mapSize(); if (!mapBase) return
  const c = mapC.getContext('2d'), [k, x0, y0] = mapBase.k, L = BONGO_MAP.land, n = L.length / 2; c.drawImage(mapBase, 0, 0)
  if (mapMode === 'look' || mapMode === 'code') {                     // a light runs along the border, as when the laptop starts
    const m = Math.floor(n / 2), len = Math.floor(m * .24), head = Math.floor((still ? .3 : (t - mapT) / 5200 % 1) * m), px = i => x0 + L[(i % m) * 4] * k, py = i => y0 + L[(i % m) * 4 + 1] * k
    c.lineCap = c.lineJoin = 'round'
    for (let i = 0; i < len; i += 6) {
      const q = i / len, s = head - len + i + m; c.beginPath(); c.moveTo(px(s), py(s)); for (let j = 1; j <= 6; j++) { if (Math.hypot(px(s + j) - px(s + j - 1), py(s + j) - py(s + j - 1)) < k * .05) c.lineTo(px(s + j), py(s + j)); else c.moveTo(px(s + j), py(s + j)) }
      c.strokeStyle = `rgba(255,${197 + 24 * q | 0},${82 + 90 * q | 0},${q ** 1.6})`; c.lineWidth = k * (.002 + .005 * q); c.stroke()
    }
  }
  if (mapMode === 'code') { c.fillStyle = '#070d1ac4'; c.fillRect(0, 0, mapC.width, mapC.height) }
  if (mapMode !== 'rest' && !still) mapRaf = requestAnimationFrame(mapDraw)
}
const mapShow = m => { if (m !== mapMode) mapT = performance.now(); mapMode = m; if (!mapRaf && m) mapRaf = requestAnimationFrame(mapDraw) }
addEventListener('resize', () => { if (mapMode && !mapRaf) mapRaf = requestAnimationFrame(mapDraw) })

let pairing = null, adding = false, found = null, finding = 0, info = null, infoT = 0
const over = (...k) => $('#over').replaceChildren(...k), side = (...k) => $('#side').replaceChildren(...k.filter(Boolean))
const act = (i, t, s, go, x = {}) => el('li', {}, el('button', { class: 'do' + (x.off ? ' off' : ''), onclick: go, disabled: x.dis }, I(i), el('span', {}, t, s ? el('small', {}, s) : null)))

async function seek() {                                               // which laptops are here?
  if (finding) return; finding = 1
  while (st && view === 'home' && !pairing && (adding || !st.laptops.length)) { try { found = await ask('find') } catch { } if (!pairing && (adding || !st.laptops.length)) paint(); await new Promise(r => setTimeout(r, found?.length ? 4000 : 900)) }
  finding = 0
}
async function pairWith(addr, name) { pairing = { addr, name: name || addr }; paint(); try { await ask('pair', { addr }) } catch (e) { pairing.why = e.message; paint() } }
on('pair.code', c => { if (pairing) { pairing.code = c.code; pairing.name = c.name || pairing.name; paint() } })
on('pair.end', async e => { if (!pairing) return; if (!e.ok) { pairing.why = e.why; pairing.code = null; return paint() } pairing = null; adding = false; st = await ask('state'); fire('state', st); toast(e.laptop.name + ' is connected') })
on('add', () => { adding = true; found = null; paint(); seek() })
const endPair = () => { ask('pair.stop').catch(() => 0); pairing = null; paint(); seek() }

function paint() {
  if (!st || view !== 'home') return
  const s = st.status, none = !st.laptops.length || adding, on = s.state === 'online' && !none && !pairing, L = $('#lap'); L.classList.toggle('on', on && Mini.live); L.disabled = !on
  if (pairing) {
    mini(false); $('#facts').textContent = ''
    if (pairing.why) { mapShow('rest'); over(); side(el('h1', {}, 'That did not work'), el('p', {}, pairing.why), el('div', { class: 'row' }, el('button', { class: 'main', onclick: () => pairWith(pairing.addr, pairing.name) }, 'Try again'), el('button', { class: 'line', onclick: endPair }, 'Back'))) }
    else if (pairing.code) {
      mapShow('code'); over(el('span', { class: 'code' }, pairing.code.slice(0, 3) + ' ' + pairing.code.slice(3)))
      side(el('h1', {}, 'Do you see this number on the laptop?'), el('p', {}, pairing.said ? 'Now press Allow on the laptop.' : 'The same number on both screens means that nobody stands in between. Then press Allow on the laptop, too.'),
        el('div', { class: 'row' }, pairing.said ? null : el('button', { class: 'main', onclick: () => { pairing.said = true; ask('pair.answer', { yes: true }); paint() } }, 'They match'), el('button', { class: 'line', onclick: () => { if (!pairing.said) ask('pair.answer', { yes: false }).catch(() => 0); endPair() } }, pairing.said ? 'Cancel' : 'No')))
    } else { mapShow('look'); over(); side(el('h1', {}, 'Asking ' + pairing.name), el('p', {}, 'Look at the laptop: a question comes up there.'), el('div', { class: 'row' }, el('button', { class: 'line', onclick: endPair }, 'Cancel'))) }
    return
  }
  if (none) {
    mini(false); mapShow('look'); over(); $('#facts').textContent = ''; if ($('#side input') === document.activeElement && document.activeElement.value) return
    const known = new Set(st.laptops.map(l => l.id)), list = (found || []).filter(f => !known.has(f.id))
    const by = el('form', {}, el('p', {}, 'Not in the list? Type the address that stands on the laptop under Settings, Network, Bongo Link.'), el('div', { class: 'row' }, el('input', { id: 'byAddr', 'aria-label': 'Address of the laptop', placeholder: '192.168.1.20', spellcheck: 'false' }), el('button', { class: 'line' }, 'Connect')))
    by.onsubmit = e => { e.preventDefault(); const v = $('#byAddr').value.trim(); if (v) pairWith(v) }
    side(el('h1', {}, list.length ? 'Which laptop is yours?' : 'Looking for your Bongo laptop'), el('p', {}, list.length ? 'Choose it. You confirm it once on the laptop, then it always connects by itself.' : 'Turn it on and bring it into the same Wi-Fi as this computer.'),
      list.length ? el('ul', {}, list.map(f => act('laptop', f.name, f.addr, () => pairWith(f.addr, f.name)))) : null, el('hr'), by, adding && st.laptops.length ? el('div', { class: 'row' }, el('button', { class: 'line', onclick: () => { adding = false; paint() } }, 'Back')) : null)
    return
  }
  const name = st.laptops.find(l => l.id === st.settings.current)?.name || 'the laptop'
  if (s.state === 'refused') { mini(false); mapShow('rest'); over(); $('#facts').textContent = ''; side(el('h1', {}, name + ' does not know this computer any more'), el('p', {}, s.why || 'Somebody removed the permission on the laptop.'), el('div', { class: 'row' }, el('button', { class: 'main', onclick: () => pairWith(s.addr || st.laptops.find(l => l.id === st.settings.current).addr, name) }, 'Connect again'))); return }
  if (!on) {
    mini(false); info = null; mapShow('look'); over(); $('#facts').textContent = s.why || ''
    side(el('h1', {}, s.state === 'lost' ? name + ' is not reachable' : 'Looking for ' + name), el('p', {}, s.state === 'lost' ? 'Is it on, and in the same Wi-Fi? As soon as it answers, everything goes on by itself.' : 'It connects by itself, also when its address has changed.'), el('div', { class: 'row' }, el('button', { class: 'line', onclick: () => ask('again') }, 'Try now')))
    return
  }
  if (!document.hidden) mini(true); if (Mini.live) mapShow(''); else mapShow('rest')
  over('Open the screen'); const n = info || {}, w = n.wifi && (n.wifi[1] > -60 ? 'strong Wi-Fi' : n.wifi[1] > -72 ? 'good Wi-Fi' : 'weak Wi-Fi'), b = n.battery
  $('#facts').textContent = [b && `Battery ${b[0]}%` + (/^(Charging|Full)/.test(b[1]) ? ', plugged in' : ''), w, n.mem && `${bytes(n.mem[1] - n.mem[0])} memory free`, n.disk && `${bytes(n.disk[1] - n.disk[0])} space free`].filter(Boolean).map((x, i) => i ? x : x[0].toUpperCase() + x.slice(1)).join(', ')
  if ($('#side').contains(document.activeElement) && $('#side').dataset.on === name + n.locked + n.mute + n.dark) return
  $('#side').dataset.on = name + n.locked + n.mute + n.dark
  side(el('ul', {}, act('monitor', 'Use its screen', 'Mouse and keyboard work there', () => go('screen')), act('folder', 'Files', 'Fetch them, or drop yours in', () => go('files')), act('terminal-window', 'Terminal', null, () => go('term')), el('hr'),
    act(n.mute ? /* icons */ 'speaker-slash' : 'speaker-high' /* */, n.mute ? 'Sound is off' : 'Turn the sound off', null, () => quick('set mute ' + (n.mute ? 0 : 1)), { off: n.mute }), act('lock-simple', n.locked ? 'It is locked' : 'Lock it', null, () => quick('lock'), { dis: n.locked }), act('power', 'Power', null, e => power(e.currentTarget))))
}
const quick = async q => { await tryIt(order(q)); setTimeout(look, 250) }
const power = at => menu(at, [{ i: 'moon', t: 'Turn its screen off', go: () => tryIt(order('screen off')) }, { i: 'arrow-clockwise', t: 'Restart', go: async () => { if (await question('Restart the laptop?', 'Open programs there are closed. Bongo Link connects again by itself.', { yes: 'Restart' })) tryIt(order('power reboot')) } }, { i: 'power', t: 'Shut down', red: true, go: async () => { if (await question('Shut the laptop down?', 'You have to press its power button to turn it on again.', { yes: 'Shut down', red: true })) tryIt(order('power off')) } }])

async function look() { clearTimeout(infoT); if (!st || st.status.state !== 'online' || document.hidden) return; try { info = await lap({ m: 'state' }); fire('info', info) } catch { } if (view === 'home') paint(); infoT = setTimeout(look, 8000) }
on('status', s => { if (s.state === 'online' && !info) look(); paint(); if (!st.laptops.length) seek() })
on('info', () => 0)
enter.home = () => { paint(); look(); seek() }; leave.home = () => { mini(false); clearTimeout(infoT) }
$('#lap').onclick = () => go('screen')
document.addEventListener('visibilitychange', () => { if (view !== 'home') return; if (document.hidden) mini(false); else { paint(); look(); seek() } })
$('#say').onsubmit = async e => { e.preventDefault(); const q = $('#sayIn').value.trim(); if (!q) return; $('#sayOut').textContent = 'Doing it'; try { const r = await lap({ m: 'do', q }); $('#sayOut').textContent = r.text || 'Done'; $('#sayIn').select() } catch (x) { $('#sayOut').textContent = x.message } look() }
addEventListener('pointerdown', e => { if (!$('#say').contains(e.target)) $('#sayOut').textContent = '' })
$('#sayIn').onkeydown = e => { if (e.key === 'Escape') { $('#sayOut').textContent = ''; e.target.value = '' } }
