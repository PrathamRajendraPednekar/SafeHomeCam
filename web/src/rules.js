// Port of safehomecam/stability.py (GestureFilter) and safehomecam/events.py (EventEngine).
// Times are seconds on one monotonic clock.
export const LABELS_WITH_ACTION = ['Help', 'Call', 'Danger', 'ThumbsUp', 'ThumbsDown'];
export const UNKNOWN = 'Unknown';
const argmax = (values) => values.reduce((best, v, i) => (v > values[best] ? i : best), 0);

export class GestureFilter {
  static MAX_GAP = 1;
  constructor(labels, threshold = 0.8, frames = 5) {
    Object.assign(this, { labels, threshold, frames });
    this.last = null;
    this.reset();
  }
  reset() { this.window = []; this.label = this.confidence = this.since = null; }
  update(probabilities, now) {
    if (this.last !== null && now - this.last > GestureFilter.MAX_GAP) this.reset();
    this.last = now;
    if (!probabilities || !probabilities.every(Number.isFinite)) { this.reset(); return null; }
    this.window.push([...probabilities]);
    if (this.window.length > this.frames) this.window.shift();
    this.confidence = null;
    const top = argmax(probabilities);
    if (top !== this.label) { this.label = top; this.since = now; }
    if (this.window.length < this.frames || this.window.some((p) => argmax(p) !== top)) return null;
    const mean = this.window.reduce((sum, p) => sum + p[top], 0) / this.frames;
    if (mean < this.threshold || top >= this.labels.length) return null;
    this.confidence = Math.min(1, mean);
    return this.labels[top];
  }
}

export function combine(predictions, threshold) {
  if (!predictions.length) return [null, false];
  const sure = predictions.filter((p) => Math.max(...p) >= threshold);
  if (!sure.length) return [predictions.reduce((a, b) => (Math.max(...b) > Math.max(...a) ? b : a)), false];
  if (new Set(sure.map(argmax)).size > 1) return [null, true];
  return [sure[0].map((_, i) => sure.reduce((sum, p) => sum + p[i], 0) / sure.length), false];
}

// Port of detection.is_other_pose: a V sign or a pointing finger is none of the gestures.
export function isOtherPose(points) {
  const distance = (a, b) => Math.hypot(points[a][0] - points[b][0], points[a][1] - points[b][1]);
  const palm = Math.max(distance(0, 9), distance(5, 17), 1e-6);
  const finger = (knuckle) => [distance(0, knuckle + 3) / Math.max(distance(0, knuckle + 1), 1e-6),
    distance(knuckle, knuckle + 3) / palm];
  const [reach, length] = finger(5);
  return reach > 1.2 && length > 0.6 && [finger(13), finger(17)].every(([r, l]) => r < 1 && l < 0.5);
}

export class EventEngine {
  static GESTURE_GAP = 0.8;
  static MIN_FRAMES = 5;
  static CONFIRMATIONS = 2;
  static CONFIRM_WAIT = 3;
  static UNKNOWN_GAP = 2;
  constructor(owner, { notify = () => {}, record = () => {}, play = () => {} } = {},
    { hold = 3, cooldown = 5, faceMaxAge = 2 } = {}) {
    Object.assign(this, { owner, notify, record, play, hold, cooldown, faceMaxAge });
    this.armed = false;
    this.status = ''; this.statusUntil = 0;
    this.gesture = null;
    this.since = this.seen = this.onset = 0;
    this.frames = 0; this.fired = false;
    this.lastFired = {};
    this.results = [];
    this.resetUnknown();
  }
  // faces: {names, at} or null
  update(gesture, faces, now, confidence = null, onset = null) {
    this.confidence = confidence;
    this.frameOnset = onset ?? now;
    const last = this.results.at(-1);
    if (faces && (!last || faces.at > last.at)) {
      this.results.push(faces);
      if (this.results.length > EventEngine.CONFIRMATIONS) this.results.shift();
    }
    this.updateGesture(LABELS_WITH_ACTION.includes(gesture) ? gesture : null, now);
    this.updateUnknown(now);
  }
  interrupt() { this.gesture = null; this.results = []; this.unknownSince = null; }
  currentFaces(now) {
    const last = this.results.at(-1);
    return last && now - last.at >= 0 && now - last.at <= this.faceMaxAge ? last : null;
  }
  holdProgress(now) {
    return this.gesture === null || this.fired ? 0 : Math.min(1, (now - this.since) / this.hold);
  }
  setStatus(text, now, seconds = 5) { this.status = text; this.statusUntil = now + seconds; }

