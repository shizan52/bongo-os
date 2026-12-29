/* Freedom - the overlay network beside a search: what Ahmia (a search engine for .onion sites, asked through Tor) knows about the
   same words. Only text and checked .onion addresses arrive here, nothing from those pages runs. A result opens in the Tor window.
   Folded to its small tab, the panel asks nothing and Tor is not even started. */
(() => {
  if (top !== self || window.freedomPanel) return
  window.freedomPanel = true
  const WIDTH = 320
  const words = () => {
    const p = new URLSearchParams(location.search), h = location.hostname
    if (h.includes('google.') && (p.get('tbm') || (p.get('udm') && p.get('udm') !== '14'))) return ''      // pictures, maps, AI mode: no room
    return (p.get(h.includes('yahoo') ? 'p' : h.includes('yandex') ? 'text' : h.includes('startpage') ? 'query' : 'q') || '').trim().slice(0, 300)
  }
  if (!words()) return
  chrome.storage.local.get(['show', 'folded'], s => { if (!(s.show && s.show.panel === false)) build(!!s.folded) })

  function build (folded) {
    const host = document.createElement('div')
    const root = host.attachShadow({ mode: 'closed' })
    root.innerHTML = `<style>
      :host { all: initial; }
      * { box-sizing: border-box; }
      aside { position: fixed; z-index: 2147483000; right: 0; top: 0; bottom: 0; width: ${WIDTH}px; display: flex; flex-direction: column; font: 13px/1.45 "Segoe UI", "Noto Sans", "Noto Sans Bengali", sans-serif; color: #f1edf9; background: #21173a; border-left: 1px solid #3d2e63; }
      header { display: flex; align-items: center; gap: 9px; padding: 13px 10px 11px 16px; font-size: 14px; font-weight: 600; }
      header span { flex: 1; }
      button { font: inherit; color: inherit; border: 0; background: none; cursor: pointer; border-radius: 7px; }
      header button { width: 30px; height: 30px; font-size: 17px; line-height: 1; color: #b9aed3; }
      header button:hover { background: #37285b; color: #fff; }
      #say { padding: 0 16px 10px; color: #b9aed3; }
      #bar { height: 4px; margin: 0 16px 12px; border-radius: 2px; background: #3d2e63; overflow: hidden; } #bar i { display: block; height: 100%; background: #b79bff; transition: width .4s; }
      ol { flex: 1; margin: 0; padding: 0 8px 12px; list-style: none; overflow-y: auto; scrollbar-width: thin; scrollbar-color: #56428a transparent; }
      li { padding: 9px 8px; border-radius: 9px; cursor: pointer; } li:hover, li:focus-visible { background: #2f2150; outline: 0; }
      b { display: block; color: #cdb8ff; font-weight: 600; overflow-wrap: anywhere; }
      small { display: block; font-size: 11.5px; color: #8fd0b0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      p { margin: 3px 0 0; color: #c9c0dc; overflow-wrap: anywhere; }
      footer { padding: 9px 16px 11px; border-top: 1px solid #3d2e63; font-size: 11.5px; color: #a093bf; }
      #tab { position: fixed; z-index: 2147483000; right: 0; top: 40%; padding: 14px 7px; writing-mode: vertical-rl; font: 600 12px "Segoe UI", "Noto Sans", sans-serif; color: #f1edf9; background: #3a2768; border-radius: 9px 0 0 9px; }
      #tab:hover { background: #4d3489; } [hidden] { display: none !important; }
    </style>
    <aside hidden><header><span>Overlay network</span><button id="new" title="Open the Tor window">+</button><button id="fold" title="Fold away">&rsaquo;</button></header>
      <div id="say" role="status"></div><div id="bar" hidden><i></i></div><ol></ol>
      <footer>From Ahmia, asked through Tor. Sites open in the Tor window.</footer></aside>
    <button id="tab" hidden title="Results from the overlay network (Tor)">Tor results</button>`
    const $ = s => root.querySelector(s)
    const say = t => { $('#say').textContent = t; $('#say').hidden = !t }
    let asked = '', port = null
    document.documentElement.append(host)

    function layout () {
      $('aside').hidden = folded; $('#tab').hidden = !folded
      document.documentElement.style.marginRight = folded ? '' : WIDTH + 'px'
    }
    function watch () {
      if (port) return
      port = chrome.runtime.connect({ name: 'tor-state' })
      port.onDisconnect.addListener(() => { port = null })
      port.onMessage.addListener(({ tor }) => {
        if (tor.state === 'starting') { $('#bar').hidden = false; $('#bar i').style.width = Math.max(3, tor.progress) + '%'; say('Connecting to Tor: ' + tor.progress + '%') }
        else if (tor.state === 'ready' && !$('#bar').hidden) { $('#bar').hidden = true; say('Searching the overlay network...') }
      })
    }
    function draw (r) {
      const ol = $('ol'); ol.textContent = ''; $('#bar').hidden = true
      if (r.error) return say('No answer from the overlay network: ' + r.error)
      say(r.items.length ? r.items.length + ' results for "' + asked + '"' : 'Nothing found for "' + asked + '".')
      for (const x of r.items) {
        const li = document.createElement('li'); li.tabIndex = 0; li.title = x.url
        const b = document.createElement('b'), s = document.createElement('small'), p = document.createElement('p')
        b.textContent = x.title || x.host; s.textContent = x.host + (x.seen ? '  -  seen ' + x.seen : ''); p.textContent = x.desc
        li.append(b, s); if (x.desc) li.append(p)
        const open = () => chrome.runtime.sendMessage({ do: 'tor', url: x.url })
        li.addEventListener('click', open); li.addEventListener('keydown', e => { if (e.key === 'Enter') open() })
        ol.append(li)
      }
    }
    function search () {
      const q = words()
      if (folded || !q || q === asked) return
      asked = q; $('ol').textContent = ''; say('Searching the overlay network...'); watch()
      chrome.runtime.sendMessage({ do: 'tor-search', q }, r => {
        if (q === asked) draw(chrome.runtime.lastError ? { error: chrome.runtime.lastError.message } : r)
      })
    }
    function fold (f) { folded = f; chrome.storage.local.set({ folded }); layout(); search() }
    $('#fold').addEventListener('click', () => fold(true))
    $('#tab').addEventListener('click', () => fold(false))
    $('#new').addEventListener('click', () => chrome.runtime.sendMessage({ do: 'tor' }))
    if (window.navigation) navigation.addEventListener('navigatesuccess', () => { if (words()) search() })
    layout(); search()
  }
})()
