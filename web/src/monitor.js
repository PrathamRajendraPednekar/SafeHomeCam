// The live loop: camera or test photo -> detector -> filter -> event rules -> masked picture.
import { EventEngine, GestureFilter, UNKNOWN } from './rules.js';
import { addEvent, addMessage } from './store.js';

const W = 640, H = 480, CYAN = '#34CCDE', AMBER = '#E9B04E', WHITE = '#E6EDF0', INK = '#0E1318';
let detectorPromise = null, module = null, run = 0, stream = null, clock = 0;

export const live = { state: 'off', message: '', source: null, mask: 'surroundings', view: 'Owner', sound: false, status: {} };
const listeners = new Set();
export const onLive = (fn) => listeners.add(fn);
const emit = (event = null) => listeners.forEach((fn) => fn(event));

const make = () => Object.assign(document.createElement('canvas'), { width: W, height: H });
const frame = make(), context = frame.getContext('2d', { willReadFrequently: true });
const coarse = Object.assign(document.createElement('canvas'), { width: 16, height: 12 });

function beep() {
  if (!live.sound) return;
  const audio = new AudioContext(), tone = audio.createOscillator(), gain = audio.createGain();
  tone.frequency.value = 880; gain.gain.value = 0.08;
  tone.connect(gain).connect(audio.destination);
  tone.start(); tone.stop(audio.currentTime + 0.6);
  tone.onended = () => audio.close();
}

export const newEngine = (kind, wall, extra = {}) => new EventEngine('Owner', {
  play: beep,
  notify: (channel, to, text) => addMessage(kind, channel, to, text),
  record: (e) => emit(addEvent(kind, {
    type: e.type, at: Date.now(), confidence: e.confidence, armed: e.armed,
    latency: wall ? wall(e) : null, confirm: (e.at - e.onset) * 1000, ...extra,
  })),
});
export const namesOf = (view) => ({ Owner: ['Owner'], Visitor: [UNKNOWN], Nobody: [] })[view];

function fit(source, sw, sh) { // the whole picture, centred
  const scale = Math.min(W / sw, H / sh), w = sw * scale, h = sh * scale;
  context.fillStyle = '#ebebeb'; context.fillRect(0, 0, W, H);
  context.drawImage(source, (W - w) / 2, (H - h) / 2, w, h);
}

function tag(ctx, text, x, y, color) {
  ctx.font = '500 14px Geist, sans-serif';
  const width = ctx.measureText(text).width + 14;
  x = Math.max(4, Math.min(x, W - width - 4)); y = Math.max(24, Math.min(y, H - 6));
  ctx.fillStyle = INK; ctx.fillRect(x, y - 20, width, 24);
  ctx.fillStyle = color; ctx.fillText(text, x + 7, y - 3);
}

function render(ctx, detection, label, engine, now) {
  const pad = ([x, y, w, h]) => [x - 20, y - 20, w + 40, h + 40];
  if (live.mask === 'off') ctx.drawImage(frame, 0, 0);
  else if (live.mask === 'landmarks') { ctx.fillStyle = INK; ctx.fillRect(0, 0, W, H); }
  else { // everything is hidden unless a hand was found in this very frame
    const small = coarse.getContext('2d');
    small.imageSmoothingQuality = 'high'; small.drawImage(frame, 0, 0, 16, 12);
    ctx.imageSmoothingQuality = 'high'; ctx.drawImage(coarse, 0, 0, W, H);
    for (const box of detection.boxes) {
      ctx.save(); ctx.beginPath(); ctx.rect(...pad(box)); ctx.clip(); ctx.drawImage(frame, 0, 0); ctx.restore();
    }
  }
  const color = label ? CYAN : AMBER;
  detection.landmarks.forEach((points, i) => {
    ctx.strokeStyle = color; ctx.lineWidth = 2;
    for (const [a, b] of module.BONES) { ctx.beginPath(); ctx.moveTo(...points[a]); ctx.lineTo(...points[b]); ctx.stroke(); }
    ctx.fillStyle = WHITE;
    for (const [x, y] of points) { ctx.beginPath(); ctx.arc(x, y, 3, 0, 7); ctx.fill(); }
    const [x, y, w, h] = pad(detection.boxes[i]);
    ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.strokeRect(x, y, w, h);
    tag(ctx, (label || 'Uncertain').replace('Thumbs', 'Thumbs '), x, y - 6, color);
    const progress = engine.holdProgress(now);
    if (progress) { ctx.fillStyle = color; ctx.fillRect(x, y + h - 2, w * progress, 5); }
  });
  if (engine.status && now < engine.statusUntil) tag(ctx, engine.status, 14, H - 12, WHITE);
}

