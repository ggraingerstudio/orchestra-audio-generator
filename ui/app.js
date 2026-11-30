// The editor. It talks to the engine only through window.orchestra (plugin spec 7): every edit is
// an engine call, and every 'session_changed' event reloads the session, so edits made here and
// edits made by an agent through the same engine always show the same state. Playback mirrors the
// renderer's maths (core/render.py mixdown) in Web Audio, so what you hear is what Render writes.
const O = window.orchestra
const call = (method, params) => O.engine.call(method, params)
const $ = (s) => document.querySelector(s)
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])
const fmt = (t) => { t = Math.max(0, t); const m = Math.floor(t / 60), s = t - m * 60; return m + ':' + (s < 10 ? '0' : '') + s.toFixed(2) }
const dbf = (d) => (d > 0 ? '+' : '') + d.toFixed(1) + ' dB'
const lin = (d) => 10 ** (d / 20)
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim()
const LANE_TINTS = ['--accent', '--lilac', '--chalk', '--pink', '--peach', '--lightgreen']
const LANE_H = 30

let S = null // the session, as the engine holds it
let F = { cues: {}, music: null, video: null } // which takes are rendered, and where
const bufs = new Map() // project-relative path -> AudioBuffer
const loading = new Set()
let sel = null
const solo = new Set() // cue solo and lane solo are listening aids, not saved
const laneSolo = new Set()
let pps = 10
let canUndo = false, canRedo = false
const jobs = new Map() // job id -> what it is, for the progress bar
let previewWhenReady = null
let analysis = null // detected cuts and motion peaks (state/analysis.json)
let proposal = null // the last suggestion: { lanes, cues, problems }
let sources = { libraries: [], connected: {}, licences: [] }
let found = null // the last search in the sound panel: { cue, q, results, errors }
const player = new Audio() // previews of search results

// ---------------- audio graph ----------------
const ctx = new (window.AudioContext || window.webkitAudioContext)()
const master = ctx.createGain()
const limiter = ctx.createDynamicsCompressor() // stands in for the render's alimiter (ceiling 0.84 is about -1.5 dB)
limiter.threshold.value = -1.5; limiter.knee.value = 0; limiter.ratio.value = 20; limiter.attack.value = 0.003; limiter.release.value = 0.08
master.connect(limiter).connect(ctx.destination)
const fxBus = ctx.createGain(); fxBus.connect(master)
const musicBus = ctx.createGain(); musicBus.connect(master)
const laneGain = {}
let active = []

const laneOf = (id) => S.lanes.find((l) => l.id === id)
const laneTint = (id) => css(LANE_TINTS[Math.max(0, S.lanes.findIndex((l) => l.id === id)) % LANE_TINTS.length])
const cueOf = (id) => S.cues.find((c) => c.id === id)
const pathOf = (c, take = c.take) => F.cues[c.id]?.[take] || null
const bufOf = (c, take = c.take) => bufs.get(pathOf(c, take))
const musicGainDb = () => (S.music ? (S.music.baseDb || 0) + (S.music.gainDb || 0) : -Infinity)

function applyBus() {
  for (const l of S.lanes) {
    if (!laneGain[l.id]) { laneGain[l.id] = ctx.createGain(); laneGain[l.id].connect(fxBus) }
    const audible = laneSolo.size ? laneSolo.has(l.id) : !l.mute
    laneGain[l.id].gain.value = audible ? lin(l.gainDb || 0) : 0
  }
  musicBus.gain.value = S.music && !laneSolo.size && !solo.size ? lin(musicGainDb()) : 0
  fxBus.gain.value = lin(S.fx?.gainDb || 0)
  master.gain.value = lin((S.master.baseDb || 0) + (S.master.gainDb || 0))
}

function audible(c) {
  if (c.mute) return false
  return solo.size ? solo.has(c.id) : true
}

function scheduleCue(c, baseT, fromT, now) {
  const buf = bufOf(c)
  if (!buf) return null
  const t0 = c.t + (c.shift || 0), dur = buf.duration * (c.len ?? 1)
  if (t0 + dur <= fromT) return null
  const src = ctx.createBufferSource(); src.buffer = buf
  const g = ctx.createGain(); src.connect(g).connect(laneGain[c.lane])
  const A = baseT + t0, gv = lin(c.baseDb + (c.gainDb || 0)), fi = c.fadeIn || 0, fo = Math.min(c.fadeOut || 0, dur)
  g.gain.setValueAtTime(fi > 0 ? 0 : gv, Math.max(0, A))
  if (fi > 0) g.gain.linearRampToValueAtTime(gv, A + fi)
  if (fo > 0) { g.gain.setValueAtTime(gv, A + dur - fo); g.gain.linearRampToValueAtTime(0, A + dur) }
  const skip = Math.max(0, fromT - t0)
  src.start(Math.max(now, A), skip, dur - skip)
  return src
}

function stopAll() { for (const s of active) { try { s.stop() } catch { /* already stopped */ } } active = [] }

// ---------------- clock: the video when there is one, the audio clock when not ----------------
const vid = $('#vid')
let hasVideo = false
const clock = { playing: false, pos: 0, ctx0: 0 }
const latency = () => (ctx.outputLatency || 0) + (ctx.baseLatency || 0)
const now = () => (hasVideo ? vid.currentTime : clock.playing ? clock.pos + ctx.currentTime - clock.ctx0 : clock.pos)
const isPlaying = () => (hasVideo ? !vid.paused : clock.playing)
let base = 0

