import icons from './icons.json';
import before from '../../docs/results/optimization.json';
import bench from '../../docs/results/benchmark.json';
import evaluation from '../../docs/results/evaluation-as-labelled.json';
import { hand } from './hand.js';
import { live, namesOf, newEngine, onLive, start, stop } from './monitor.js';
import { EVENT, GESTURE, REVIEW, csv, data, seedDemo } from './store.js';

const REPO = 'https://github.com/PrathamRajendraPednekar/SafeHomeCam';
const LABELS = ['Help', 'Call', 'Danger', 'ThumbsUp', 'ThumbsDown'];
const ICONS = { Help: 'front_hand', Call: 'call', Danger: 'warning', ThumbsUp: 'thumb_up', ThumbsDown: 'thumb_down' };
const MASKS = { surroundings: ['Hide surroundings', 'Only the hand is sharp. Everything else is blurred away.'],
  landmarks: ['Hand outline only', 'No video at all, just the detected hand points.'], off: ['Full video', 'Nothing is hidden.'] };
const PHOTOS = [['/samples/help.jpg', 'Open palm'], ['/samples/thumbs-up.jpg', 'Thumb up'],
  ['/samples/thumbs-down.jpg', 'Thumb down'], ['/samples/v-sign.jpg', 'V sign, not a gesture']];
const PAGES = [['Monitor', 'command', 'Command center', 'home'], ['Monitor', 'live', 'Live monitor', 'videocam'],
  ['Monitor', 'history', 'Event history', 'history'], ['Insight', 'analytics', 'Analytics', 'bar_chart'],
  ['Insight', 'performance', 'AI performance', 'speed'], ['System', 'settings', 'Privacy and settings', 'shield_lock'],
  ['System', 'guide', 'Guide and limits', 'help']];

const ui = { source: 'demo', tab: 'camera', days: 14, type: '', review: '', search: '', picked: null, played: null, plays: 0, engine: null, clock: 0 };
const $ = (selector) => document.querySelector(selector);
const esc = (text) => String(text).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const ms = (name) => `<svg class="ms" viewBox="0 -960 960 960" aria-hidden="true"><path d="${icons[name]}"/></svg>`;
const name = (gesture) => GESTURE[gesture] ?? gesture;
const pct = (value, digits = 0) => `${(value * 100).toFixed(digits)}%`;
const chip = (text, icon = '', kind = '', dot = '') => `<span class="chip ${kind}">${dot ? `<span class="dot ${dot}"></span>` : icon ? ms(icon) : ''}${esc(text)}</span>`;
const heading = (title, aside = '') => `<div class="ph"><b role="heading" aria-level="2">${esc(title)}</b><span>${esc(aside)}</span></div>`;
const panel = (body, tag = 'section') => `<${tag} class="panel">${body}</${tag}>`;
const note = (text) => `<p class="note">${text}</p>`;
const button = (act, text, icon = '', { value = '', kind = '', disabled = false } = {}) =>
  `<button class="btn ${kind}" data-act="${act}" data-value="${esc(value)}" ${disabled ? 'disabled' : ''}>${icon ? ms(icon) : ''}${esc(text)}</button>`;
const seg = (act, options, chosen, label) => `<div class="seg" role="group" aria-label="${label}">${options.map(([value, text]) =>
  `<button data-act="${act}" data-value="${value}" aria-pressed="${String(value) === String(chosen)}">${esc(text)}</button>`).join('')}</div>`;
const rows = (items) => `<div class="rows">${items.map(([icon, label, value, dot]) =>
  `<div class="row">${ms(icon)}<span class="k">${esc(label)}</span><span class="v">${esc(value)}${dot ? `<span class="dot ${dot}"></span>` : ''}</span></div>`).join('')}</div>`;
const bars = (items, top) => `<div style="--label:${Math.max(64, ...items.map(([l]) => l.length * 8.2))}px">${items.map(([label, share, text]) =>
  `<div class="bar ${label === top ? 'top' : ''}"><span class="n">${esc(label)}</span><span class="t"><i style="transform:scaleX(${Math.max(0, Math.min(1, share)).toFixed(3)})"></i></span><span class="p">${esc(text)}</span></div>`).join('')}</div>`;
const stats = (items) => `<div class="stats">${items.map(([label, value, foot, unit = '']) =>
  `<div class="stat"><div class="l">${esc(label)}</div>${value === null ? '<div class="num na">Unavailable</div>' : `<div class="num">${esc(value)}<small>${unit}</small></div>`}<div class="f">${esc(foot)}</div></div>`).join('')}</div>`;