async function detector() {
  detectorPromise ??= import('./detector.js').then((m) => { module = m; return m.createDetector(); });
  try { return await detectorPromise; } catch (error) { detectorPromise = null; throw error; }
}

export function stop(message = '') {
  run += 1;
  stream?.getTracks().forEach((track) => track.stop());
  stream = null;
  Object.assign(live, { state: 'off', source: null, status: {}, message });
  emit();
}

const cameraError = (error) => ({
  NotAllowedError: 'Camera permission was refused. Allow it in the browser, or use a test photo.',
  NotFoundError: 'No camera was found. Try a test photo instead.',
  NotReadableError: 'Another program is using the camera.',
})[error.name] ?? 'The detection model could not start in this browser.';

// source: 'camera' or the address of a photo
export async function start(source) {
  stop();
  const mine = run;
  Object.assign(live, { state: 'starting', source });
  emit();
  let draw;
  try {
    if (source === 'camera') {
      if (!navigator.mediaDevices?.getUserMedia) throw new DOMException('', 'NotFoundError');
      const opened = await navigator.mediaDevices.getUserMedia({ audio: false, video: { width: { ideal: W }, height: { ideal: H }, facingMode: 'user' } });
      if (mine !== run) { opened.getTracks().forEach((track) => track.stop()); return; }
      stream = opened;
      stream.getVideoTracks()[0].addEventListener('ended', () => { if (mine === run) stop('The camera was disconnected.'); });
      const video = Object.assign(document.createElement('video'), { srcObject: stream, muted: true, playsInline: true });
      await video.play();
      draw = () => fit(video, video.videoWidth, video.videoHeight);
    } else {
      const image = new Image();
      image.src = source;
      await image.decode();
      draw = () => fit(image, image.naturalWidth, image.naturalHeight);
    }
    const found = await detector();
    if (mine !== run) return;
    await loop(mine, found, draw, source);
  } catch (error) {
    if (mine !== run) return;
    console.error(error);
    stop(cameraError(error));
    live.state = 'error';
    emit();
  }
}

async function loop(mine, found, draw, source) {
  const filter = new GestureFilter(module.LABELS);
  let started = 0;
  const engine = newEngine('session', () => performance.now() - started, { source: source === 'camera' ? 'camera' : 'photo' });
  const times = [];
  let faces = null;
  live.state = 'active';
  emit();
  while (mine === run) {
    await new Promise(requestAnimationFrame);
    if (mine !== run) return;
    started = performance.now();
    const now = started / 1000;
    draw();
    clock = Math.max(clock + 1, Math.round(started));
    const detection = await found.detect(frame, clock);
    if (mine !== run) return;
    const label = filter.update(detection.probabilities, now);
    if (!faces || now - faces.at > 0.5) faces = { names: namesOf(live.view), at: now };
    engine.update(label, faces, now, filter.confidence, filter.since);
    if (detection.ambiguous) engine.setStatus('Conflicting gestures: show one hand', now, 1);
    const picture = document.querySelector('#picture');
    if (picture) render(picture.getContext('2d'), detection, label, engine, now);
    times.push(now);
    if (times.length > 30) times.shift();
    const span = times.at(-1) - times[0];
    live.status = {
      fps: span ? (times.length - 1) / span : null, latency: performance.now() - started, label,
      hands: detection.boxes.length, ambiguous: detection.ambiguous, armed: engine.armed, hold: engine.holdProgress(now),
      probabilities: detection.probabilities ? Object.fromEntries(module.LABELS.map((name, i) => [name, detection.probabilities[i]])) : {},
    };
  }
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden && live.source === 'camera') stop('The camera was switched off because this tab was hidden.');
});