function startAt(t) {
  stopAll()
  // sound for time t is scheduled to be heard when the picture shows t
  base = ctx.currentTime - (hasVideo ? latency() : 0) - t
  const n = ctx.currentTime + 0.03, from = n - base
  if (musicBuf() && from < musicBuf().duration) {
    const s = ctx.createBufferSource(); s.buffer = musicBuf(); s.connect(musicBus); s.start(n, Math.max(0, from)); active.push(s)
  }
  for (const c of S.cues) { if (audible(c)) { const s = scheduleCue(c, base, from, n); if (s) active.push(s) } }
}
const musicBuf = () => (F.music ? bufs.get(F.music) : null)

async function play() {
  await ctx.resume()
  if (hasVideo) { if (vid.ended) vid.currentTime = 0; vid.play().catch(() => toast('Press play again to start the sound.')); return }
  if (clock.pos >= S.duration) clock.pos = 0
  clock.ctx0 = ctx.currentTime; clock.playing = true; startAt(clock.pos); playLabel()
}
function pause() {
  if (hasVideo) { vid.pause(); return }
  clock.pos = now(); clock.playing = false; stopAll(); playLabel()
}
const toggle = () => (isPlaying() ? pause() : play())
function seek(t) {
  t = Math.max(0, Math.min(S.duration - 0.01, t))
  if (hasVideo) { vid.currentTime = t; return }
  clock.pos = t; clock.ctx0 = ctx.currentTime
  if (clock.playing) startAt(t)
}
const playLabel = () => { $('#play').textContent = isPlaying() ? 'Pause' : 'Play' }

vid.addEventListener('play', async () => { await ctx.resume(); startAt(vid.currentTime); playLabel() })
vid.addEventListener('pause', () => { stopAll(); playLabel() })
vid.addEventListener('seeked', () => { if (!vid.paused) startAt(vid.currentTime) })
vid.addEventListener('ended', () => { stopAll(); playLabel() })
vid.addEventListener('click', toggle)
$('#play').addEventListener('click', toggle)

function previewCue(id) {
  if (isPlaying()) pause()
  stopAll(); ctx.resume()
  const c = cueOf(id), n = ctx.currentTime + 0.03
  const s = scheduleCue(c, n - (c.t + (c.shift || 0)), -1, n)
  if (s) active.push(s)
  else toast('That take is still rendering.')
}

function tick() {
  if (S) {
    const t = now()
    $('#time').textContent = fmt(t) + ' / ' + fmt(S.duration)
    const ph = $('#ph'); if (ph) ph.style.left = t * pps + 'px'
    if (isPlaying()) {
      if (hasVideo && Math.abs(ctx.currentTime - base - latency() - t) > 0.12 && !vid.seeking) startAt(t)
      if (!hasVideo && t >= S.duration) { pause(); clock.pos = 0 }
      if ($('#follow').checked) { const sc = $('#scroller'), x = t * pps; if (x < sc.scrollLeft + 40 || x > sc.scrollLeft + sc.clientWidth - 80) sc.scrollLeft = x - 120 }
    }
  }
  requestAnimationFrame(tick)
}

// ---------------- loading audio ----------------
let redrawTimer
const redrawSoon = () => { clearTimeout(redrawTimer); redrawTimer = setTimeout(() => { drawTimeline(); renderInspector(); status() }, 80) }

async function load(path) {
  if (!path || bufs.has(path) || loading.has(path)) return
  loading.add(path)
  try {
    const ab = await (await fetch(O.fileUrl(path))).arrayBuffer()
    bufs.set(path, await ctx.decodeAudioData(ab))
  } catch (e) {
    console.error('could not load', path, e)
  } finally {
    loading.delete(path)
  }
  redrawSoon()
  if (previewWhenReady) { const c = cueOf(previewWhenReady); if (c && bufOf(c)) { previewWhenReady = null; previewCue(c.id) } }
}

let preparing = false
async function ensureLoaded() {
  const want = S.cues.map((c) => pathOf(c)).filter(Boolean)
  if (F.music) want.push(F.music)
  // a few at a time, so the first sounds arrive quickly
  const queue = want.filter((p) => !bufs.has(p))
  const worker = async () => { while (queue.length) await load(queue.shift()) }
  Promise.all(Array.from({ length: 6 }, worker))
  const missing = S.cues.some((c) => !pathOf(c)) || (S.music && !F.music)
  if (missing && !preparing) {
    preparing = true
    try { track((await call('takes.prepare')).job, 'Rendering sounds') } catch (e) { toast(e.message) }
  }
}

// ---------------- engine events ----------------
let refreshTimer
O.engine.on('session_changed', () => { clearTimeout(refreshTimer); refreshTimer = setTimeout(refresh, 40) })
O.engine.on('take_rendered', ({ cue, take, file }) => { (F.cues[cue] ||= {})[take] = file; load(file) })
O.engine.on('music_rendered', ({ file }) => { F.music = file; load(file) })
O.engine.on('analysis', (a) => { analysis = a; drawTimeline() })
O.engine.on('progress', ({ job, progress, message }) => {
  if (!jobs.has(job)) return
  $('#progress').hidden = false
  $('#progress i').style.width = Math.round(progress * 100) + '%'
  O.setStatus(`${jobs.get(job)} · ${message}`)
})
O.engine.on('job_done', ({ job, result, error, cancelled }) => {
  const what = jobs.get(job)
  if (!what) return
  jobs.delete(job)
  if (!jobs.size) { $('#progress').hidden = true; $('#progress i').style.width = '0'; O.setStatus('') }
  if (what === 'Rendering sounds') preparing = false
  if (what === 'Suggesting sounds') $('#sg-run').disabled = false
  if (error) return toast(`${what} failed: ${error.replace(/^\w+Error: /, '')}`)
  if (cancelled) return toast(`${what} stopped.`)
  if (what === 'Rendering the mix') { showOutputs(result.files); toast('Rendered. The files are below.') }
  if (what === 'Finding moments') toast(`Found ${result.cuts.length} cuts and ${result.peaks.length} motion peaks. They are marked on the ruler.`)
  if (what === 'Suggesting sounds') showProposal(result)
  if (what === 'Designing a sound') toast(`Redesigned as “${result.label}”. Undo brings the old sound back.`)
  if (what === 'Adding a library' || what === 'Rescanning a library') { loadSources(); toast(`${result.name}: ${result.count} sounds indexed${result.skipped ? `, ${result.skipped} files skipped` : ''}.`) }
  if (what === 'Fetching sounds') toast(`${result.takes} recorded take${result.takes === 1 ? '' : 's'} in. Undo brings the old sound back.`)
  if (what === 'Generating with ElevenLabs') toast(`Generated take ${result.take}, saved in the project.`)
  status()
})
function track(job, what) { jobs.set(job, what); $('#progress').hidden = false }

