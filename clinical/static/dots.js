// Draws one dot per patient. To show a count, exactly that many dots leave the
// crowd, form the number and stay there. They scatter only under the pointer.
// The page only ever knows counts, so the dots that form a number are picked at
// random and say nothing about real people.

// The digits as single strokes in a 60 x 100 box.
const DIGITS = {
  0: 'M30 2C6 2 2 30 2 50C2 70 6 98 30 98C54 98 58 70 58 50C58 30 54 2 30 2',
  1: 'M12 20L34 2L34 98',
  2: 'M4 26C4 8 18 2 30 2C46 2 56 12 56 28C56 50 20 72 4 98L58 98',
  3: 'M6 14C12 5 20 2 30 2C46 2 54 12 54 25C54 40 42 47 26 47C44 47 58 56 58 72C58 88 46 98 29 98C16 98 7 92 2 82',
  4: 'M44 98L44 2L2 70L60 70',
  5: 'M54 2L12 2L8 44C14 38 22 35 31 35C48 35 58 48 58 66C58 86 46 98 29 98C16 98 7 92 2 82',
  6: 'M50 10C45 4 38 2 31 2C10 2 2 28 2 60C2 84 12 98 30 98C47 98 58 85 58 67C58 50 47 38 31 38C16 38 4 48 2 62',
  7: 'M2 2L58 2L22 98',
  8: 'M30 46C14 46 6 36 6 24C6 10 16 2 30 2C44 2 54 10 54 24C54 36 46 46 30 46C12 46 2 57 2 72C2 88 13 98 30 98C47 98 58 88 58 72C58 57 48 46 30 46',
  9: 'M10 90C15 96 22 98 29 98C50 98 58 72 58 40C58 16 48 2 30 2C13 2 2 15 2 33C2 50 13 62 29 62C44 62 56 52 58 38',
};
const DIGIT_GAP = 26, STROKE = 15;

// `count` points spread evenly over the digits of that same number.
function numberPoints(count) {
  const strokes = [...String(count)].map((digit, i) => {
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', DIGITS[digit]);
    return {path, left: i * (60 + DIGIT_GAP), length: path.getTotalLength()};
  });
  const total = strokes.reduce((sum, s) => sum + s.length, 0);
  // More dots make thicker digits: use as many side-by-side lines as fit.
  let lines = 1;
  while (lines < 9 && count / (lines + 1) > 1.3 * total * lines / STROKE) lines++;
  const points = [];
  for (let line = 0; line < lines; line++) {
    const n = Math.floor((count * (line + 1)) / lines) - Math.floor((count * line) / lines);
    const offset = lines === 1 ? 0 : STROKE * (line / (lines - 1) - .5);
    for (let k = 0; k < n; k++) {
      let along = ((k + .5) / n) * total, s = 0;
      while (s < strokes.length - 1 && along > strokes[s].length) along -= strokes[s++].length;
      const {path, left} = strokes[s];
      const p = path.getPointAtLength(along);
      const a = path.getPointAtLength(Math.max(0, along - 1)), b = path.getPointAtLength(along + 1);
      const size = Math.hypot(b.x - a.x, b.y - a.y) || 1;
      points.push([left + p.x - offset * (b.y - a.y) / size, p.y + offset * (b.x - a.x) / size]);
    }
  }
  return {points, width: strokes.length * 60 + (strokes.length - 1) * DIGIT_GAP, spacing: total * lines / count};
}

class DotField {
  constructor(canvas) {
    this.canvas = canvas;
    this.dots = [];
    this.count = null;
    this.pointer = null;
    this.still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    canvas.onpointermove = canvas.onpointerdown = e => { this.pointer = [e.offsetX, e.offsetY]; this.run(); };
    canvas.onpointerleave = canvas.onpointercancel = () => { this.pointer = null; this.run(); };
    new ResizeObserver(() => this.layout()).observe(canvas);
  }

