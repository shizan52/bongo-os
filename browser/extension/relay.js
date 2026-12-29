/* Freedom - passes "this page wants the camera, but there is none" (video.js) on to the background part */
document.addEventListener('freedom-no-camera', () => chrome.runtime.sendMessage({ do: 'camera' }).catch(() => {}), { once: true })