// ---------------- session ----------------
async function refresh() {
  const g = await call('session.get')
  S = g.session; canUndo = g.canUndo; canRedo = g.canRedo
  F = await call('takes.files')
  if (sel && !cueOf(sel)) sel = null
  $('#project').textContent = g.root.split(/[\\/]/).filter(Boolean).pop()
  $('#undo').disabled = !canUndo; $('#redo').disabled = !canRedo
  applyBus(); syncKnobs(); buildHeads(); drawTimeline(); renderInspector(); status()
  ensureLoaded()
  if (isPlaying()) startAt(now())
}

function status() {
  if (!S) return
  const ready = S.cues.filter((c) => bufOf(c)).length
  $('#status').textContent = ready < S.cues.length
    ? `Loading sounds: ${ready} of ${S.cues.length} ready.`
    : `${S.cues.length} sounds on ${S.lanes.length} lanes. Every change saves to the session as you make it.`
}

async function edit(method, params) {
  try { await call(method, params) } catch (e) { toast(e.message); refresh() }
}
const setCue = (id, patch) => edit('cue.set', { id, patch })
const patch = (ops) => edit('session.patch', { ops })

// ---------------- mixer knobs ----------------
const KNOBS = [['#k-music', 'music'], ['#k-fx', 'fx'], ['#k-master', 'master']]
function syncKnobs() {
  for (const [sel_, k] of KNOBS) {
    const el = $(sel_), out = el.nextElementSibling, v = S[k]?.gainDb ?? 0
    el.disabled = !S[k]; el.value = v; out.textContent = S[k] ? dbf(v) : 'none'
  }
}
for (const [sel_, k] of KNOBS) {
  const el = $(sel_)
  el.addEventListener('input', () => { S[k].gainDb = +el.value; el.nextElementSibling.textContent = dbf(+el.value); applyBus(); if (k === 'music') drawMusicWave() })
  el.addEventListener('change', () => patch([{ op: 'replace', path: `/${k}/gainDb`, value: +el.value }]))
}

// ---------------- timeline ----------------
let layout = {}
function packLanes() {
  layout = {}
  const rows = Object.fromEntries(S.lanes.map((l) => [l.id, []]))
  for (const c of [...S.cues].sort((a, b) => a.t - b.t)) {
    const b = bufOf(c), t0 = c.t + (c.shift || 0), d = (b ? b.duration : 0.4) * (c.len ?? 1)
    const r = rows[c.lane] || (rows[c.lane] = [])
    let i = r.findIndex((end) => end <= t0 + 0.005)
    if (i < 0) { i = r.length; r.push(0) }
    r[i] = t0 + d; layout[c.id] = { row: i, t0, d }
  }
  return rows
}
const laneHeight = (rows, id) => Math.max(1, rows[id].length) * LANE_H + 12

function buildHeads() {
  const rows = packLanes()
  let html = `<div class="head" style="height:52px"><span class="label">Lanes</span></div>`
  html += `<div class="head" style="height:56px"><div class="nm"><i class="sw" style="background:${css('--green')}"></i>Music</div><span class="label">${S.music ? 'Level: Music knob' : 'No music yet'}</span></div>`
  S.lanes.forEach((l, i) => {
    const v = l.gainDb || 0
    html += `<div class="head" data-lane="${esc(l.id)}" data-i="${i}" style="height:${laneHeight(rows, l.id)}px">
      <div class="nm"><i class="sw" style="background:${laneTint(l.id)}"></i>${esc(l.name)}</div>
      <div class="ctl"><input type="range" min="-24" max="12" step="0.5" value="${v}" aria-label="${esc(l.name)} level"><output>${v.toFixed(1)}</output>
      <button class="chip${laneSolo.has(l.id) ? ' on' : ''}" data-act="solo" title="Hear only this lane" aria-pressed="${laneSolo.has(l.id)}">S</button>
      <button class="chip${l.mute ? ' on' : ''}" data-act="mute" title="Mute this lane in the mix" aria-pressed="${!!l.mute}">M</button></div></div>`
  })
  const h = $('#heads'); h.innerHTML = html
  h.querySelectorAll('.head[data-lane]').forEach((el) => {
    const id = el.dataset.lane, i = +el.dataset.i, r = el.querySelector('input'), o = el.querySelector('output')
    r.addEventListener('input', () => { laneOf(id).gainDb = +r.value; o.textContent = (+r.value).toFixed(1); applyBus() })
    r.addEventListener('change', () => patch([{ op: 'add', path: `/lanes/${i}/gainDb`, value: +r.value }]))
    el.querySelector('[data-act=solo]').addEventListener('click', () => { laneSolo.has(id) ? laneSolo.delete(id) : laneSolo.add(id); applyBus(); buildHeads(); drawTimeline(); if (isPlaying()) startAt(now()) })
    el.querySelector('[data-act=mute]').addEventListener('click', () => patch([{ op: 'add', path: `/lanes/${i}/mute`, value: !laneOf(id).mute }]))
  })
}

