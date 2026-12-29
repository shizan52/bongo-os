/* Freedom - the background part of the browser's own extension: talks to Bongo OS through "freedom-host" (a small program that
   runs as the browser's user and only understands a few words), makes the right-click entries, sends .onion addresses to the
   Tor window. The helper is started when something needs it and ends ten minutes after the last use. */
const HOST = 'bongo.freedom'
const LAZY = 10 * 60 * 1000
let host = null
let lastUse = 0
let camera = 0                                                         // when a page last missed the camera
let seq = 0
let tor = { state: 'off', progress: 0, error: '' }
const waiting = new Map()                                              // id of a question -> how to answer it
const watchers = new Set()                                             // pages that show Tor's progress

function connect () {
  if (host) return host
  host = chrome.runtime.connectNative(HOST)
  host.onMessage.addListener(m => {
    if (m.ev === 'tor') { tor = { state: m.state, progress: m.progress, error: m.error || '' }; for (const p of watchers) p.postMessage({ tor }) }
    const w = waiting.get(m.id)
    if (w) { waiting.delete(m.id); w(m) }
  })
  host.onDisconnect.addListener(() => {
    const e = chrome.runtime.lastError
    host = null; tor = { state: 'off', progress: 0, error: '' }
    for (const w of waiting.values()) w({ error: (e && e.message) || 'The helper stopped' })
    waiting.clear()
    for (const p of watchers) p.postMessage({ tor })
  })
  const tick = setInterval(() => {
    if (!host) clearInterval(tick)
    else if (!waiting.size && Date.now() - lastUse > LAZY) { clearInterval(tick); const h = host; host = null; tor = { state: 'off', progress: 0, error: '' }; h.disconnect() }
  }, 30000)
  return host
}

function ask (msg) {
  lastUse = Date.now()
  return new Promise(resolve => {
    const id = ++seq
    waiting.set(id, resolve)
    try { connect().postMessage({ ...msg, id }) } catch (e) { waiting.delete(id); resolve({ error: String(e.message || e) }) }
  })
}

/* a page's address for Bongo AI: only an ordinary web address, never one from a private window */
const webAddress = t => (t && !t.incognito && /^https?:\/\//.test(t.url || '') && t.url.length < 2000 ? t.url : '')

async function run (what, tab) {
  switch (what.do) {
    case 'desktop': case 'update': return ask({ cmd: what.do })
    case 'downloads': return ask({ cmd: 'show' })
    case 'ai': return ask({ cmd: 'ai', url: what.url || webAddress(tab) })
    case 'tor': return chrome.tabs.create({ url: 'tor.html' + (what.url ? '#' + encodeURIComponent(what.url) : '') })
    case 'tor-open': return ask({ cmd: 'tor', url: what.url || '' })
    case 'tor-search': return ask({ cmd: 'search', q: what.q })
    case 'camera':                                                     // the desktop offers to switch the camera on; not again and again
      if (Date.now() - camera < LAZY) return
      camera = Date.now(); return ask({ cmd: 'camera', url: webAddress(tab) })
  }
}

chrome.runtime.onMessage.addListener((m, sender, answer) => {
  if (sender.id !== chrome.runtime.id || !m || !m.do) return
  // a search page (a content script) may only ask for results and open one of them, any page may miss the camera; our own pages may ask everything
  const own = (sender.url || '').startsWith(chrome.runtime.getURL(''))
  if (!own && !['tor-search', 'tor', 'camera'].includes(m.do)) return
  const go = async () => run(m, m.tabId ? await chrome.tabs.get(m.tabId) : sender.tab)
  go().then(r => answer(r || {}), e => answer({ error: String(e.message || e) }))
  return true
})

chrome.runtime.onConnect.addListener(p => {
  if (p.name !== 'tor-state') return
  watchers.add(p); p.postMessage({ tor })
  p.onDisconnect.addListener(() => watchers.delete(p))
})

/* right-click */
chrome.runtime.onInstalled.addListener(d => {
  if (d.reason === 'install') chrome.storage.local.set({ folded: true })      /* a new browser asks Tor nothing before somebody opens the panel beside a search */
  chrome.contextMenus.removeAll(() => {
    const add = (id, title, contexts) => chrome.contextMenus.create({ id, title, contexts, documentUrlPatterns: ['http://*/*', 'https://*/*'] })
    add('ai', 'Ask Bongo AI about this page', ['page'])
    add('ai-link', 'Ask Bongo AI about this link', ['link'])
    add('tor-link', 'Open link in the Tor window', ['link'])
    add('tor-sel', 'Search "%s" in the Tor window', ['selection'])
  })
  /* a .onion address exists only inside Tor: this window never asks the internet for it, it goes to the Tor window */
  chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: [1, 2],
    addRules: [
      { id: 1, priority: 2, condition: { regexFilter: '^https?://[^/?#]*\\.onion(:[0-9]+)?([/?#].*)?$', resourceTypes: ['main_frame'] },
        action: { type: 'redirect', redirect: { regexSubstitution: chrome.runtime.getURL('tor.html') + '#\\0' } } },
      { id: 2, priority: 1, condition: { regexFilter: '^[a-z]+://[^/?#]*\\.onion(:[0-9]+)?([/?#].*)?$',
          resourceTypes: ['sub_frame', 'stylesheet', 'script', 'image', 'font', 'object', 'xmlhttprequest', 'ping', 'media', 'websocket', 'other'] },
        action: { type: 'block' } }
    ]
  })
})
chrome.contextMenus.onClicked.addListener((i, tab) => {
  if (i.menuItemId === 'ai') run({ do: 'ai' }, tab)
  else if (i.menuItemId === 'ai-link' && /^https?:/.test(i.linkUrl)) run({ do: 'ai', url: i.linkUrl.slice(0, 2000) })
  else if (i.menuItemId === 'tor-link' && /^https?:/.test(i.linkUrl)) run({ do: 'tor', url: i.linkUrl })
  else if (i.menuItemId === 'tor-sel') run({ do: 'tor', url: '?' + i.selectionText.trim().slice(0, 300) })
})

/* "tor words" in the address bar */
chrome.omnibox.setDefaultSuggestion({ description: 'Search <match>%s</match> or open it in the Tor window' })
chrome.omnibox.onInputEntered.addListener(text => {
  text = text.trim()
  if (text) run({ do: 'tor', url: /^https?:\/\/\S+$/i.test(text) ? text : /^[a-z0-9.-]+\.[a-z]{2,}(\/\S*)?$/i.test(text) ? 'http://' + text : '?' + text })
})
