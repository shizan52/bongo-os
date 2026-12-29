// screen.js - the live picture (H.264, decoded by the graphics chip) and everything that goes back: keyboard, mouse, fingers
'use strict'
class Cast {
  constructor(canvas, o) { this.c = canvas; this.g = canvas.getContext('2d', { alpha: false, desynchronized: !o.small }); this.o = o; this.got = 0; this.live = false }
  open() {
    if (this.s) return
    const s = this.s = new WebSocket('ws://' + location.host + '/cast?' + (this.o.small ? 'small=1&view=1' : '')); s.binaryType = 'arraybuffer'; this.got = 0
    s.onmessage = e => { if (s === this.s) this.take(new Uint8Array(e.data)) }
    s.onclose = () => { if (s !== this.s) return; this.close(); this.o.note?.(this.stopped ? 'stopped' : 'closed'); this.stopped = false }
  }
  close() { const s = this.s; this.s = null; if (s) s.close(); this.end(); this.set(false) }
  end() { try { this.d?.close() } catch { } this.d = null; this.cfg = null }
  set(v) { if (this.live !== v) { this.live = v; this.o.live?.(v) } }
  send(type, code, value, sync = 1) { if (this.s?.readyState !== 1) return; const b = new DataView(new ArrayBuffer(8)); b.setUint8(0, type); b.setUint8(1, sync); b.setInt16(2, code, true); b.setInt32(4, value, true); this.s.send(b.buffer) }
  ack() { this.send(0x40, 0, this.got - (this.d?.state === 'configured' ? this.d.decodeQueueSize : 0)) }
  fresh() { this.need = true; const t = performance.now(); if (t - (this.asked || 0) > 700) { this.asked = t; this.send(0x44, 0, 0) } }
  make() {
    try { this.d?.close() } catch { }
    const d = this.d = new VideoDecoder({
      output: f => { if (d === this.d) { const c = this.c; if (c.width !== f.displayWidth || c.height !== f.displayHeight) { c.width = f.displayWidth; c.height = f.displayHeight; this.o.size?.() } this.g.drawImage(f, 0, 0); this.n = (this.n || 0) + 1; this.set(true); this.ack() } f.close() },
      error: () => { if (d === this.d) { this.soft = true; this.d = null; this.ack(); this.fresh() } }
    })
    d.configure({ ...this.cfg, optimizeForLatency: true, hardwareAcceleration: this.soft ? 'prefer-software' : 'no-preference' }); this.need = true
  }
  take(b) {
    const k = b[0]
    if (k === 78) { this.got = 0; this.end() }                                                      // N: a new sender
    else if (k === 83) { const j = JSON.parse(new TextDecoder().decode(b.subarray(1))); if (j.wait) { this.o.note?.(j.wait); this.set(false) } if (j.stopped) { this.stopped = true } if (j.w) { this.w = j.w; this.h = j.h } }
    else if (k === 67) { const a = b.slice(1), x = n => a[n].toString(16).padStart(2, '0'); this.cfg = { codec: 'avc1.' + x(1) + x(2) + x(3), description: a, codedWidth: this.w, codedHeight: this.h }; this.make() }
    else if (k === 75 || k === 68) {
      this.got++; this.at = performance.now(); const d = this.d, key = k === 75
      if (!d || d.state !== 'configured') { if (this.cfg && key) { this.make(); return this.put(b, key) } this.ack(); if (this.cfg) this.fresh(); return }
      if (this.need && !key) { this.ack(); return this.fresh() }
      this.put(b, key)
    }
  }
  put(b, key) { this.need = false; try { this.d.decode(new EncodedVideoChunk({ type: key ? 'key' : 'delta', timestamp: performance.now() * 1000 | 0, data: b.subarray(1) })) } catch { this.d = null; this.ack(); this.fresh() } }
}
const Mini = new Cast($('#mini'), { small: true, live: () => paint(), note: () => 0 })
let miniT = 0
function mini(want) { clearTimeout(miniT); if (want && !Mini.s) miniT = setTimeout(() => Mini.open(), 60); if (!want && Mini.s) Mini.close() }