function fitZoom() { const w = $('#scroller').clientWidth || 900; pps = Math.max(6, (w - 16) / S.duration) * +$('#zoom').value }

function drawTimeline() {
  if (!S) return
  const rows = packLanes(), W = Math.ceil(S.duration * pps) + 40, tr = $('#track')
  let html = `<div class="ruler" id="ruler" style="width:${W}px">`
  const step = pps < 14 ? 5 : pps < 40 ? 1 : 0.5, lab = pps < 14 ? 10 : pps < 40 ? 5 : 1
  for (let t = 0; t <= S.duration + 1e-3; t += step) {
    const big = Math.abs(t / lab - Math.round(t / lab)) < 1e-6
    html += `<i class="tick${big ? ' big' : ''}" style="left:${t * pps}px"></i>`
    if (big) html += `<span class="sec" style="left:${t * pps}px">${Math.round(t)}s</span>`
  }
  const marks = [...(S.markers || [])].sort((a, b) => a.t - b.t)
  marks.forEach((m, i) => {
    const next = (marks[i + 1] || { t: S.duration }).t, w = (next - m.t) * pps
    if (w > 34) html += `<span class="scene" style="left:${m.t * pps}px;max-width:${w - 4}px">${esc(m.label)}</span>`
  })
  if (analysis) {
    for (const t of analysis.cuts) html += `<i class="cut" style="left:${t * pps}px" title="Cut at ${t.toFixed(2)} s"></i>`
    for (const p of analysis.peaks) html += `<i class="peak" style="left:${p.t * pps}px;opacity:${(0.35 + 0.65 * p.strength).toFixed(2)}"></i>`
  }
  html += `</div><div class="lane" style="height:56px;width:${W}px">${S.music ? `<div class="musicblock" style="width:${S.duration * pps}px"><canvas id="mwave"></canvas></div>` : ''}</div>`
  for (const l of S.lanes) {
    const dim = (laneSolo.size && !laneSolo.has(l.id)) || l.mute
    html += `<div class="lane${dim ? ' dimmed' : ''}" style="height:${laneHeight(rows, l.id)}px;width:${W}px">`
    const tint = laneTint(l.id)
    for (const c of S.cues.filter((c) => c.lane === l.id)) {
      const L = layout[c.id], w = Math.max(5, L.d * pps)
      const cls = ['cue', sel === c.id && 'sel', (!audible(c)) && 'muted', !bufOf(c) && 'pending'].filter(Boolean).join(' ')
      html += `<div class="${cls}" data-id="${esc(c.id)}" title="${esc(c.label)} · ${L.t0.toFixed(2)} s" tabindex="0" role="button" aria-label="${esc(c.label)}"
        style="left:${L.t0 * pps}px;top:${6 + L.row * LANE_H}px;width:${w}px;height:${LANE_H - 4}px;border-color:${tint}88;background:${tint}22">
        <canvas></canvas>${w > 46 ? `<span>${esc(c.label)}</span>` : ''}</div>`
    }
    html += '</div>'
  }
  html += `<div class="playhead" id="ph" style="left:${now() * pps}px"></div>`
  tr.style.width = W + 'px'; tr.innerHTML = html
  tr.querySelectorAll('.cue').forEach((el) => { drawWave(el); bindCue(el) })
  drawMusicWave()
  $('#heads').querySelectorAll('.head[data-lane]').forEach((hd) => { hd.style.height = laneHeight(rows, hd.dataset.lane) + 'px' })
  $('#ruler').addEventListener('pointerdown', (e) => seek((e.clientX - $('#ruler').getBoundingClientRect().left) / pps))
}

function drawWave(el) {
  const c = cueOf(el.dataset.id), buf = bufOf(c), cv = el.querySelector('canvas')
  const dpr = Math.min(2, devicePixelRatio || 1)
  cv.width = Math.max(1, el.clientWidth * dpr); cv.height = el.clientHeight * dpr
  if (!buf) return
  const g = cv.getContext('2d'), d = buf.getChannelData(0), n = Math.floor(d.length * (c.len ?? 1)), bins = Math.max(1, Math.floor(cv.width / 2))
  const fi = (c.fadeIn || 0) * buf.sampleRate, fo = (c.fadeOut || 0) * buf.sampleRate
  let peak = 1e-9; for (let i = 0; i < n; i += 64) peak = Math.max(peak, Math.abs(d[i]))
  const gv = lin(c.gainDb || 0) / peak // the take's shape at its own scale, moved by the cue's gain
  g.fillStyle = laneTint(c.lane); g.globalAlpha = 0.75
  for (let b = 0; b < bins; b++) {
    const a = Math.floor(b * n / bins), z = Math.floor((b + 1) * n / bins); let m = 0
    for (let i = a; i < z; i += 4) { const v = Math.abs(d[i]); if (v > m) m = v }
    let env = 1; if (fi > 0) env *= Math.min(1, a / fi); if (fo > 0) env *= Math.min(1, (n - a) / fo)
    const hh = Math.min(1, m * env * gv) * (cv.height - 4)
    g.fillRect(b * 2, (cv.height - hh) / 2, 1.2 * dpr, Math.max(1, hh))
  }
}

