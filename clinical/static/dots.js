// Draws one dot per patient. To show a count, exactly that many dots leave the
// crowd and form the number. It only ever knows counts, so the dots that light
// up are picked at random and say nothing about real people.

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
    this.still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    new ResizeObserver(() => this.layout()).observe(canvas);
  }

  fill(total) {
    this.dots = Array.from({length: total}, () => ({x: 0, y: 0, glow: 0}));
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
    this.h = h - (this.canvas.parentElement.querySelector('figcaption')?.offsetHeight || 0);
    if (!this.dots.length || !w) return;
    this.gap = Math.sqrt((w * this.h) / this.dots.length);
    const columns = Math.ceil(w / this.gap);
    const rowGap = this.h / Math.ceil(this.dots.length / columns);
    this.dots.forEach((d, i) => {
      d.homeX = (i % columns + .5) * (w / columns);
      d.homeY = (Math.floor(i / columns) + .5) * rowGap;
    });
    this.show(this.count, true);
  }

  // count = null sends every dot back to the crowd.
  show(count, now = false) {
    this.count = count;
    const shape = count ? numberPoints(count) : {points: [], width: 1, spacing: 1};
    const scale = Math.min(this.w * .8 / shape.width, this.h * .56 / 100);
    const left = (this.w - shape.width * scale) / 2, top = (this.h - 100 * scale) / 2;
    this.big = Math.max(this.gap * .2, Math.min(this.gap * .62, shape.spacing * scale * .44));
    this.order.forEach((dot, rank) => {
      const d = this.dots[dot], p = shape.points[rank];
      d.fromX = d.x; d.fromY = d.y; d.fromGlow = d.glow;
      d.toX = p ? left + p[0] * scale : d.homeX;
      d.toY = p ? top + p[1] * scale : d.homeY;
      d.toGlow = p ? 1 : 0;
      d.wait = Math.random() * 350;
    });
    cancelAnimationFrame(this.frame);
    if (now || this.still) return this.draw(Infinity);
    const start = performance.now();
    const tick = t => {
      this.draw(t - start);
      if (t - start < 1400) this.frame = requestAnimationFrame(tick);
    };
    this.frame = requestAnimationFrame(tick);
  }

  draw(elapsed) {
    const c = this.canvas.getContext('2d'), ratio = devicePixelRatio || 1;
    c.setTransform(ratio, 0, 0, ratio, 0, 0);
    c.clearRect(0, 0, this.w, this.canvas.height);
    const moving = [];
    c.fillStyle = this.count ? '#26306f' : '#5a6cd8';
    for (const d of this.dots) {
      const k = Math.min(1, Math.max(0, (elapsed - d.wait) / 950)), e = 1 - (1 - k) ** 3;
      d.x = d.fromX + (d.toX - d.fromX) * e;
      d.y = d.fromY + (d.toY - d.fromY) * e;
      d.glow = d.fromGlow + (d.toGlow - d.fromGlow) * e;
      if (d.glow > .02) { moving.push(d); continue; }
      c.fillRect(d.x - this.gap * .16, d.y - this.gap * .16, this.gap * .32, this.gap * .32);
    }
    c.fillStyle = '#ffb01f';
    for (const d of moving) {
      c.beginPath();
      c.arc(d.x, d.y, this.gap * .16 + (this.big - this.gap * .16) * d.glow, 0, 7);
      c.fill();
    }
  }
}
