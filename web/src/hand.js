// The desktop guide's hand drawings (dashboard/hands.py).
const UP = [[24, 70], [33, 57], [41, 43], [44, 28], [45, 13], [50, 47], [70, 47], [66, 54], [54, 54], [51, 57], [73, 57], [68, 64], [55, 64], [50, 67], [71, 67], [66, 74], [54, 74], [47, 77], [65, 78], [61, 84], [51, 83]];
const POINTS = {
  Help: [[50, 92], [37, 84], [27, 73], [19, 62], [12, 53], [37, 52], [34, 36], [32, 25], [31, 14], [49, 48], [49, 30], [49, 18], [49, 6], [60, 51], [64, 34], [66, 23], [67, 13], [69, 58], [76, 46], [80, 38], [84, 30]],
  Call: [[50, 92], [37, 83], [27, 73], [17, 64], [8, 56], [37, 54], [36, 42], [40, 53], [42, 62], [48, 51], [48, 39], [50, 53], [51, 62], [59, 53], [60, 43], [60, 55], [59, 63], [69, 59], [79, 49], [87, 41], [95, 33]],
  Danger: [[52, 88], [36, 80], [26, 68], [34, 60], [50, 62], [31, 42], [30, 32], [32, 44], [34, 53], [44, 39], [44, 28], [45, 42], [46, 52], [57, 40], [58, 29], [58, 43], [58, 53], [69, 44], [71, 34], [70, 46], [69, 54]],
  ThumbsUp: UP, ThumbsDown: UP.map(([x, y]) => [x, 100 - y]),
};
const FINGERS = [[0, 1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16], [17, 18, 19, 20]];

export function hand(gesture, ring = '') {
  const points = POINTS[gesture], path = (list) => list.map((i) => points[i].join(',')).join(' ');
  return `<svg class="hand" viewBox="0 0 100 100" role="img" aria-label="${gesture} gesture">${ring}
    <polygon class="flesh" stroke-width="13" points="${path([0, 1, 5, 9, 13, 17])}"/>
    ${FINGERS.map((f) => `<polyline class="flesh" stroke-width="11" style="fill:none" points="${path(f)}"/>`).join('')}
    <polygon class="bone" points="${path([0, 5, 9, 13, 17])}"/>
    ${FINGERS.map((f) => `<polyline class="bone" points="${path(f)}"/>`).join('')}
    ${points.map(([x, y]) => `<circle class="j" cx="${x}" cy="${y}" r="1.7"/>`).join('')}</svg>`;
}