const empty = (icon, title, text) => `<div class="empty">${ms(icon)}<b>${title}</b>${text}</div>`;
const median = (list) => { const s = [...list].sort((a, b) => a - b), m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null; };
const ago = (at) => { const s = (Date.now() - at) / 1000; return s >= 86400 ? `${Math.floor(s / 86400)} d ago` : s >= 3600 ? `${Math.floor(s / 3600)} h ago` : s >= 60 ? `${Math.floor(s / 60)} min ago` : 'just now'; };
const time = (at) => new Date(at).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });
const current = () => data[ui.source];
const isDemo = () => ui.source === 'demo';

const eventList = (events) => events.length ? events.map((e) => {
  const [label, icon, tone] = EVENT[e.type];
  return `<div class="ev ${tone}"><span class="ic">${ms(icon)}</span><div>${label}<small>${e.confidence === null ? '' : `${pct(e.confidence)} confidence, `}${REVIEW[e.review].toLowerCase()}</small></div><time>${ago(e.at)}</time></div>`;
}).join('') : empty('history', 'No events yet', 'Confirmed gestures and alerts will be listed here.');
const messageList = (messages) => messages.length ? messages.map((m) =>
  `<div class="ev"><span class="ic">${ms(m.channel === 'sms' ? 'sms' : 'call')}</span><div>${esc(m.message)}<small>${m.channel === 'sms' ? 'SMS' : 'Call'} to ${m.recipient === 'owner' ? 'owner' : 'second contact'} <span class="tag sim">Simulated, not sent</span></small></div><time>${ago(m.at)}</time></div>`).join('')
  : empty('notifications_off', 'No notifications', 'Simulated messages will be listed here.');

