// settings.js - what the user may decide
'use strict'
let known = null, ais = []
const sw = (t, s, v, go) => el('div', { class: 'opt' }, el('div', {}, t, s && el('small', {}, s)), el('button', { class: 'sw', role: 'switch', 'aria-checked': !!v + '', 'aria-label': t, onclick: async e => { const b = e.currentTarget, n = b.getAttribute('aria-checked') !== 'true'; b.setAttribute('aria-checked', n + ''); try { await go(n) } catch (x) { b.setAttribute('aria-checked', !n + ''); toast(x.message) } } }))
const opt = (t, s, ...k) => el('div', { class: 'opt' }, el('div', {}, t, s && el('small', {}, s)), ...k)
const save = s => ask('set', { s }).then(r => { st.settings = r })
const pickOne = (v, list, go) => el('div', { class: 'pickone' }, list.map(([k, t]) => el('button', { class: k === v ? 'here' : null, 'aria-pressed': k === v, onclick: e => { for (const b of e.currentTarget.parentNode.children) b.classList.toggle('here', b === e.currentTarget); tryIt(go(k)) } }, t)))
enter.set = async () => { known = null; draw(); try { ais = await ask('ai') || [] } catch { ais = [] } if (view === 'set') draw(); if (st.status.state === 'online') { try { known = await lap({ m: 'computers' }) } catch { } if (view === 'set') draw() } }
on('state', () => view === 'set' && draw())
function draw() {
  const s = st.settings, l = st.laptops.find(x => x.id === s.current), n = l?.name || 'the laptop', y = $('#set').scrollTop, m = st.mcp
  const cfg = JSON.stringify({ mcpServers: { bongo: { command: m.command, args: m.args } } }, null, 2)
  $('#setIn').replaceChildren(
    el('h2', {}, 'Working together'),
    sw('One clipboard', 'What you copy here can be pasted on the laptop, and the other way round.', s.clip, v => save({ clip: v })),
    ...(st.edgeCan ? [sw('One mouse and keyboard', 'Push the pointer over the edge of this screen and it goes on over there. Pull it back the same way.', s.edgeOn, v => save({ edgeOn: v }).then(draw)), s.edgeOn ? opt('Where does ' + n + ' stand?', null, pickOne(s.edge, [['left', 'Left'], ['right', 'Right'], ['top', 'Above'], ['bottom', 'Below']], k => save({ edge: k }))) : ''] : []),
    sw('Open this computer\u2019s files on the laptop', 'They appear there under Files. The laptop can read and copy them, not change them.', s.shareFiles, v => save({ shareFiles: v })),
    el('h2', {}, 'This program'),
    sw('Start with the computer', 'Then the laptop is connected before you need it.', st.startup, v => ask('startup', { yes: v }).then(() => { st.startup = v })),
    sw('Stay connected when the window is closed', 'Bongo Link waits beside the clock.', s.tray, v => save({ tray: v })),
    ...(l && info?.mcp ? [el('h2', { id: 'ai' }, 'Connect your AI'),
      el('p', { class: 'about' }, 'Your own AI can work on ' + n + ' for you: see the screen, use programs and files, and change Bongo OS itself. ' + n + ' asks you the first time, shows when an AI works, and has a Stop button.'),
      ...ais.map(a => opt(a.name, a.on ? 'Connected. ' + a.name + ' finds the laptop under the name bongo.' : 'It is on this computer.', el('button', { class: 'line' + (a.on ? ' red' : ''), onclick: () => tryIt(ask('ai.set', { path: a.id, yes: !a.on })).then(async r => { if (r === undefined) return; ais = await ask('ai') || []; draw(); toast(a.on ? a.name + ' is disconnected' : 'Done. Close ' + a.name + ' completely and start it again.') }) }, a.on ? 'Disconnect' : 'Connect'))),
      opt(ais.length ? 'Another program' : 'A program with MCP', 'Codex, VS Code, LM Studio and others: add an MCP server with this command.', el('button', { class: 'line', onclick: () => navigator.clipboard.writeText(cfg).then(() => toast('Copied')) }, 'Copy')), el('pre', {}, cfg),
      opt('Claude or ChatGPT on the web and on the phone', 'Switch it on at the laptop: Settings, Your AI. It says there how to go on.')] : []),
    ...(l ? [el('h2', {}, n),
      opt('Install an update from a file', 'A .bup file. The laptop checks its signature before it takes anything from it.', el('button', { class: 'line', onclick: update }, 'Choose the file')),
      ...(known || []).map(c => { const me = c.key === st.key; return opt(c.name + (me ? ' (this computer)' : ''), 'May connect to it' + (c.since ? ', since ' + new Date(c.since).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) : ''), me ? '' : el('button', { class: 'line red', onclick: async () => { if (await question('Take the permission of ' + c.name + ' back?', 'It cannot connect to the laptop any more.', { yes: 'Take it back', red: true })) { await tryIt(lap({ m: 'forget', key: c.key })); enter.set() } } }, 'Remove')) }),
      opt('Forget ' + n, 'This computer cannot connect to it any more until you allow it there again.', el('button', { class: 'line red', onclick: async () => { if (await question('Forget ' + n + '?', '', { yes: 'Forget it', red: true })) { const r = await tryIt(ask('forget', { laptop: l.id })); if (r) { st = r; go('home'); fire('state', st) } } } }, 'Forget'))] : []),
    el('h2', {}, 'About'), opt('Bongo Link ' + st.version, '\u00a9 2026 Tayb Hassan Shizan. Uses Go, xterm.js, Inter and Phosphor icons under their free licences.'))
  $('#set').scrollTop = y
}
function update() {
  const f = el('input', { type: 'file', accept: '.bup' }); f.onchange = async () => {
    const x = f.files[0]; if (!x) return; toast('Sending the update'); const r = await fetch('/put?path=' + encodeURIComponent('D:/Downloads/' + x.name), { method: 'POST', body: x }); if (!r.ok) return toast(await r.text())
    const at = (await r.text()).trim(), a = await tryIt(ask('update', { path: at.split('/').pop() })); if (a != null) question('The laptop answered', a.slice(-600) || 'Installed.', { yes: 'Good', no: 'Close' })
  }; f.click()
}

dial()