const S = $('#screen'), P = $('#pic'), note = (...k) => $('#note').replaceChildren(...k)
let ctl = true, tipT = 0
const Big = new Cast(P, {
  size: () => fit(), live: v => { P.style.visibility = v ? '' : 'hidden'; if (v) note() },
  note: w => note(w === 'off' ? 'The laptop\u2019s screen is off. Move the mouse here to wake it.' : w === 'offline' ? 'The connection is gone. The picture comes back by itself.' : w === 'stopped' ? el('span', {}, 'Somebody at the laptop ended this.', el('br'), el('button', { class: 'line', style: 'margin-top:16px', onclick: () => Big.open() }, 'Show the screen again')) : el('button', { class: 'line', onclick: () => Big.open() }, 'Show the screen again'))
})
function fit() { const w = S.clientWidth, h = S.clientHeight, k = Math.min(w / P.width, h / P.height); P.style.width = Math.round(P.width * k) + 'px'; P.style.height = Math.round(P.height * k) + 'px'; P.style.clipPath = `inset(0 0 ${Math.ceil(k)}px)` }   // (the last line of the picture is green: the chip fills up to 1088)
addEventListener('resize', () => view === 'screen' && fit())
enter.screen = () => { note('Getting the picture'); P.style.visibility = 'hidden'; Big.open(); P.focus(); bar() }
// no picture for some seconds: say so, the last one stays
setInterval(() => { if (view !== 'screen' || !Big.live) return $('#note').classList.remove('stall'); const s = Math.round((performance.now() - Big.at) / 1000), on = s >= 3; if (on) note('No answer from the laptop for ' + s + ' seconds. It goes on by itself.'); else if ($('#note').classList.contains('stall')) note(); $('#note').classList.toggle('stall', on) }, 1000)
leave.screen = () => { letGo(); Big.close(); full(false) }
document.addEventListener('visibilitychange', () => { if (view === 'screen') document.hidden ? (letGo(), Big.close()) : Big.open() })
on('status', s => { if (view === 'screen') $('#lag').textContent = s.state === 'online' && s.ms ? s.ms + ' ms' : '' })

// the bar at the top goes away while one works
function bar() { S.classList.remove('quiet'); clearTimeout(tipT); tipT = setTimeout(() => { if (!$('#tools').matches(':hover') && $('#menu').style.display !== 'block') S.classList.add('quiet'); else bar() }, 2600) }
S.addEventListener('pointermove', e => { if (e.clientY - S.getBoundingClientRect().top < 14) bar() })

// pointer, buttons, wheel, fingers
const down = new Set(), fingers = new Map(); let wx = 0, wy = 0, last = null, pend = 0
const at = e => { const r = P.getBoundingClientRect(), q = v => Math.max(0, Math.min(65535, Math.round(v * 65535))); return [q((e.clientX - r.left) / r.width), q((e.clientY - r.top) / r.height)] }
const place = e => { const [x, y] = at(e); Big.send(3, 0, x, 0); Big.send(3, 1, y, 1) }
const flush = () => { clearTimeout(pend); pend = 0; if (last && ctl) { const e = last; last = null; sentAt = performance.now(); place(e) } }
let sentAt = 0
const BTN = [0x110, 0x112, 0x111, 0x113, 0x114]
// (the raw event comes as soon as the mouse reports, not with the next picture of this screen; at most one message in 7 ms)
P.addEventListener('onpointerrawupdate' in window ? 'pointerrawupdate' : 'pointermove', e => {
  if (!ctl) return; if (e.pointerType === 'touch') { const s = fingers.get(e.pointerId); if (s != null) { const [x, y] = at(e); Big.send(0x45, s, x << 16 | y) } return }
  last = e; const w = 7 - (performance.now() - sentAt); if (w <= 0) flush(); else if (!pend) pend = setTimeout(flush, w)
})
P.addEventListener('pointerdown', e => {
  P.focus(); e.preventDefault(); if (!ctl) return; try { P.setPointerCapture(e.pointerId) } catch { }
  if (e.pointerType === 'touch') { let s = 0; while ([...fingers.values()].includes(s)) s++; if (s > 9) return; fingers.set(e.pointerId, s); const [x, y] = at(e); return Big.send(0x45, s, x << 16 | y) }
})
const lift = e => { const s = fingers.get(e.pointerId); if (s != null) { fingers.delete(e.pointerId); Big.send(0x45, s, -1) } }
P.addEventListener('pointerup', lift); P.addEventListener('pointercancel', lift)
P.addEventListener('mousedown', e => { if (!ctl || e.sourceCapabilities?.firesTouchEvents) return; last = null; place(e); const b = BTN[e.button]; if (b) { down.add(b); Big.send(1, b, 1) } e.preventDefault(); P.focus() })
addEventListener('mouseup', e => { const b = BTN[e.button]; if (down.delete(b)) { if (view === 'screen' && e.target === P) { last = null; place(e) } Big.send(1, b, 0) } })
P.addEventListener('wheel', e => {
  e.preventDefault(); if (!ctl) return; const m = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? 400 : 1.2, y = Math.round(-e.deltaY * m), x = Math.round(e.deltaX * m)
  if (y) { Big.send(2, 11, y, 0); wy += y; const n = Math.trunc(wy / 120); if (n) { wy -= n * 120; Big.send(2, 8, n, 0) } Big.send(2, 11, 0, 1) }
  if (x) { Big.send(2, 12, x, 0); wx += x; const n = Math.trunc(wx / 120); if (n) { wx -= n * 120; Big.send(2, 6, n, 0) } Big.send(2, 12, 0, 1) }
}, { passive: false })