// ---- pages ----
const views = {
  command() {
    const { events, messages } = current(), now = Date.now(), begin = now - 23 * 3600000 - (now % 3600000);
    const recent = events.filter((e) => now - e.at < 86400000), hours = Array(24).fill(0);
    for (const e of recent) { const h = Math.floor((e.at - begin) / 3600000); if (h >= 0 && h < 24) hours[h] += 1; }
    const top = Math.max(1, ...hours), waiting = events.filter((e) => e.review === 'unreviewed').length;
    const wrong = events.filter((e) => e.review === 'false_alarm').length, confirm = median(events.filter((e) => e.confirm).map((e) => e.confirm));
    const armed = isDemo() ? ui.engine?.armed : live.status.armed;
    const counts = Object.entries(EVENT).map(([k, [label]]) => [label, events.filter((e) => e.type === k).length]).filter(([, n]) => n).sort((a, b) => b[1] - a[1]);
    const clock = (at) => new Date(at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
    return `<div class="grid g2">${panel(`<div class="state ${armed ? 'armed' : ''}"><div class="badge">${ms(armed ? 'shield' : 'home')}</div><div><h2>${armed ? 'SafeHouse mode is on' : isDemo() ? 'All quiet in the demo home' : 'Your session'}</h2>
      <p class="sub">${armed ? 'Anyone who is not enrolled will raise an alert.' : isDemo() ? 'SafeHouse mode is off. Everything shown here is simulated.' : 'Events that the model detected in this tab. They disappear when you close it.'}</p></div></div>
      ${heading('Activity, last 24 hours', `${recent.length} events`)}
      <div class="strip" role="img" aria-label="${recent.length} events in 24 hours">${hours.map((n, i) => `<i class="${n ? '' : 'z'}" style="height:${Math.max(4, (n / top) * 100)}%" title="${clock(begin + i * 3600000)}: ${n}"></i>`).join('')}</div>
      <div class="axis"><span>${clock(begin)}</span><span>${clock(begin + 12 * 3600000)}</span><span>Now</span></div>
      <div class="flow" style="margin-top:1rem"><a class="btn primary" href="#live">${ms('videocam')}Try a gesture</a><a class="btn" href="#history">${ms('check')}Review ${waiting} event${waiting === 1 ? '' : 's'}</a><a class="btn" href="#settings">${ms('shield_lock')}Privacy</a></div>`)}
      ${panel(heading('System health') + rows([
        ['videocam', 'Camera', live.source === 'camera' ? 'On' : 'Off', live.source === 'camera' ? 'live' : ''],
        ['neurology', 'Gesture model', live.state === 'active' ? 'TFLite, running here' : 'TFLite, loads on start', 'ok'],
        ['database', 'Event storage', 'Memory of this tab', 'ok'], ['blur_on', 'Video privacy', MASKS[live.mask][0], live.mask === 'off' ? 'warn' : 'ok'],
        ['notifications_off', 'External notifications', 'Disabled'], ['photo_camera', 'Saving images', 'Off', 'ok']])
        + note('Camera frames are processed on your device. Nothing is uploaded.'))}</div>
      ${stats([['Events, 24 h', recent.length, `${events.length} in the whole history`], ['Waiting for review', waiting, 'Reviews improve the statistics'],
        ['False alarms', wrong, `of ${events.length - waiting} reviewed events`],
        ['Time to confirm', confirm === null ? null : (confirm / 1000).toFixed(2), confirm === null ? 'No events yet' : `${isDemo() ? 'Simulated' : 'This session'}, median with 3 s hold`, 's'],
        ['Processing speed', bench.loop.fps_mean.toFixed(1), 'Desktop benchmark, simulated camera', 'fps']])}
      <div class="grid g3">${panel(heading('Recent events') + eventList(events.slice(0, 5)))}
      ${panel(heading('What was detected', 'Whole history') + (counts.length ? bars(counts.map(([l, n]) => [l, n / counts[0][1], String(n)]), counts[0][0]) : empty('bar_chart', 'Nothing to compare yet', 'Event types will appear here.')))}
      ${panel(heading('Notifications', 'None are sent') + messageList(messages.slice(0, 4)))}</div>`;
  },

  live() {
    const real = ui.tab !== 'simulate', running = live.state === 'active' || live.state === 'starting';
    const who = `<div class="f">Face check (simulated)${seg('view', [['Owner', 'Owner'], ['Visitor', 'Visitor'], ['Nobody', 'Nobody']], live.view, 'Who is in view, simulated')}</div>`;
    return `<div class="flow">${seg('tab', [['camera', 'My camera'], ['photos', 'Test photos'], ['simulate', 'Simulation']], ui.tab, 'Input')}</div>
    <div class="grid g2 start"><div class="col">${real ? stage() : simStage()}
      ${ui.tab === 'camera' ? `<div class="flow">${running ? button('stop', 'Stop camera', 'videocam_off', { kind: 'stop' }) : button('camera', 'Start camera', 'videocam', { kind: 'primary' })}</div>` : ''}
      ${ui.tab === 'photos' ? `<div class="shots">${PHOTOS.map(([src, text]) => `<button class="shot" data-act="photo" data-value="${src}" aria-pressed="${live.source === src}"><img src="${src}" alt="" width="160" height="120"><span>${text}</span></button>`).join('')}</div>
        <div class="flow"><label class="btn">${ms('image')}Use my own photo<input type="file" accept="image/*" data-act="file" hidden></label>${running ? button('stop', 'Stop', 'stop') : ''}</div>` : ''}
      ${ui.tab === 'simulate' ? `<div class="play">${LABELS.map((g) => button('play', name(g), ICONS[g], { value: g })).join('')}${button('play', 'Unknown person', 'person_alert')}</div>` : ''}
      <div class="flow" style="align-items:flex-end">${who}${real ? `<div class="f">Video privacy${seg('mask', Object.entries(MASKS).map(([k, [t]]) => [k, t]), live.mask, 'Video privacy')}</div>` : ''}</div>
      ${note({ camera: 'Video is processed in this browser tab and never uploaded. Hold one gesture for three seconds, about a metre away. The camera stops when you leave this page.',
        photos: 'These photos go through the same model as the camera, held still like a real gesture. The V sign should be ignored, because it is not one of the five gestures. Photos: Google MediaPipe, Apache 2.0.',
        simulate: 'Invented gestures and confidence values, played through the real event rules. No model or camera is used.' }[ui.tab])}</div>
      <div class="col"><div id="reading">${reading()}</div>${panel(heading('Recent events', real ? 'This session' : 'Simulated') + `<div id="latest">${eventList(data[real ? 'session' : 'demo'].events.slice(0, 4))}</div>`)}</div></div>`;
  },

  history() {
    const all = filtered(), picked = all.find((e) => e.id === ui.picked) ?? all[0];
    const options = (list, chosen, first) => `<option value="">${first}</option>${list.map(([v, t]) => `<option value="${v}" ${v === chosen ? 'selected' : ''}>${t}</option>`).join('')}`;
    return `<div class="flow" style="align-items:flex-end"><label class="f">Search<input type="search" data-act="search" placeholder="Type or review" value="${esc(ui.search)}"></label>
      <label class="f">Event<select data-act="type">${options(Object.entries(EVENT).map(([k, [l]]) => [k, l]), ui.type, 'All events')}</select></label>
      <label class="f">Review<select data-act="review">${options(Object.entries(REVIEW), ui.review, 'Any')}</select></label>
      ${button('export', `Export ${all.length} as CSV`, 'download', { disabled: !all.length })}</div>
      ${all.length ? `<div class="grid g2 start"><div class="table" tabindex="0" role="region" aria-label="Events"><table><thead><tr><th>Time</th><th>Event</th><th>Confidence</th><th>Latency</th><th>SafeHouse</th><th>Review</th></tr></thead><tbody>
      ${all.map((e) => `<tr data-act="pick" data-value="${e.id}" aria-selected="${e === picked}"><td><button>${time(e.at)}</button></td><td>${EVENT[e.type][0]}</td><td>${e.confidence === null ? '–' : pct(e.confidence)}</td><td>${e.latency === null ? '–' : `${e.latency.toFixed(0)} ms`}</td><td>${e.armed ? 'On' : 'Off'}</td><td><span class="tag ${{ correct: 'ok', false_alarm: 'bad' }[e.review] ?? ''}">${REVIEW[e.review]}</span></td></tr>`).join('')}</tbody></table></div>
      ${panel(heading(EVENT[picked.type][0], `Event ${picked.id}`) + note(EVENT[picked.type][3]) + rows([['schedule', 'When', time(picked.at)],
        ['neurology', 'Confidence', picked.confidence === null ? 'Not recorded' : pct(picked.confidence, 1)], ['timer', 'Processing latency', picked.latency === null ? 'Not recorded' : `${picked.latency.toFixed(0)} ms`],
        ['speed', 'First seen to confirmed', picked.confirm ? `${(picked.confirm / 1000).toFixed(2)} s` : 'Not recorded'], ['shield', 'SafeHouse mode', picked.armed ? 'On' : 'Off'], ['check', 'Review', REVIEW[picked.review]]])
        + `<div class="flow" style="margin-top:.8rem">${button('mark', 'Correct', 'check', { value: `${picked.id}:correct`, disabled: picked.review === 'correct' })}${button('mark', 'False alarm', 'close', { value: `${picked.id}:false_alarm`, disabled: picked.review === 'false_alarm' })}${button('remove', 'Delete', 'delete', { value: picked.id })}</div>`)}</div>`
      : panel(empty('history', 'No matching events', isDemo() ? 'Try fewer filters.' : 'Try fewer filters, or use the live monitor to record new events.'))}`;
  },

  analytics() {
    const midnight = new Date().setHours(0, 0, 0, 0), first = midnight - (ui.days - 1) * 86400000;
    const events = current().events.filter((e) => e.at >= first), days = Array.from({ length: ui.days }, () => ({ correct: 0, false_alarm: 0, unreviewed: 0 }));
    const hours = Array(24).fill(0), gestures = {};
    for (const e of events) {
      const day = days[Math.min(ui.days - 1, Math.round((new Date(e.at).setHours(0, 0, 0, 0) - first) / 86400000))];
      day[e.review] += 1; hours[new Date(e.at).getHours()] += 1; gestures[e.type] = (gestures[e.type] ?? 0) + 1;
    }
    const picker = seg('days', [[7, '7 days'], [14, '14 days']], ui.days, 'Period');
    if (!events.length) return picker + panel(empty('bar_chart', 'No events in this period', 'Try the live monitor, or switch to simulated data.'));
    const total = (d) => d.correct + d.false_alarm + d.unreviewed, peak = Math.max(1, ...days.map(total)), busy = Math.max(...hours);
    const ranked = Object.entries(gestures).sort((a, b) => b[1] - a[1]), wrong = events.filter((e) => e.review === 'false_alarm').length, waiting = events.filter((e) => e.review === 'unreviewed').length;
    const date = (i) => new Date(first + i * 86400000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
    return `${picker}${stats([['Events', events.length, `${(events.length / ui.days).toFixed(1)} per day`], ['Most common', EVENT[ranked[0][0]][0], `${pct(ranked[0][1] / events.length)} of all events`],
      ['Busiest hour', `${String(hours.indexOf(busy)).padStart(2, '0')}:00`, `${busy} events`], ['Marked false', wrong, `of ${events.length - waiting} reviewed`], ['Waiting for review', waiting, 'In this period']])}
      <div class="grid g2">${panel(heading('Events per day', isDemo() ? 'Simulated' : 'This session') + `<div class="cols" role="img" aria-label="Events per day">${days.map((d, i) => `<div title="${date(i)}: ${total(d)} events">${['correct', 'false_alarm', 'unreviewed'].filter((k) => d[k]).map((k) => `<i class="c-${k}" style="height:${(d[k] / peak) * 100}%"></i>`).join('')}</div>`).join('')}</div>
        <div class="axis"><span>${date(0)}</span><span>${date(ui.days >> 1)}</span><span>Today</span></div><div class="key" style="margin-top:.7rem">${Object.entries(REVIEW).map(([k, t]) => `<span><i class="c-${k}"></i>${t}</span>`).join('')}</div>`)}
      ${panel(heading('By type') + bars(ranked.map(([k, n]) => [EVENT[k][0], n / ranked[0][1], String(n)]), EVENT[ranked[0][0]][0]))}</div>
      ${panel(heading('Time of day', 'Local time') + `<div class="cols" style="height:130px" role="img" aria-label="Events by hour">${hours.map((n, h) => `<div title="${h}:00: ${n} events"><i class="c-correct" style="height:${(n / busy) * 100}%"></i></div>`).join('')}</div><div class="axis"><span>00:00</span><span>12:00</span><span>23:00</span></div>`)}`;
  },

  performance() {
    const { loop, stages_ms: stage } = bench, list = evaluation.thresholds, row = list.find((r) => r.threshold === evaluation.default_threshold);
    const versus = (items) => `<div class="versus">${items.map(([l, s, t, b]) => `<span>${l}</span><span class="t ${b ? 'b' : ''}"><i style="transform:scaleX(${s.toFixed(4)})"></i></span><span class="p">${t}</span>`).join('')}</div>`;
    const x = (t) => 44 + ((t - list[0].threshold) / (list.at(-1).threshold - list[0].threshold)) * 500, y = (v) => 190 - v * 170;
    const line = (key, color) => `<polyline fill="none" stroke="${color}" stroke-width="2" points="${list.map((r) => `${x(r.threshold)},${y(r.frame_level[key])}`).join(' ')}"/>${list.map((r) => `<circle cx="${x(r.threshold)}" cy="${y(r.frame_level[key])}" r="4" fill="${color}"><title>${pct(r.threshold)}: ${pct(r.frame_level[key], 1)}</title></circle>`).join('')}`;
    const s = live.status;
    return `<div class="grid g2">${panel(heading(`${(loop.fps_mean / before.before.fps).toFixed(1)} times faster than the original`, 'Frames per second, desktop') + versus([['Original', before.before.fps / 30, before.before.fps.toFixed(1)], ['Optimized', loop.fps_mean / 30, loop.fps_mean.toFixed(1), true]])
      + note(`Full bar is 30 fps, the simulated camera’s speed. The longest pause between frames fell from ${before.before.longest_gap_ms} to ${before.after.longest_gap_ms} ms, because face recognition moved to its own process.`))}
      ${panel(heading('Gesture model', 'Median per hand, lower is better') + versus([['Keras', 1, `${stage.model_keras.median.toFixed(1)} ms`], ['TFLite', stage.model_tflite.median / stage.model_keras.median, `${stage.model_tflite.median.toFixed(1)} ms`, true]])
      + note('Both chose the same gesture on all 1,150 images compared. This page runs the TFLite version.'))}</div>
      ${stats([['Time to confirm', (loop.confirmation_latency_ms.median / 1000).toFixed(2), 'Median of 4 events, with 3 s hold', 's'], ['Detection per frame', loop.latest_inference_median_ms.toFixed(0), `Median. 95% within ${loop.latest_inference_p95_ms.toFixed(0)} ms`, 'ms'],
        ['CPU', loop.cpu_percent_mean.toFixed(0), 'Average, whole computer', '%'], ['Peak memory', loop.ram_mb_peak.toFixed(0), 'Both processes', 'MB'], ['Hand finding', stage.hand_landmarks.median.toFixed(0), 'The slowest step per frame', 'ms']])}
      ${note(`Desktop benchmark: one ${loop.seconds} second run with a simulated camera, one laptop, CPU only. Your browser’s own speed is shown on the live monitor${s.fps ? `, now ${s.fps.toFixed(1)} fps` : ''}.`)}
      <div class="grid g2">${panel(heading('Choosing a confidence threshold', 'Training images, not real-world accuracy') + `<svg class="line" viewBox="0 0 560 222" role="img" aria-label="Recall and wrongly accepted poses by threshold">${[0, 0.5, 1].map((v) => `<line x1="44" x2="544" y1="${y(v)}" y2="${y(v)}" stroke="#1F292E"/><text x="36" y="${y(v) + 4}" text-anchor="end">${pct(v)}</text>`).join('')}
        <line x1="${x(0.8)}" x2="${x(0.8)}" y1="20" y2="190" stroke="#82929A" stroke-dasharray="3 4"/>${list.map((r) => `<text x="${x(r.threshold)}" y="212" text-anchor="middle">${pct(r.threshold)}</text>`).join('')}${line('recall', '#1FA9BD')}${line('other_acceptance_rate', '#D9604F')}</svg>
        <div class="key"><span><i class="c-correct"></i>Gestures recognised</span><span><i class="c-false_alarm"></i>Other poses wrongly accepted</span></div>`)}
      ${panel(heading('Replay of saved recordings', 'Not real-world accuracy') + rows([['check', 'Correct events', row.event_level.true_positives], ['close', 'Wrong events', row.event_level.false_positives], ['help', 'Missed events', row.event_level.missed], ['speed', 'Replay F1', row.event_level.f1.toFixed(2)], ['back_hand', 'Other poses accepted, per image', pct(row.frame_level.other_acceptance_rate, 1)]])
        + note('These images were used to train the model, so good scores are expected. Real-world accuracy has not been measured.'))}</div>
      ${panel(heading('Known limits') + limits())}`;
  },

  settings() {
    return `<div class="grid even start"><div class="col">${panel(heading('Camera and video') + rows([['memory', 'Video processing', 'In this browser tab', 'ok'], ['videocam', 'Camera starts by itself', 'Never', 'ok'], ['photo_camera', 'Saving images', 'Never', 'ok']])
      + `<div role="radiogroup" aria-label="Video privacy">${Object.entries(MASKS).map(([k, [t, d]]) => `<label class="radio"><input type="radio" name="mask" data-act="mask" value="${k}" ${k === live.mask ? 'checked' : ''}><span>${t}<small>${d}</small></span></label>`).join('')}</div>`
      + `<label class="radio"><input type="checkbox" data-act="sound" ${live.sound ? 'checked' : ''}><span>Play a short tone for alarms<small>Off by default.</small></span></label>`)}
      ${panel(heading('External notifications', 'Disabled') + note('Nothing can be sent. Messages that would be sent are listed here and marked as simulated.'))}</div>
      <div class="col">${panel(heading('What is stored', 'Memory of this tab') + rows([['history', 'Event type, time, confidence, latency', 'Until you close the tab'], ['sms', 'Text of simulated notifications', 'Until you close the tab'], ['person', 'Names and phone numbers', 'Never', 'ok'], ['videocam', 'Video and photos', 'Never', 'ok']]))}
      ${panel(heading('Your data') + note('Delete the events that were detected in this session, or rebuild the invented history.') + `<div class="flow">${button('clear', 'Delete session events', 'delete', { disabled: !data.session.events.length })}${button('reset', 'Reset simulated data', 'restart_alt')}</div>`)}
      ${panel(heading('How it is enforced') + note('The site’s security policy only lets this page contact its own server, which holds static files and has no code to receive video.'))}</div></div>`;
  },

  guide() {
    const gestures = [['Help', 'Open palm', 'Plays an alarm and adds a simulated SMS to the owner.'], ['Call', 'Thumb and little finger out', 'Adds a simulated call and SMS to the owner.'], ['Danger', 'Fist', 'Plays an alarm and alerts the owner and the second contact.'],
      ['ThumbsUp', 'Thumb up', 'Switches SafeHouse mode on. Only works for the owner, alone.'], ['ThumbsDown', 'Thumb down', 'Switches SafeHouse mode off, with the same condition.']];
    const where = [['Hand finding and gesture model', 'Yes, on your device', 'Yes'], ['3 second hold, cooldown, event rules', 'Yes', 'Yes'], ['Video privacy modes', 'Yes', 'Yes'], ['Face recognition of the owner', 'Simulated with a switch', 'Yes, for enrolled people'],
      ['Event history', 'Until the tab closes', 'Saved in local SQLite'], ['Photos of unknown people', 'No', 'Optional, off by default'], ['Alarm sounds', 'Short tone, optional', 'Yes'], ['SMS and calls', 'Simulated', 'Simulated']];
    return `<div class="grid g2 start">${panel(heading('Gestures', 'Hold each for 3 seconds') + gestures.map(([g, pose, text]) => `<div class="gesture">${hand(g)}<div><b>${name(g)}</b> <span class="tag">${pose}</span><p>${text}</p></div></div>`).join(''))}
      <div class="col">${panel(heading('What runs where') + `<table class="where"><thead><tr><th>Feature</th><th>This website</th><th>Python app</th></tr></thead><tbody>${where.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table>`
        + note(`The Python app needs a camera attached to the computer it runs on, a permanent connection and dlib, so it runs locally. <a href="${REPO}#installation">Installation steps</a>`))}
      ${panel(heading('Known limits') + limits())}</div></div>`;
  },
};

const limits = () => [['back_hand', 'No “no gesture” option', 'V signs and pointing are filtered out, but other poses can be mistaken for a gesture.'], ['group', 'Trained on few recordings', 'Other people, rooms and light are untested.'], ['face', 'A photo may fool face recognition', 'The Python app has no check that a face is live.'], ['warning', 'Not an emergency service', 'This is a student project. It cannot call anyone.']]
  .map(([icon, title, text]) => `<div class="ev"><span class="ic">${ms(icon)}</span><div>${title}<small>${text}</small></div></div>`).join('');

const filtered = () => current().events.filter((e) => (!ui.type || e.type === ui.type) && (!ui.review || e.review === ui.review)
  && (!ui.search || `${EVENT[e.type][0]} ${REVIEW[e.review]}`.toLowerCase().includes(ui.search.toLowerCase())));

function stage() {
  if (live.state === 'active') return `<div class="stage"><canvas id="picture" width="640" height="480" role="img" aria-label="Preview with detected hand"></canvas><div class="hud tl">${live.source === 'camera' ? chip('Live camera, on this device', '', 'on', 'live') : chip('Test photo, real model', 'image')}</div></div>`;
  const [icon, title, text] = live.state === 'starting' ? ['neurology', 'Starting', 'Loading the detection model. The first start downloads about 35 MB.']
    : live.state === 'error' ? ['videocam_off', 'Could not start', live.message]
      : ui.tab === 'camera' ? ['videocam_off', 'Camera is off', live.message || 'Press Start camera when you are ready.'] : ['image', 'Choose a photo below', 'No camera needed. The real model will read it.'];
  return `<div class="stage"><div class="off">${ms(icon)}<b>${title}</b>${esc(text)}</div></div>`;
}

function simStage() {
  const last = ui.played, armed = ui.engine?.armed;
  if (!last) return `<div class="stage sim"><div class="off">${ms('back_hand')}<b>Choose a gesture below</b>It is held for three seconds, sped up here, and then goes through the same rules as a real one.</div><div class="hud tl">${chip('Simulation, no camera', 'science', 'demo')}</div></div>`;
  const ring = '<circle class="ring" cx="50" cy="50" r="66" stroke="#28343B"/><circle class="ring go" cx="50" cy="50" r="66" pathLength="100" transform="rotate(-90 50 50)"/>';
  const text = last.event ? EVENT[last.event][3] : last.gesture ? 'Nothing was confirmed.' : 'Someone not enrolled is in view. Nothing happens, because SafeHouse mode is off. Switch it on first: choose Owner, then Thumbs up.';
  return `<div class="stage sim" data-play="${ui.plays}">${last.gesture ? hand(last.gesture, ring) : `<div class="off">${ms('person_alert')}<b>Unknown person in view</b></div>`}<div class="hud tl">${chip('Simulation, no camera', 'science', 'demo')}${chip(armed ? 'SafeHouse on' : 'SafeHouse off', 'shield')}</div><div class="hud bl verdict">${chip(text)}</div></div>`;
}

function reading() {
  if (ui.tab === 'simulate') {
    const { gesture = null, confidence = 0 } = ui.played ?? {};
    return panel(heading('Gesture confidence', 'Simulated') + bars(LABELS.map((g) => { const v = !gesture ? 0 : g === gesture ? confidence : (1 - confidence) / 4; return [name(g), v, pct(v)]; }), name(gesture)));
  }
  const s = live.status, on = live.state === 'active', p = s.probabilities ?? {};
  return `<div class="col">${panel(heading('Gesture confidence', !on ? 'Not running' : s.ambiguous ? 'Show one hand' : s.label ? name(s.label) : s.hands ? 'Not certain yet' : 'No hand in view')
    + bars([...LABELS.map((g) => [name(g), p[g] ?? 0, pct(p[g] ?? 0)]), ['Hold', s.hold ?? 0, pct(s.hold ?? 0)]], name(s.label)))}
    ${panel(rows([['speed', 'Frames per second', s.fps ? s.fps.toFixed(1) : 'Not running'], ['timer', 'Latency', s.latency ? `${s.latency.toFixed(0)} ms` : 'Not running'], ['shield', 'SafeHouse mode', s.armed ? 'On' : 'Off', s.armed ? 'ok' : ''], ['face', 'Face check', `Simulated: ${live.view}`]]))}</div>`;
}

// ---- frame ----
const page = () => (views[location.hash.slice(1)] ? location.hash.slice(1) : 'command');

function draw() {
  const key = page(), [, , title] = PAGES.find((p) => p[1] === key);
  document.title = `${title} | SafeHomeCam demo`;
  let section = '';
  $('#side').innerHTML = `<img src="/static/logo.svg" alt="SafeHomeCam" width="184" height="30">${PAGES.map(([group, k, text, icon]) => `${group === section ? '' : `<h2>${(section = group)}</h2>`}<a class="nav" href="#${k}" ${k === key ? 'aria-current="page"' : ''}>${ms(icon)}${text}</a>`).join('')}
    <div class="foot">Browser demo. <a href="${REPO}">Source on GitHub</a></div>`;
  const chooser = ['command', 'history', 'analytics'].includes(key) ? seg('source', [['demo', 'Simulated data'], ['session', `My session (${data.session.events.length})`]], ui.source, 'Data shown') : '';
  $('#main').innerHTML = `<div class="pagehead"><h1>${title}</h1><div class="flow">${chooser}${chip('Runs in your browser', 'memory', 'demo')}</div></div>${views[key]()}`;
}

function toast(title, text) {
  const box = Object.assign(document.createElement('div'), { className: 'toast', innerHTML: `<b>${esc(title)}</b>${esc(text)}` });
  $('#toasts').append(box);
  setTimeout(() => box.remove(), 5000);
}

function play(gesture) { // seven invented seconds, like the desktop demo
  ui.engine ??= newEngine('demo', () => 60);
  const view = gesture ? live.view : 'Visitor', confidence = 0.88 + Math.random() * 0.11, known = data.demo.events[0]?.id ?? 0;
  ui.clock += 10;
  for (const end = ui.clock + 7; ui.clock < end; ui.clock += 0.25) ui.engine.update(gesture, { names: namesOf(view), at: ui.clock }, ui.clock, confidence);
  const fresh = data.demo.events.filter((e) => e.id > known).map((e) => e.type);
  ui.played = { gesture, confidence, event: fresh.find((t) => t !== 'UnknownPerson') ?? fresh[0] ?? null };
  ui.plays += 1;
}

const redraw = (change) => (value) => { change(value); draw(); };
const actions = {
  menu() { const open = document.body.classList.toggle('menu'); $('header .btn').setAttribute('aria-expanded', open); },
  source: redraw((v) => { ui.source = v; ui.picked = null; }),
  tab: redraw((v) => { if (live.state !== 'off') stop(); live.message = ''; ui.tab = v; }),
  camera: () => start('camera'), stop: () => stop(), photo: (v) => start(v),
  view: redraw((v) => { live.view = v; }), mask: redraw((v) => { live.mask = v; }), days: redraw((v) => { ui.days = +v; }),
  play: redraw((v) => play(v || null)),
  pick: redraw((v) => { ui.picked = +v; }),
  mark: redraw((v) => { const [id, review] = v.split(':'); current().events.find((e) => e.id === +id).review = review; ui.picked = +id; }),
  remove: redraw((v) => { current().events = current().events.filter((e) => e.id !== +v); }),
  clear: redraw(() => { data.session.events = []; data.session.messages = []; }),
  reset: redraw(() => { seedDemo(); ui.engine = ui.played = null; }),
  export() {
    const url = URL.createObjectURL(new Blob([csv(filtered(), isDemo())], { type: 'text/csv' }));
    Object.assign(document.createElement('a'), { href: url, download: `safehomecam-${isDemo() ? 'simulated' : 'session'}.csv` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
document.addEventListener('click', (event) => {
  const target = event.target.closest('[data-act]');
  if (target && !['INPUT', 'SELECT'].includes(target.tagName)) actions[target.dataset.act]?.(target.dataset.value);
  if (event.target.closest('#side a')) document.body.classList.remove('menu');
});
document.addEventListener('change', (event) => {
  const { act } = event.target.dataset;
  if (act === 'type' || act === 'review') { ui[act] = event.target.value; draw(); }
  if (act === 'mask') { live.mask = event.target.value; draw(); }
  if (act === 'sound') live.sound = event.target.checked;
  if (act === 'file' && event.target.files[0]) start(URL.createObjectURL(event.target.files[0]));
});
document.addEventListener('input', (event) => {
  if (event.target.dataset.act !== 'search') return;
  ui.search = event.target.value;
  draw();
  const box = $('[data-act=search]');
  box.focus(); box.setSelectionRange(ui.search.length, ui.search.length);
});
document.addEventListener('keydown', (event) => { if (event.key === 'Escape') document.body.classList.remove('menu'); });
window.addEventListener('hashchange', () => {
  if (page() !== 'live' && live.state !== 'off') stop();
  draw(); window.scrollTo(0, 0); $('#main').focus({ preventScroll: true });
});
onLive((event) => {
  if (!event) { if (page() === 'live') draw(); return; }
  const [label, , , meaning] = EVENT[event.type];
  toast(event.source ? label : `${label} (simulated)`, meaning);
  if (event.source && $('#latest')) $('#latest').innerHTML = eventList(data.session.events.slice(0, 4));
});
setInterval(() => { if (live.state === 'active' && $('#reading')) $('#reading').innerHTML = reading(); }, 200);
seedDemo();
$('header .btn').innerHTML = ms('menu');
draw();
