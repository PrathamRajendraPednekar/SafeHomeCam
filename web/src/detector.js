// The desktop pipeline in the browser: MediaPipe finds hands, the project's own TFLite
// model classifies the crop. Mirrors safehomecam/detection.py, including the drawn
// landmarks and BGR channel order that the model was trained with.
import { FilesetResolver, HandLandmarker } from '@mediapipe/tasks-vision';
import { Tensor, loadAndCompile, loadLiteRt } from '@litertjs/core';
import labelsText from '../../Model/labels.txt';
import { combine, isOtherPose } from './rules.js';

export const WIDTH = 640, HEIGHT = 480;
export const BONES = [[0, 1], [1, 2], [2, 3], [3, 4], [0, 5], [5, 6], [6, 7], [7, 8], [5, 9], [9, 10],
  [10, 11], [11, 12], [9, 13], [13, 14], [14, 15], [15, 16], [13, 17], [17, 18], [18, 19], [19, 20], [0, 17]];
export const LABELS = labelsText.trim().split(/\r?\n/).map((line) => line.replace(/^\d+\s+/, '').trim());
const OFFSET = 20, SIZE = 300, INPUT = 224, THRESHOLD = 0.8;

const canvas = (width, height) => {
  const c = Object.assign(document.createElement('canvas'), { width, height });
  const context = c.getContext('2d', { willReadFrequently: true });
  return context;
};

// Bilinear like cv2.resize: half-pixel centres, no smoothing when shrinking. Returns RGB.
function resize(source, channels, sw, sh, dw, dh) {
  const out = new Float32Array(dw * dh * 3);
  const axis = (size, from) => Array.from({ length: size }, (_, i) => {
    const at = Math.max(0, Math.min(from - 1, ((i + 0.5) * from) / size - 0.5)), low = Math.floor(at);
    return [low, Math.min(from - 1, low + 1), at - low];
  });
  const xs = axis(dw, sw), ys = axis(dh, sh);
  let to = 0;
  for (const [y0, y1, fy] of ys)
    for (const [x0, x1, fx] of xs)
      for (let c = 0; c < 3; c++) {
        const at = (x, y) => source[(y * sw + x) * channels + c];
        const top = at(x0, y0) * (1 - fx) + at(x1, y0) * fx, bottom = at(x0, y1) * (1 - fx) + at(x1, y1) * fx;
        out[to++] = Math.round(top * (1 - fy) + bottom * fy);
      }
  return out;
}

export async function createDetector() {
  const files = await FilesetResolver.forVisionTasks('/wasm');
  const open = (delegate) => HandLandmarker.createFromOptions(files, {
    baseOptions: { modelAssetPath: '/models/hand_landmarker.task', delegate },
    runningMode: 'VIDEO', numHands: 2,
  });
  const hands = await open('GPU').catch(() => open('CPU'));
  await loadLiteRt('/wasm/');
  const model = await loadAndCompile('/models/gestures.tflite', { accelerator: 'wasm' });
  const drawn = canvas(WIDTH, HEIGHT);

  // Same pixels as OpenCV's drawing: its coordinates are pixel centres, its thickness 2 covers 3.
  function draw(points, [x, y, w, h]) {
    drawn.save();
    drawn.translate(0.5, 0.5);
    drawn.lineCap = 'round';
    drawn.strokeStyle = 'rgb(224,224,224)'; drawn.lineWidth = 3;
    for (const [a, b] of BONES) {
      drawn.beginPath(); drawn.moveTo(...points[a]); drawn.lineTo(...points[b]); drawn.stroke();
    }
    for (const [px, py] of points)
      for (const [color, radius] of [['rgb(224,224,224)', 4.5], ['rgb(255,0,0)', 3.5]]) {
        drawn.fillStyle = color; drawn.beginPath(); drawn.arc(px, py, radius, 0, 7); drawn.fill();
      }
    drawn.strokeStyle = 'rgb(255,0,255)';
    drawn.strokeRect(x - OFFSET, y - OFFSET, w + 2 * OFFSET, h + 2 * OFFSET);
    drawn.restore();
  }

  async function classify([x, y, w, h]) {
    const left = Math.max(0, x - OFFSET), top = Math.max(0, y - OFFSET);
    const cw = Math.min(WIDTH, x + w + OFFSET) - left, ch = Math.min(HEIGHT, y + h + OFFSET) - top;
    if (w <= 0 || h <= 0 || cw <= 0 || ch <= 0) return null;
    const nw = h > w ? Math.min(SIZE, Math.max(1, Math.ceil((SIZE / h) * w))) : SIZE;
    const nh = h > w ? SIZE : Math.min(SIZE, Math.max(1, Math.ceil((SIZE / w) * h)));
    const crop = resize(drawn.getImageData(left, top, cw, ch).data, 4, cw, ch, nw, nh);
    const square = new Float32Array(SIZE * SIZE * 3).fill(255);
    const gapX = (SIZE - nw) >> 1, gapY = (SIZE - nh) >> 1;
    for (let row = 0; row < nh; row++)
      square.set(crop.subarray(row * nw * 3, (row + 1) * nw * 3), ((row + gapY) * SIZE + gapX) * 3);
    const small = resize(square, 3, SIZE, SIZE, INPUT, INPUT);
    const input = new Float32Array(small.length);
    for (let i = 0; i < small.length; i += 3) // RGB to BGR
      for (let c = 0; c < 3; c++) input[i + c] = small[i + 2 - c] / 127 - 1;
    const tensor = new Tensor(input, [1, INPUT, INPUT, 3]);
    const outputs = await model.run(tensor);
    const values = [...outputs[0].toTypedArray()];
    tensor.delete();
    outputs.forEach((o) => o.delete());
    return values;
  }

  return {
    // frame: a WIDTH x HEIGHT canvas. at: strictly increasing milliseconds.
    async detect(frame, at) {
      const found = hands.detectForVideo(frame, at).landmarks;
      drawn.drawImage(frame, 0, 0);
      const landmarks = found.map((hand) => hand.map((p) => [Math.trunc(p.x * WIDTH), Math.trunc(p.y * HEIGHT)]));
      const boxes = landmarks.map((points) => {
        const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
        const x = Math.min(...xs), y = Math.min(...ys);
        return [x, y, Math.max(...xs) - x, Math.max(...ys) - y];
      });
      landmarks.forEach((points, i) => draw(points, boxes[i]));
      const predictions = [];
      for (const [i, box] of boxes.entries()) {
        const p = isOtherPose(landmarks[i]) ? null : await classify(box);
        if (p) predictions.push(p);
      }
      const [probabilities, ambiguous] = combine(predictions, THRESHOLD);
      return { probabilities, ambiguous, boxes, landmarks };
    },
  };
}