// keyboard: the place of the key counts, the laptop's own layout makes the letter
const KEY = {}
'Escape Digit1 Digit2 Digit3 Digit4 Digit5 Digit6 Digit7 Digit8 Digit9 Digit0 Minus Equal Backspace Tab KeyQ KeyW KeyE KeyR KeyT KeyY KeyU KeyI KeyO KeyP BracketLeft BracketRight Enter ControlLeft KeyA KeyS KeyD KeyF KeyG KeyH KeyJ KeyK KeyL Semicolon Quote Backquote ShiftLeft Backslash KeyZ KeyX KeyC KeyV KeyB KeyN KeyM Comma Period Slash ShiftRight NumpadMultiply AltLeft Space CapsLock F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 NumLock ScrollLock Numpad7 Numpad8 Numpad9 NumpadSubtract Numpad4 Numpad5 Numpad6 NumpadAdd Numpad1 Numpad2 Numpad3 Numpad0 NumpadDecimal'.split(' ').forEach((k, i) => KEY[k] = i + 1)
Object.assign(KEY, { IntlBackslash: 86, F11: 87, F12: 88, NumpadEnter: 96, ControlRight: 97, NumpadDivide: 98, PrintScreen: 99, AltRight: 100, Home: 102, ArrowUp: 103, PageUp: 104, ArrowLeft: 105, ArrowRight: 106, End: 107, ArrowDown: 108, PageDown: 109, Insert: 110, Delete: 111, AudioVolumeMute: 113, AudioVolumeDown: 114, AudioVolumeUp: 115, Pause: 119, MetaLeft: 125, MetaRight: 126, ContextMenu: 127, MediaTrackNext: 163, MediaPlayPause: 164, MediaTrackPrevious: 165, IntlRo: 89, IntlYen: 124 })
const press = (c, v) => { if (v) down.add(c); else down.delete(c); Big.send(1, c, v) }
const letGo = () => { for (const c of down) Big.send(1, c, 0); down.clear(); for (const s of fingers.values()) Big.send(0x45, s, -1); fingers.clear() }
const chord = (...c) => { letGo(); c.forEach(x => press(x, 1)); setTimeout(() => c.reverse().forEach(x => press(x, 0)), 60); P.focus() }
addEventListener('keydown', e => {
  if (view !== 'screen' || $('#menu').style.display === 'block' || $('#ask').style.display === 'grid' || $('#tools').contains(document.activeElement)) return
  if (e.code === 'F11') { e.preventDefault(); return e.repeat || full() }
  if (!ctl) return; const c = KEY[e.code]; if (!c) return; e.preventDefault(); if (e.repeat) { if (down.has(c)) Big.send(1, c, 2) } else press(c, 1)
}, true)
addEventListener('keyup', e => { const c = KEY[e.code]; if (c && down.has(c)) { e.preventDefault(); press(c, 0) } }, true)
addEventListener('blur', letGo)

function full(v = !B.classList.contains('full')) {
  if (v === B.classList.contains('full')) return
  B.classList.toggle('full', v); window.bongoFull?.(v)
  if (v) document.documentElement.requestFullscreen?.().then(() => navigator.keyboard?.lock?.()).catch(() => 0); else if (document.fullscreenElement) document.exitFullscreen().catch(() => 0)
  $('[data-t=full] span').textContent = v ? 'Leave full screen' : 'Full screen'; setTimeout(fit, 60); setTimeout(fit, 400); P.focus()
}
document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement) full(false); fit() })
const setS = async s => { try { st.settings = await ask('set', { s }) } catch (e) { toast(e.message) } }
const tools = {
  back: () => go('home'), full: () => full(),
  keys: b => menu(b, [{ i: 'windows-logo', t: 'Start', k: 'Win', go: () => chord(125) }, { i: 'cards', t: 'Next window', k: 'Alt+Tab', go: () => chord(56, 15) }, { i: 'x', t: 'Close window', k: 'Alt+F4', go: () => chord(56, 62) }, { i: 'desktop', t: 'Show the desktop', k: 'Win+D', go: () => chord(125, 32) }, { i: 'camera', t: 'Take a screenshot', k: 'Print', go: () => chord(99) }, { i: 'keyboard', t: 'Escape', k: 'Esc', go: () => chord(1) }]),
  look: b => { const s = st.settings, t = (v, x) => v ? x + ' \u2713' : x; menu(b, [
    ...[[60, 'Very smooth'], [30, 'Smooth'], [15, 'Light on the network']].map(([n, x]) => ({ t: t(s.fps === n, x), k: n + ' a second', go: () => { Big.send(0x41, 0, n); setS({ fps: n }) } })), '-',
    ...[[0, 'Every detail'], [720, 'Smaller picture']].map(([n, x]) => ({ t: t(s.height === n, x), k: n ? n + ' lines' : 'as it is', go: () => { Big.send(0x42, 0, n); setS({ height: n }) } })), '-',
    ...[[20, 'Sharp'], [24, 'Balanced'], [31, 'Slow Wi-Fi']].map(([n, x]) => ({ t: t(s.quality === n, x), go: () => { Big.send(0x43, 0, n); setS({ quality: n }) } }))]) },
  view: b => { letGo(); ctl = !ctl; b.classList.toggle('off', !ctl); b.querySelector('span').textContent = ctl ? 'Control' : 'Only looking'; P.classList.toggle('view', !ctl) }
}
$('#tools').onclick = e => { const b = e.target.closest('button'); if (b) { tools[b.dataset.t](b); bar(); if (b.dataset.t === 'view') P.focus() } }
