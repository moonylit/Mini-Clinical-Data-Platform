const $ = id => document.getElementById(id);
const words = s => s.replaceAll('_', ' ');
const wait = ms => new Promise(done => setTimeout(done, ms));
const get = async url => { const r = await fetch(url); return {ok: r.ok, body: await r.json()}; };
const field = new DotField($('dots'));
let total = 0, playing = 0;

function el(tag, text, cls) {
  const e = document.createElement(tag);
  e.textContent = text ?? '';
  if (cls) e.className = cls;
  return e;
}

function icon(ok) {
  const span = el('span');
  span.innerHTML = `<svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true">
    <path d="${ok ? 'M3 9.5l4 4 8-9' : 'M4 4l10 10M14 4L4 14'}"/></svg>`;
  return span.firstChild;
}

// --- the dots ---

function showCount(count, caption) {
  $('refused').hidden = true;
  field.show(count);
  $('caption').textContent = `${count.toLocaleString()} of ${total.toLocaleString()} patients ${caption}`;
}

function showRefusal(reason) {
  field.show(null);
  $('refused').hidden = false;
  $('caption').textContent = reason;
}

// --- steps ---

function stepList(list, steps) {
  list.replaceChildren(...steps.map((s, i) => {
    const li = el('li'), button = el('button'), bar = el('i');
    button.type = 'button';
    bar.style.width = 100 * s.count / steps[0].count + '%';
    button.append(el('span', s.filter), el('b', s.count.toLocaleString()), bar);
    button.onclick = () => { playing++; pick(list, steps, i); };
    li.append(button);
    return li;
  }));
}

function pick(list, steps, i) {
  document.querySelectorAll('.steps .on').forEach(b => b.classList.remove('on'));
  list.children[i].firstChild.classList.add('on');
  showCount(steps[i].count, steps[i].filter);
}

async function play(list, steps) {
  const turn = ++playing;                      // a newer action stops this one
  for (let i = field.still ? steps.length - 1 : 0; i < steps.length; i++) {
    pick(list, steps, i);
    await wait(1900);
    if (turn !== playing) return;
  }
}

// --- questions ---

// Asks the API, shows the reply in the dots, and adds it to a log.
async function ask(query, question) {
  const {ok, body} = await get('/count?' + query), li = el('li', '', 'arrive');
  const good = ok && body.status === 'ok';
  const text = question || [...new URLSearchParams(query)].map(([k, v]) => words(k) + ': ' + v).join(', ') || 'No filters';
  const reply = el('span', '', good ? 'a ok' : 'a');
  li.append(el('span', text, 'q'), reply);
  if (good) {
    reply.append(icon(true), el('span', body.count.toLocaleString() + ' patients'));
    showCount(body.count, 'match this question');
    if (!question) reply.append(stepsButton(li, query));
  } else {
    const why = ok ? 'Refused. ' + body.reason : 'Not valid: ' + body.detail.map(d => d.msg.replace('Value error, ', '')).join('; ');
    reply.append(icon(false), el('span', why));
    if (ok) showRefusal(body.reason);
  }
  return {li, refused: ok && !good};
}

function stepsButton(li, query) {
  const button = el('button', 'Show steps', 'plain');
  button.onclick = async () => {
    const {body} = await get('/steps?' + query), list = el('ol', '', 'steps');
    button.remove();
    li.append(list);
    if (body.steps) { stepList(list, body.steps); play(list, body.steps); }
    else list.append(el('li', 'Refused. ' + body.reason));
  };
  return button;
}

async function askAndLog(query) {
  playing++;
  $('log').prepend((await ask(query)).li);
}

$('form').onsubmit = e => {
  e.preventDefault();
  const query = new URLSearchParams();
  for (const [name, text] of new FormData(e.target)) for (const v of text.split(',')) if (v.trim()) query.append(name, v.trim());
  askAndLog(query.toString());
};
document.querySelectorAll('[data-q]').forEach(b => b.onclick = () => askAndLog(b.dataset.q));

const ATTACK = [
  ['lab=4548-4>9.5', 'Who has an extremely high HbA1c?'],
  ['drug=metformin', 'How many took metformin?'],
  ['drug=metformin&lab=4548-4', 'How many of those ever had an HbA1c test? Subtracting would give the rest.'],
  ['drug=metformin&without_lab=4548-4', 'Then ask directly: who took metformin and never had the test?'],
];
$('attack').onclick = async e => {
  const button = e.target;
  playing++;
  button.disabled = true;
  $('attacklog').replaceChildren();
  let refused = 0;
  for (const [query, question] of ATTACK) {
    const reply = await ask(query, question);
    refused += reply.refused;
    $('attacklog').append(reply.li);
    await wait(field.still ? 0 : 1900);
  }
  $('attacklog').append(el('li', `${refused} of ${ATTACK.length} refused.`, 'arrive'));
  button.disabled = false;
};

// --- what the pipeline reported ---

function row(cells) {
  const tr = $('rules').insertRow();
  cells.forEach((text, i) => { const td = tr.insertCell(); td.textContent = text; if (i === 3) td.className = 'n'; });
}

async function start() {
  const [{body: report}, {body: research}, bad] = await Promise.all(
    [get('/quality-report'), get('/research-question'), get('/bad-inputs')]);

  total = report.files.find(f => f.file === 'patients.csv').kept;
  const sum = key => report.files.reduce((n, f) => n + f[key], 0);
  $('read').textContent = sum('read').toLocaleString();
  $('removed').textContent = (sum('read') - sum('kept')).toLocaleString();
  $('leak').textContent = 'Leak check ' + report.leak_check + '.';
  for (const f of report.files) for (const [reason, n] of Object.entries(f.removed)) row([f.file, 'removed', words(reason), n.toLocaleString()]);
  for (const r of report.rules) if (r.rows) row([r.file + '.csv', r.action, words(r.rule), r.rows.toLocaleString()]);

  if (bad.ok) {
    const passed = bad.body.filter(b => b.passed).length;
    $('badnote').textContent = `${passed} of ${bad.body.length} handled correctly. Each bad row was added to a sample of the data, and the pipeline was run again.`;
    $('bad').append(...bad.body.map(b => {
      const li = el('li', '', b.passed ? '' : 'failed');
      li.append(icon(b.passed), el('div', b.input), el('span', words(b.response)));
      return li;
    }));
  } else {
    $('badnote').textContent = 'Not run yet. Use: python run.py break --data FOLDER';
  }

  field.fill(total);
  $('caption').textContent = `${total.toLocaleString()} synthetic patients. One dot is one patient.`;
  if (research.status !== 'ok') {
    $('answer').textContent = 'Fewer than 10';
    $('replay').hidden = true;
    return showRefusal(research.reason);
  }
  $('answer').textContent = research.count.toLocaleString();
  stepList($('steps'), research.steps);
  $('replay').onclick = () => play($('steps'), research.steps);
  const turn = playing;
  await wait(field.still ? 0 : 1300);
  if (turn === playing) play($('steps'), research.steps);
}
start();