function drawMusicWave() {
  const cv = $('#mwave'), mb = musicBuf(); if (!cv || !mb) return
  const dpr = Math.min(2, devicePixelRatio || 1)
  cv.width = cv.parentElement.clientWidth * dpr; cv.height = cv.parentElement.clientHeight * dpr
  const g = cv.getContext('2d'), d = mb.getChannelData(0), bins = Math.floor(cv.width / 2), gv = lin(S.music.gainDb || 0)
  g.fillStyle = css('--green'); g.globalAlpha = 0.55
  for (let b = 0; b < bins; b++) {
    const a = Math.floor(b * d.length / bins), z = Math.floor((b + 1) * d.length / bins); let m = 0
    for (let i = a; i < z; i += 16) { const v = Math.abs(d[i]); if (v > m) m = v }
    const hh = Math.min(1, m * gv) * (cv.height - 4); g.fillRect(b * 2, (cv.height - hh) / 2, dpr, Math.max(1, hh))
  }
}

function bindCue(el) {
  const id = el.dataset.id
  el.addEventListener('pointerdown', (e) => {
    e.preventDefault(); el.setPointerCapture(e.pointerId)
    const x0 = e.clientX, left0 = parseFloat(el.style.left); let moved = false
    const mv = (ev) => { const dx = ev.clientX - x0; if (Math.abs(dx) > 3) { moved = true; el.classList.add('dragging'); el.style.left = left0 + dx + 'px' } }
    const up = (ev) => {
      el.removeEventListener('pointermove', mv); el.removeEventListener('pointerup', up); el.classList.remove('dragging')
      if (!moved) return select(id)
      const c = cueOf(id), shift = Math.round(((c.shift || 0) + (ev.clientX - x0) / pps) * 100) / 100 // 10 ms steps
      select(id, true); setCue(id, { shift })
    }
    el.addEventListener('pointermove', mv); el.addEventListener('pointerup', up)
  })
  el.addEventListener('dblclick', () => previewCue(id))
  el.addEventListener('keydown', (e) => { if (e.key === 'Enter') select(id) })
}

function select(id, quiet) {
  sel = id
  document.querySelectorAll('.cue.sel').forEach((e) => e.classList.remove('sel'))
  document.querySelector(`.cue[data-id="${CSS.escape(id)}"]`)?.classList.add('sel')
  if (!quiet) renderInspector()
}

