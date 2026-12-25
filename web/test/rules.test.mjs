import assert from 'node:assert/strict';
import test from 'node:test';
import { EventEngine, GestureFilter, UNKNOWN, combine, isOtherPose } from '../src/rules.js';

// Upright right hand: a straight finger reaches up, a folded one curls back to the palm.
function pose(...straight) {
  const points = [[50, 100], [35, 90], [28, 78], [25, 68], [23, 60]];
  for (const [name, x] of [['index', 38], ['middle', 48], ['ring', 58], ['little', 68]])
    for (const y of straight.includes(name) ? [55, 35, 22, 10] : [55, 42, 55, 64]) points.push([x, y]);
  return points;
}

const LABELS = ['Call', 'Danger', 'Help', 'ThumbsDown', 'ThumbsUp'];
function rig() {
  const events = [], sent = [];
  const engine = new EventEngine('Owner', { record: (e) => events.push(e.type), notify: (...n) => sent.push(n) });
  let now = 0;
  const hold = (gesture, names, seconds = 4) => {
    for (const end = now + seconds; now < end; now += 0.25) engine.update(gesture, { names, at: now }, now, 0.9);
    now += 6;
  };
  return { engine, events, sent, hold };
}

test('a gesture needs three seconds, then fires once', () => {
  const { events, sent, hold } = rig();
  hold('Help', ['Owner'], 2.5);
  assert.deepEqual(events, []);
  hold('Help', ['Owner'], 9);
  assert.deepEqual(events, ['Help']);
  assert.equal(sent.length, 1);
});
test('danger alerts both contacts', () => {
  const { sent, hold } = rig();
  hold('Danger', []);
  assert.deepEqual(sent.map(([c, r]) => `${c}:${r}`), ['sms:owner', 'sms:secondary', 'call:owner']);
});
test('only the owner, alone, can switch SafeHouse mode', () => {
  const { engine, events, hold } = rig();
  hold('ThumbsUp', [UNKNOWN]);
  hold('ThumbsUp', ['Owner', UNKNOWN]);
  hold('ThumbsUp', [], 7);
  assert.equal(engine.armed, false);
  hold('ThumbsUp', ['Owner']);
  assert.equal(engine.armed, true);
  hold(null, [UNKNOWN]);
  hold('ThumbsDown', ['Owner']);
  assert.equal(engine.armed, false);
  assert.deepEqual(events, ['ModeOnDenied', 'ModeOnDenied', 'ModeOnDenied', 'ModeOn', 'UnknownPerson', 'ModeOff']);
});
test('the filter needs five confident, agreeing frames', () => {
  const filter = new GestureFilter(LABELS);
  const help = [0, 0, 0.9, 0.1, 0], call = [0.9, 0, 0.1, 0, 0];
  const run = (list, start) => list.map((p, i) => filter.update(p, start + i * 0.05)).at(-1);
  assert.equal(run([help, help, help, help], 0), null);
  assert.equal(run([help], 0.2), 'Help');
  assert.equal(run([call], 0.25), null);
  assert.equal(run(Array(5).fill([0.2, 0, 0.7, 0.1, 0]), 5), null);
});
test('two hands with different confident gestures are ambiguous', () => {
  assert.deepEqual(combine([[0.9, 0.1], [0.1, 0.9]], 0.8), [null, true]);
  assert.deepEqual(combine([], 0.8), [null, false]);
});
test('a V sign and pointing are no gesture, at any rotation', () => {
  const turn = (points) => points.map(([x, y]) => [-2 * y, 2 * x]);
  for (const other of [pose('index', 'middle'), pose('index')]) {
    assert.equal(isOtherPose(other), true);
    assert.equal(isOtherPose(turn(other)), true);
  }
  for (const real of [pose(), pose('little'), pose('index', 'middle', 'ring', 'little')])
    assert.equal(isOtherPose(real), false);
});