  fill(total) {
    this.dots = Array.from({length: total}, () => ({x: 0, y: 0, size: 0, speed: 4 + Math.random() * 5}));
    this.order = [...this.dots.keys()];
    for (let i = total - 1; i > 0; i--) {       // shuffle
      const j = Math.floor(Math.random() * (i + 1));
      [this.order[i], this.order[j]] = [this.order[j], this.order[i]];
    }
    this.layout();
  }

  layout() {
    const {clientWidth: w, clientHeight: h} = this.canvas, ratio = devicePixelRatio || 1;
    this.canvas.width = w * ratio;
    this.canvas.height = h * ratio;
    this.w = w;
    this.h = h;
    if (!this.dots.length || !w) return;
    this.gap = Math.sqrt((w * h) / this.dots.length);
    const columns = Math.ceil(w / this.gap), rows = Math.ceil(this.dots.length / columns);
    this.dots.forEach((d, i) => {
      d.homeX = (i % columns + .5) * (w / columns);
      d.homeY = (Math.floor(i / columns) + .5) * (h / rows);
    });
    this.show(this.count, true);
  }

  // count = null sends every dot back to the crowd.
  show(count, now = false) {
    this.count = count;
    if (!this.dots.length) return;
    const shape = count ? numberPoints(count) : {points: [], width: 1, spacing: 1};
    const scale = Math.min(this.w * .84 / shape.width, this.h * .74 / 100);
    const left = (this.w - shape.width * scale) / 2, top = (this.h - 100 * scale) / 2;
    const big = Math.max(this.gap * .22, Math.min(this.gap * .85, shape.spacing * scale * .46));
    this.order.forEach((dot, rank) => {
      const d = this.dots[dot], p = shape.points[rank];
      d.toX = p ? left + p[0] * scale : d.homeX;
      d.toY = p ? top + p[1] * scale : d.homeY;
      d.toSize = p ? big : this.gap * .13;
      d.lit = !!p;
    });
    if (now || this.still) {
      for (const d of this.dots) { d.x = d.toX; d.y = d.toY; d.size = d.toSize; }
      this.draw();
    } else this.run();
  }

  run() {
    if (this.frame || !this.dots.length) return;
    let last = performance.now();
    const tick = t => {
      const moved = t > last ? this.move(Math.min(.05, (t - last) / 1000)) : null;
      last = t;
      this.draw();
      this.frame = moved === null || moved > .05 ? requestAnimationFrame(tick) : 0;
    };
    this.frame = requestAnimationFrame(tick);
  }

  // Every dot eases to its place, pushed aside if the pointer is close.
  move(seconds) {
    const reach = Math.min(this.w, this.h) * .3;
    let most = 0;
    for (const d of this.dots) {
      let x = d.toX, y = d.toY;
      if (this.pointer) {
        const dx = x - this.pointer[0], dy = y - this.pointer[1], distance = Math.hypot(dx, dy) || 1;
        if (distance < reach) {
          const push = (reach - distance) * (.5 + d.speed / 9);
          x += dx / distance * push;
          y += dy / distance * push;
        }
      }
      const step = 1 - Math.exp(-d.speed * seconds), moveX = (x - d.x) * step, moveY = (y - d.y) * step;
      d.x += moveX;
      d.y += moveY;
      d.size += (d.toSize - d.size) * step;
      most = Math.max(most, Math.abs(moveX), Math.abs(moveY), Math.abs(d.toSize - d.size));
    }
    return most;
  }

  draw() {
    const c = this.canvas.getContext('2d'), ratio = devicePixelRatio || 1;
    c.setTransform(ratio, 0, 0, ratio, 0, 0);
    c.clearRect(0, 0, this.w, this.h);
    c.fillStyle = '#e58fa6';
    for (const d of this.dots) if (!d.lit) c.fillRect(d.x - d.size, d.y - d.size, d.size * 2, d.size * 2);
    c.fillStyle = '#04140d';
    c.beginPath();
    for (const d of this.dots) if (d.lit) { c.moveTo(d.x + d.size, d.y); c.arc(d.x, d.y, d.size, 0, 7); }
    c.fill();
  }
}
