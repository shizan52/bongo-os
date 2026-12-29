/* the Tor window's start page: an address opens, words go to DuckDuckGo's own .onion (kp=-2: nothing left out) */
document.querySelector('#search').addEventListener('submit', e => {
  e.preventDefault()
  const t = document.querySelector('#q').value.trim()
  if (!t) return
  const address = /^[a-z][a-z0-9+.-]*:\/\/\S+$/i.test(t) || /^[^\s/]+\.[a-z][a-z0-9-]{1,}(:\d+)?([/?#]\S*)?$/i.test(t)
  location.href = address ? (/^[a-z][a-z0-9+.-]*:\/\//i.test(t) ? t : (/\.onion([:/?#]|$)/i.test(t) ? 'http://' : 'https://') + t)
    : 'https://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion/?kp=-2&q=' + encodeURIComponent(t)
})