// ---------------- inspector ----------------
function renderInspector() {
  const box = $('#insp')
  if (!S) return
  if (!sel) {
    box.innerHTML = `<h2>Pick a sound</h2>
      <p>Every block on the timeline is one sound. Select one to change its level, fade it in or out, shorten it, move it, or try another take.</p>
      <p>Lane sliders move a whole group at once, and the knobs under the video set music, effects and master.</p>
      <p>When it sounds right, press Render for the final mix, the stems and the video with sound.</p>`
    return
  }
  const c = cueOf(sel), t0 = c.t + (c.shift || 0), lane = laneOf(c.lane)
  const recorded = c.generator?.type === 'sound'
  const takes = c.takes.map((t) => `<button class="chip${t.id === c.take ? ' on' : ''}" data-take="${esc(t.id)}" aria-pressed="${t.id === c.take}" title="${t.source ? esc(t.source.name) : pathOf(c, t.id) ? `Take ${t.id}` : `Take ${t.id} (renders when picked)`}">${esc(t.id)}</button>`).join('')
  const cur = c.takes.find((t) => t.id === c.take) || {}
  const hits = found && found.cue === c.id
    ? (found.results.length
      ? `<ul class="hits">${found.results.map((r, i) => `<li><input type="checkbox" data-h="${i}" aria-label="Use ${esc(r.name)}"><button class="chip" data-play="${i}" aria-label="Play ${esc(r.name)}">Play</button><span>${esc(r.name)}</span><span class="meta">${r.duration.toFixed(1)} s · ${esc(r.source === 'library' ? r.library_name : 'Freesound')} · ${esc(r.licence)}</span></li>`).join('')}</ul>
         <div class="btns"><button class="pill primary" id="i-use" disabled>Use as takes</button><span class="sg-note">Tick up to four; they become takes a to d.</span></div>`
      : '<p>No matches. Try other words, or add a library in Sources.</p>') + found.errors.map((e) => `<p>${esc(e)}</p>`).join('')
    : ''
  const params = Object.entries(c.generator?.params || {}).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(' · ')
  box.innerHTML = `<h2>${esc(c.label)}</h2>
    <div class="sub label">${esc(lane ? lane.name : c.lane)} · starts ${t0.toFixed(2)} s${c.shift ? ` (moved ${c.shift > 0 ? '+' : ''}${Math.round(c.shift * 1000)} ms)` : ''}</div>
    <div class="takes"><span class="label">Take</span>${takes}${recorded ? '' : '<button class="pill primary" id="i-regen" title="Render a new take of this sound (R)">New take</button>'}</div>
    ${!bufOf(c) ? '<p>This take is rendering.</p>' : ''}
    <div class="design"><label class="sg-brief"><span class="label">Describe the sound you want</span>
      <input id="i-ask" type="text" maxlength="1000" placeholder="Softer and glassier, like a drop in a bowl"></label>
      <button class="pill" id="i-design" title="Claude designs a new sound for this moment; Undo brings the old one back">Redesign</button>
      ${sources.connected.elevenlabs ? '<button class="pill" id="i-gen" title="Uses your ElevenLabs credits; the sound is saved in the project">Generate with ElevenLabs</button>' : ''}</div>
    <div class="find"><span class="label">Find a recorded sound</span>
      <form id="i-find"><input id="i-q" type="search" maxlength="200" placeholder="${sources.libraries.length || sources.connected.freesound ? 'whoosh air fast' : 'Add a library or Freesound in Sources first'}" value="${esc(found && found.cue === c.id ? found.q : '')}"><button class="pill" type="submit">Search</button></form>
      ${hits}</div>
    <label class="row"><span>Level</span><input type="range" id="i-gain" min="-30" max="12" step="0.5" value="${c.gainDb || 0}"><output>${dbf(c.gainDb || 0)}</output></label>
    <label class="row"><span>Fade in</span><input type="range" id="i-fi" min="0" max="1.5" step="0.01" value="${c.fadeIn || 0}"><output>${Math.round((c.fadeIn || 0) * 1000)} ms</output></label>
    <label class="row"><span>Fade out</span><input type="range" id="i-fo" min="0" max="2" step="0.01" value="${c.fadeOut || 0}"><output>${Math.round((c.fadeOut || 0) * 1000)} ms</output></label>
    <label class="row"><span>Length</span><input type="range" id="i-len" min="0.1" max="1" step="0.01" value="${c.len ?? 1}"><output>${Math.round((c.len ?? 1) * 100)}%</output></label>
    <div class="row"><span>Timing</span><div class="btns"><button class="chip" data-n="-0.05">−50</button><button class="chip" data-n="-0.01">−10</button><button class="chip" data-n="0.01">+10</button><button class="chip" data-n="0.05">+50</button></div><output>ms</output></div>
    <div class="btns"><button class="pill" id="i-hear">Hear it alone</button><button class="pill" id="i-go">Play from here</button>
      <button class="pill warn${c.mute ? ' on' : ''}" id="i-mute" aria-pressed="${!!c.mute}">${c.mute ? 'Muted' : 'Mute'}</button>
      <button class="pill${solo.has(sel) ? ' on' : ''}" id="i-solo" aria-pressed="${solo.has(sel)}">Solo</button>
      <button class="pill" id="i-reset">Reset</button><button class="pill" id="i-close">Done</button></div>
    <div class="recipe">${recorded
      ? `<span class="label">Recorded takes</span><ul>${c.takes.map((t) => `<li>${esc(t.id)}: ${esc(t.source.name)} · ${esc(t.licence || 'unknown')}${t.credit ? ' · ' + esc(t.credit) : ''}</li>`).join('')}</ul>`
      : c.generator?.type === 'synth'
      ? `<span class="label">Designed sound</span><details><summary class="mono">${c.generator.patch.layers.length} layer${c.generator.patch.layers.length === 1 ? '' : 's'}, ${c.generator.patch.dur} s</summary><code>${esc(JSON.stringify(c.generator.patch))}</code></details>`
      : `<span class="label">Recipe</span><code>${esc(c.generator?.recipe || 'file')}${params ? ' · ' + esc(params) : ''}</code>`}
      <span class="flag" title="Licences are flagged, not enforced">Licence: ${esc(recorded ? cur.licence || 'unknown' : c.licence || 'generated')}</span></div>`

  const bind = (q, key, out) => {
    const r = $(q)
    r.addEventListener('input', () => {
      c[key] = +r.value; r.nextElementSibling.textContent = out(+r.value)
      const el = document.querySelector(`.cue[data-id="${CSS.escape(sel)}"]`); if (el) drawWave(el)
    })
    r.addEventListener('change', () => setCue(c.id, { [key]: +r.value }))
  }
  bind('#i-gain', 'gainDb', dbf)
  bind('#i-fi', 'fadeIn', (v) => Math.round(v * 1000) + ' ms')
  bind('#i-fo', 'fadeOut', (v) => Math.round(v * 1000) + ' ms')
  bind('#i-len', 'len', (v) => Math.round(v * 100) + '%')
  box.querySelectorAll('[data-take]').forEach((b) => b.addEventListener('click', () => pickTake(c, b.dataset.take)))
  box.querySelectorAll('[data-n]').forEach((b) => b.addEventListener('click', () => setCue(c.id, { shift: Math.round(((c.shift || 0) + +b.dataset.n) * 1000) / 1000 })))
  if ($('#i-regen')) $('#i-regen').onclick = () => newTake(c.id)
  $('#i-find').addEventListener('submit', async (e) => {
    e.preventDefault()
    const q = $('#i-q').value.trim()
    if (!q) return
    try { found = { cue: c.id, q, ...(await call('sounds.search', { query: q, limit: 12 })) } } catch (err) { return toast(err.message) }
    renderInspector()
  })
  const ticks = () => [...document.querySelectorAll('#insp [data-h]')]
  ticks().forEach((b) => b.addEventListener('change', () => {
    const on = ticks().filter((x) => x.checked)
    if (on.length > 4) { b.checked = false; return toast('Up to four takes.') }
    $('#i-use').disabled = !on.length
  }))
  document.querySelectorAll('#insp [data-play]').forEach((b) => b.addEventListener('click', () => {
    const r = found.results[+b.dataset.play]
    player.src = r.source === 'library' ? O.libraryUrl(r.library, r.id) : r.preview
    player.play().catch(() => toast('Could not play that preview.'))
  }))
  if ($('#i-use')) $('#i-use').onclick = async () => {
    const picks = ticks().filter((x) => x.checked).map((x) => found.results[+x.dataset.h]).map((r) => ({ source: r.source, library: r.library, id: r.id, name: r.name }))
    previewWhenReady = c.id
    found = null
    try { track((await call('cue.use_sounds', { id: c.id, picks })).job, 'Fetching sounds') } catch (e) { toast(e.message) }
  }
  if ($('#i-gen')) $('#i-gen').onclick = async () => {
    const prompt = $('#i-ask').value.trim()
    if (!prompt) { toast('Describe the sound first.'); return $('#i-ask').focus() }
    previewWhenReady = c.id
    $('#i-gen').disabled = true
    try { track((await call('cue.generate', { id: c.id, prompt })).job, 'Generating with ElevenLabs') } catch (e) { $('#i-gen').disabled = false; toast(e.message) }
  }
  const design = async () => {
    const request = $('#i-ask').value.trim()
    if (!request) return $('#i-ask').focus()
    previewWhenReady = c.id
    $('#i-design').disabled = true
    try { track((await call('cue.design', { id: c.id, request })).job, 'Designing a sound') } catch (e) { $('#i-design').disabled = false; toast(e.message) }
  }
  $('#i-design').onclick = design
  $('#i-ask').addEventListener('keydown', (e) => { if (e.key === 'Enter') design() })
  $('#i-hear').onclick = () => previewCue(c.id)
  $('#i-go').onclick = () => { seek(t0 - 1.5); setTimeout(play, 60) }
  $('#i-mute').onclick = () => setCue(c.id, { mute: !c.mute })
  $('#i-solo').onclick = () => { solo.has(c.id) ? solo.delete(c.id) : solo.add(c.id); applyBus(); drawTimeline(); renderInspector(); if (isPlaying()) startAt(now()) }
  $('#i-reset').onclick = () => setCue(c.id, { gainDb: 0, fadeIn: 0, fadeOut: 0, len: 1, shift: 0, mute: false })
  $('#i-close').onclick = () => { sel = null; drawTimeline(); renderInspector() }
}

