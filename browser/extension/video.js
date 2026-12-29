/* Freedom - smooth video. This laptop's graphics chip decodes H.264, VP9 and (mostly) HEVC, but not AV1. YouTube and Facebook
   prefer AV1, which the processor then has to decode: 65 % of it for one 1080p60 video, with dropped frames and a loud fan.
   Runs in every page before its own scripts and answers "AV1: not supported" to the two questions video sites ask, so they send
   VP9 or H.264. A computer whose chip can decode AV1 keeps it: the browser itself is asked first. */
(() => {
  const AV1 = /\bav01\b|\bav1\b/i
  const MS = self.MediaSource
  const MC = self.MediaCapabilities && self.MediaCapabilities.prototype
  let hardware = false
  const real = MC && MC.decodingInfo
  if (real && navigator.mediaCapabilities) {
    try {
      real.call(navigator.mediaCapabilities, {
        type: 'media-source', video: { contentType: 'video/mp4; codecs="av01.0.09M.08"', width: 1920, height: 1080, bitrate: 5e6, framerate: 60 }
      }).then(r => { hardware = r.supported && r.powerEfficient }, () => {})
    } catch (e) {}
    MC.decodingInfo = function decodingInfo (c) {
      const p = real.apply(this, arguments)
      if (!(c && c.type === 'media-source' && c.video && AV1.test(c.video.contentType))) return p
      return p.then(r => hardware ? r : { configuration: r.configuration, supported: false, smooth: false, powerEfficient: false })
    }
  }
  if (MS && MS.isTypeSupported) {
    const ask = MS.isTypeSupported
    MS.isTypeSupported = function isTypeSupported (t) { return !hardware && AV1.test(t) ? false : ask.apply(this, arguments) }
  }
  /* A page wants the camera, but there is none: its driver is switched off in Bongo until somebody needs it. relay.js passes
     that on and the desktop offers to switch it on (the page still has to ask for its own permission afterwards). */
  const MD = self.MediaDevices && self.MediaDevices.prototype
  if (MD && MD.getUserMedia && self === self.top) {
    const get = MD.getUserMedia
    MD.getUserMedia = function getUserMedia (c) {
      const p = get.apply(this, arguments)
      if (c && c.video) p.catch(e => { if (e && e.name === 'NotFoundError') document.dispatchEvent(new CustomEvent('freedom-no-camera')) })
      return p
    }
  }
})()