  updateGesture(gesture, now) {
    const lapsed = now - this.seen > EventEngine.GESTURE_GAP;
    if (gesture === null) { if (lapsed) this.gesture = null; return; }
    if (gesture !== this.gesture || lapsed) {
      this.gesture = gesture; this.since = now; this.onset = this.frameOnset;
      this.frames = 0; this.fired = false;
    }
    this.seen = now;
    this.frames += 1;
    if (this.fired || now - this.since < this.hold || this.frames < EventEngine.MIN_FRAMES) return;
    if (now - (this.lastFired[gesture] ?? -Infinity) < this.cooldown) {
      this.setStatus(`${gesture} (cooldown)`, now, 1);
      return;
    }
    if (gesture === 'ThumbsUp' || gesture === 'ThumbsDown') {
      const allowed = this.ownerConfirmed(now);
      if (allowed === null) { this.setStatus('Confirming owner...', now, 1); return; }
      this.switchMode(gesture, allowed, now);
    } else this.alert(gesture, now);
    this.fired = true;
    this.lastFired[gesture] = now;
  }
  ownerConfirmed(now) {
    if (!this.owner) return false;
    const onlyOwner = (names) => names.length === 1 && names[0] === this.owner;
    const during = this.results.filter((r) => r.at >= this.since).map((r) => r.names);
    const current = this.currentFaces(now);
    const newest = during.at(-1);
    if (current && newest && newest.length && !onlyOwner(newest)) return false;
    if (current && during.length === EventEngine.CONFIRMATIONS && during.every(onlyOwner)) return true;
    return now - this.since >= this.hold + EventEngine.CONFIRM_WAIT ? false : null;
  }
  log(type, now, onset, confidence) {
    this.record({ type, at: now, onset, confidence, armed: this.armed });
  }
  switchMode(gesture, allowed, now) {
    if (allowed) { this.armed = gesture === 'ThumbsUp'; this.resetUnknown(); }
    this.setStatus(allowed ? `SafeHouse Mode turned ${this.armed ? 'ON' : 'OFF'}` : 'Access Denied', now);
    const kind = gesture === 'ThumbsUp' ? 'ModeOn' : 'ModeOff';
    this.log(allowed ? kind : `${kind}Denied`, now, this.onset, this.confidence);
  }
  alert(gesture, now) {
    this.setStatus(`${gesture.toUpperCase()} triggered`, now);
    if (gesture === 'Help') {
      this.play();
      this.notify('sms', 'owner', 'HELP detected! Immediate assistance may be required.');
    } else if (gesture === 'Call') {
      this.notify('call', 'owner', 'Emergency call request received. Please check immediately.');
      this.notify('sms', 'owner', 'CALL gesture detected. Call initiated.');
    } else {
      this.play();
      this.notify('sms', 'owner', 'DANGER ALERT! Something unusual detected.');
      this.notify('sms', 'secondary', 'Possible threat detected by SafeHomeCam.');
      this.notify('call', 'owner', 'Danger alert triggered! Please check immediately.');
    }
    this.log(gesture, now, this.onset, this.confidence);
  }
  resetUnknown() {
    this.unknownSince = null; this.unknownSeen = -Infinity;
    this.unknownResults = new Set(); this.unknownAlerted = false;
  }
  updateUnknown(now) {
    const faces = this.currentFaces(now);
    if (!this.armed || !faces || !faces.names.includes(UNKNOWN)) return;
    const gone = now - this.unknownSeen;
    if (this.unknownAlerted && gone > Math.max(this.cooldown, EventEngine.UNKNOWN_GAP)) this.unknownAlerted = false;
    if (this.unknownSince === null || gone > EventEngine.UNKNOWN_GAP) {
      this.unknownSince = now; this.unknownResults = new Set(); this.unknownOnset = faces.at;
    }
    this.unknownSeen = now;
    if (this.unknownAlerted) return;
    this.unknownResults.add(faces.at);
    if (now - this.unknownSince < this.hold || this.unknownResults.size < 2) return;
    this.unknownAlerted = true;
    this.setStatus('UNKNOWN detected during SafeHouse Mode!', now, 6);
    this.play();
    this.notify('sms', 'owner', 'Unknown person detected during SafeHouse Mode.');
    this.notify('sms', 'secondary', 'Possible intrusion detected by SafeHomeCam.');
    this.notify('call', 'owner', 'Unknown person detected during SafeHouse Mode.');
    this.log('UnknownPerson', now, this.unknownOnset, null);
  }
}