async function pickTake(c, take) {
  previewWhenReady = c.id
  await setCue(c.id, { take })
  if (!pathOf(c, take)) { try { track((await call('cue.render', { id: c.id, takes: [take] })).job, 'Rendering a take') } catch (e) { toast(e.message) } }
  else if (bufs.has(pathOf(c, take))) { previewWhenReady = null; previewCue(c.id) }
}

async function newTake(id) {
  previewWhenReady = id
  try { track((await call('cue.regenerate', { id })).job, 'Making a new take') } catch (e) { toast(e.message) }
}

// ---------------- render and outputs ----------------
$('#render').addEventListener('click', async () => {
  try { track((await call('render.mix')).job, 'Rendering the mix') } catch (e) { toast(e.message) }
})
function showOutputs(files) {
  const box = $('#outputs')
  box.hidden = false
  box.innerHTML = `<span class="label">Last render</span><ul>${files.map((f) => `<li><a href="${O.fileUrl(f)}" download>${esc(f.replace(/^out\//, ''))}</a></li>`).join('')}</ul>`
}

// ---------------- sources ----------------
async function loadSources() {
  try { sources = await call('sources.list') } catch (e) { return toast(e.message) }
  $('#src-licence').innerHTML = sources.licences.map((l) => `<option value="${esc(l)}">${esc(l === 'own' ? 'My own recordings' : l === 'royalty-free' ? 'Royalty-free (bought)' : l)}</option>`).join('')
  $('#src-libs').innerHTML = sources.libraries.length
    ? `<ul class="libs">${sources.libraries.map((l) => `<li><b>${esc(l.name)}</b><span class="label">${l.count} sounds · ${esc(l.licence)}</span><span class="mono">${esc(l.path)}</span>
        <button class="pill" data-rescan="${esc(l.id)}">Rescan</button><button class="pill" data-remove="${esc(l.id)}">Remove</button></li>`).join('')}</ul>`
    : '<p class="sg-note">No libraries yet. Add a folder of sound files below; they stay where they are.</p>'
  $('#src-libs').querySelectorAll('[data-rescan]').forEach((b) => b.addEventListener('click', async () => {
    try { track((await call('library.rescan', { id: b.dataset.rescan })).job, 'Rescanning a library') } catch (e) { toast(e.message) }
  }))
  $('#src-libs').querySelectorAll('[data-remove]').forEach((b) => b.addEventListener('click', async () => {
    if (!(await O.requestApproval({ title: 'Remove this library?', body: 'Its files stay on disk. Sounds already used as takes stop playing until it is added again.' }))) return
    try { await call('library.remove', { id: b.dataset.remove }); loadSources() } catch (e) { toast(e.message) }
  }))
  for (const [s, el] of [['freesound', '#fs-state'], ['elevenlabs', '#el-state']]) {
    $(el).innerHTML = sources.connected[s] ? '<span class="ok">· connected</span>' : '· not connected'
  }
  if (sel) renderInspector()
}
$('#open-sources').addEventListener('click', () => { $('#sources').hidden = false; $('#src-path').focus() })
$('#src-close').addEventListener('click', () => { $('#sources').hidden = true })
$('#src-add').addEventListener('submit', async (e) => {
  e.preventDefault()
  try {
    track((await call('library.add', { path: $('#src-path').value.trim(), name: $('#src-name').value.trim() || null, licence: $('#src-licence').value })).job, 'Adding a library')
    $('#src-path').value = ''; $('#src-name').value = ''
  } catch (err) { toast(err.message) }
})
for (const [s, input, btn] of [['freesound', '#fs-key', '#fs-save'], ['elevenlabs', '#el-key', '#el-save']]) {
  $(btn).addEventListener('click', async () => {
    try {
      sources.connected = (await call('sources.set_key', { source: s, key: $(input).value.trim() })).connected
      $(input).value = ''
      toast(sources.connected[s] ? 'Connected.' : 'Key removed.')
      loadSources()
    } catch (e) { toast(e.message) }
  })
}

// ---------------- moments and suggestions ----------------
$('#find').addEventListener('click', async () => {
  try { track((await call('analyze.video')).job, 'Finding moments') } catch (e) { toast(e.message) }
})
$('#open-suggest').addEventListener('click', () => { $('#suggest').hidden = false; $('#sg-brief').focus() })
$('#sg-close').addEventListener('click', () => { $('#suggest').hidden = true })
$('#sg-run').addEventListener('click', async () => {
  $('#sg-run').disabled = true
  $('#sg-results').innerHTML = '<p class="sg-note">Claude is watching. This usually takes a minute or two; the bar at the top shows where it is.</p>'
  try { track((await call('cues.suggest', { brief: $('#sg-brief').value })).job, 'Suggesting sounds') } catch (e) { $('#sg-run').disabled = false; $('#sg-results').innerHTML = ''; toast(e.message) }
})

function showProposal(r) {
  proposal = r
  const laneName = (id) => (laneOf(id) || r.lanes.find((l) => l.id === id) || { name: id }).name
  const rows = r.cues.map((c, i) => `<tr><td><input type="checkbox" data-i="${i}" checked aria-label="Add ${esc(c.label)}"></td>
    <td class="mono">${fmt(c.t)}</td><td>${esc(laneName(c.lane))}</td><td>${esc(c.label)}</td><td class="mono">${esc(c.generator.type === 'synth' ? 'designed' : c.generator.recipe.split('.').pop())}</td></tr>`).join('')
  const problems = r.problems.length ? `<span class="label">Left out</span><ul class="sg-problems">${r.problems.map((p) => `<li>${esc(p)}</li>`).join('')}</ul>` : ''
  $('#sg-results').innerHTML = r.cues.length
    ? `<div class="sg-wrap"><table class="sg-list"><thead><tr><th></th><th>Time</th><th>Lane</th><th>Sound</th><th>Recipe</th></tr></thead><tbody>${rows}</tbody></table></div>
       <div class="btns"><button class="pill primary" id="sg-add"></button><button class="pill" id="sg-all">Select all</button><button class="pill" id="sg-none">Select none</button></div>${problems}`
    : `<p class="sg-note">No sounds proposed for these moments. Try a fuller brief.</p>${problems}`
  if (!r.cues.length) return
  const boxes = () => [...document.querySelectorAll('#sg-results input[type=checkbox]')]
  const count = () => { const n = boxes().filter((b) => b.checked).length; $('#sg-add').textContent = `Add ${n} sound${n === 1 ? '' : 's'}`; $('#sg-add').disabled = !n }
  boxes().forEach((b) => b.addEventListener('change', count))
  $('#sg-all').onclick = () => { boxes().forEach((b) => { b.checked = true }); count() }
  $('#sg-none').onclick = () => { boxes().forEach((b) => { b.checked = false }); count() }
  $('#sg-add').onclick = () => addProposal(boxes().filter((b) => b.checked).map((b) => proposal.cues[+b.dataset.i]))
  count()
}

async function addProposal(cues) {
  const lanes = proposal.lanes.filter((l) => !laneOf(l.id) && cues.some((c) => c.lane === l.id))
  // one patch, so one undo takes every added sound back out
  await patch([...lanes.map((l) => ({ op: 'add', path: '/lanes/-', value: l })), ...cues.map((c) => ({ op: 'add', path: '/cues/-', value: c }))])
  $('#sg-results').innerHTML = ''
  $('#suggest').hidden = true
  toast(`Added ${cues.length} sounds. They render now; Undo takes them all back.`)
}

// ---------------- the rest ----------------
$('#undo').addEventListener('click', () => edit('session.undo'))
$('#redo').addEventListener('click', () => edit('session.redo'))
$('#zoom').addEventListener('input', () => { const sc = $('#scroller'), mid = (sc.scrollLeft + sc.clientWidth / 2) / pps; fitZoom(); drawTimeline(); sc.scrollLeft = mid * pps - sc.clientWidth / 2 })
new ResizeObserver(() => { if (S) { fitZoom(); drawTimeline() } }).observe($('#scroller'))

document.addEventListener('keydown', (e) => {
  if (e.target.matches('input, textarea, select')) return
  const mod = e.metaKey || e.ctrlKey, k = e.key.toLowerCase()
  if (e.code === 'Space' && !e.target.matches('button')) { e.preventDefault(); toggle() }
  else if (mod && k === 'z' && !e.shiftKey) { e.preventDefault(); if (canUndo) edit('session.undo') }
  else if (mod && (k === 'y' || (k === 'z' && e.shiftKey))) { e.preventDefault(); if (canRedo) edit('session.redo') }
  else if (k === 'r' && sel && !mod) newTake(sel)
  else if (e.key === 'Escape' && sel) { sel = null; drawTimeline(); renderInspector() }
})

let toastTimer
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2800) }

async function start() {
  try {
    await refresh()
  } catch (e) {
    $('#status').textContent = e.code === -32002 ? 'No session is open. Start the engine with a project folder.' : `Could not open the session: ${e.message}`
    return
  }
  if (F.video) { hasVideo = true; vid.src = O.fileUrl(F.video); vid.hidden = false } else { $('#novideo').hidden = false }
  $('#find').disabled = $('#open-suggest').disabled = !hasVideo
  loadSources()
  // what an earlier session found and asked for, if anything
  try { const st = await call('state.get'); analysis = st.analysis; if (st.brief) $('#sg-brief').value = st.brief } catch (e) { console.warn(e) }
  fitZoom(); drawTimeline()
  $('#play').disabled = false; $('#render').disabled = false
  requestAnimationFrame(tick)
}
start()
