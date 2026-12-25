// Events live in this tab's memory only. Simulated history and this session never mix.
export const EVENT = {
  Help: ['Help', 'front_hand', 'alert', 'Open palm held. The owner would be asked to assist.'],
  Call: ['Call', 'call', 'alert', 'Call sign held. The owner would be phoned.'],
  Danger: ['Danger', 'warning', 'bad', 'Fist held. The owner and second contact would be told.'],
  ModeOn: ['SafeHouse on', 'shield', 'mode', 'The owner switched SafeHouse mode on.'],
  ModeOff: ['SafeHouse off', 'shield_moon', 'mode', 'The owner switched SafeHouse mode off.'],
  ModeOnDenied: ['Switch on refused', 'shield_lock', '', 'Thumbs up seen, but the owner was not confirmed as the only person in view.'],
  ModeOffDenied: ['Switch off refused', 'shield_lock', '', 'Thumbs down seen, but the owner was not confirmed as the only person in view.'],
  UnknownPerson: ['Unknown person', 'person_alert', 'bad', 'Someone not enrolled was in view while SafeHouse mode was on.'],
};
export const REVIEW = { unreviewed: 'Not reviewed', correct: 'Correct', false_alarm: 'False alarm' };
export const GESTURE = { ThumbsUp: 'Thumbs up', ThumbsDown: 'Thumbs down' };

const fresh = () => ({ events: [], messages: [] });
export const data = { demo: fresh(), session: fresh() };
let nextId = 1;

export function addEvent(kind, event) {
  const row = { id: nextId++, review: 'unreviewed', confidence: null, latency: null, confirm: null, armed: false, ...event };
  data[kind].events.unshift(row);
  return row;
}
export function addMessage(kind, channel, recipient, message, at = Date.now()) {
  data[kind].messages.unshift({ channel, recipient, message, at });
}

function random(seed) { // mulberry32: the same invented history on every visit
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function seedDemo(now = Date.now(), days = 14) {
  data.demo = fresh();
  const next = random(7), pick = (list) => list[Math.floor(next() * list.length)];
  const kinds = Object.entries({ Help: 5, Call: 5, Danger: 2, ModeOn: 7, ModeOff: 7, ModeOnDenied: 1, ModeOffDenied: 1, UnknownPerson: 3 })
    .flatMap(([kind, weight]) => Array(weight).fill(kind));
  const hours = [7, 8, 8, 9, 12, 13, 17, 18, 18, 19, 19, 20, 21, 22];
  const moments = [12, 47, 135, 260, 415].map((minutes) => now - minutes * 60000);
  for (let day = 1; day < days; day++) {
    const date = new Date(now - day * 86400000);
    const weekend = [0, 6].includes(date.getDay());
    for (let n = (weekend ? 5 : 2) + Math.floor(next() * 5); n > 0; n--)
      moments.push(date.setHours(pick(hours), Math.floor(next() * 60), Math.floor(next() * 60)));
  }
  for (const at of moments.sort((a, b) => a - b)) {
    const type = pick(kinds), latency = 40 + next() * 50, recent = now - at < 2 * 86400000;
    addEvent('demo', {
      type, at, latency, confirm: 3100 + next() * 500 + latency,
      confidence: type === 'UnknownPerson' ? null : 0.86 + next() * 0.135,
      armed: ['UnknownPerson', 'ModeOn', 'ModeOffDenied'].includes(type),
      review: recent && next() < 0.7 ? 'unreviewed' : pick([...Array(16).fill('correct'), 'false_alarm', 'false_alarm', 'unreviewed']),
    });
    if (type === 'Help') addMessage('demo', 'sms', 'owner', 'HELP detected! Immediate assistance may be required.', at);
    if (type === 'Call') addMessage('demo', 'call', 'owner', 'Emergency call request received. Please check immediately.', at);
    if (type === 'Danger') addMessage('demo', 'sms', 'secondary', 'Possible threat detected by SafeHomeCam.', at);
    if (type === 'UnknownPerson') addMessage('demo', 'sms', 'owner', 'Unknown person detected during SafeHouse Mode.', at);
  }
}

export function csv(events, simulated) {
  const rows = events.map((e) => [new Date(e.at).toISOString(), e.type, e.confidence?.toFixed(4) ?? '',
    e.latency?.toFixed(1) ?? '', e.confirm?.toFixed(1) ?? '', e.armed ? 'safehouse' : 'normal', e.review, simulated]);
  return [['occurred_at', 'event_type', 'confidence', 'latency_ms', 'confirmation_ms', 'mode', 'review', 'simulated'], ...rows]
    .map((row) => row.join(',')).join('\r\n');
}
