const $ = id => document.getElementById(id);
const wait = ms => new Promise(done => setTimeout(done, ms));
const get = async url => { const r = await fetch(url); return {ok: r.ok, body: await r.json()}; };
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const names = {};          // code -> name, for diagnoses and lab tests
let total = 0;

// All text goes in as text, never as HTML.
function el(tag, content, cls) {
  const e = document.createElement(tag);
  e.append(...[content ?? []].flat());
  if (cls) e.className = cls;
  return e;
}

// --- a number made of dots, with its caption and steps ---

class Answer {
  constructor(canvas, caption, refused, steps) {
    Object.assign(this, {field: new DotField($(canvas)), caption: $(caption), refused: $(refused), list: $(steps)});
  }

  show(count, last) {
    this.refused.hidden = true;
    this.field.show(count);
    this.caption.textContent = `${count.toLocaleString()} of ${total.toLocaleString()} patients ${last ? 'match. Each dot is one of them.' : 'are left at this step.'}`;
  }

  refuse(reason) {
    this.list.replaceChildren();
    this.refused.hidden = false;
    this.field.show(null);
    this.caption.textContent = reason;
  }

  showSteps(steps) {
    this.list.replaceChildren(...steps.map(({filter, count}, i) => {
      const words = filter.replace(/[\w-]+/g, word => names[word] ?? word);
      const button = el('button', [el('b', count.toLocaleString()), el('span', (i ? 'and ' : '') + words)]);
      button.type = 'button';
      button.onclick = () => this.pick(button, count, i === steps.length - 1);
      return el('li', button);
    }));
    this.list.lastChild.firstChild.click();
  }

  pick(button, count, last) {
    this.list.querySelector('.on')?.classList.remove('on');
    button.classList.add('on');
    this.show(count, last);
  }
}

// --- the story of one made-up record ---
// Each row: label, raw, cleaned, private. The tests put this record through the real
// pipeline (test_the_example_record_on_the_page); only the ID and the 211 days are examples.

const STAGES = [
  ['Raw', 'As the hospital sends it. Names, codes, mixed units and a repeated line.'],
  ['Cleaned', 'Units and drug names are made the same. Wrong labels are fixed. Repeats go.'],
  ['Private', 'Names go. Every date moves back by the same secret number of days, so the gaps stay true.'],
  ['Counted', 'Every question gets a total, never the record.'],
];
const RECORD = [
  ['Name', 'Asha Demo', 'Asha Demo', [null, 'Removed']],
  ['Patient ID', 'asha-001', 'asha-001', ['PT-4f1c…e9', 'Made-up ID, useless without the secret key']],
  ['Born', '14 Mar 1971', '14 Mar 1971', ['Age 48 at first dose', 'Birth date dropped, age kept']],
  ['Drug', '24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet', ['metformin', 'One plain name for every brand and strength'], 'metformin'],
  ['First dose', '2020-03-02T09:14:00Z', ['2 Mar 2020', 'Same date style everywhere'], ['4 Aug 2019', 'Moved back 211 days']],
  ['HbA1c', '57 mmol/mol', ['7.4 %', 'Converted to the standard unit'], '7.4 %'],
  ['HbA1c date', '2020-06-10T08:30:00Z', '10 Jun 2020', ['12 Nov 2019', 'Still exactly 100 days after the first dose']],
  ['HbA1c again', '57 mmol/mol', [null, 'Same line twice, so one is removed'], undefined],
  ['Globulin', '2.7 g/L', ['2.7 g/dL', 'The label was wrong, not the number'], '2.7 g/dL'],
];

function showStage(stage) {
  [...$('stages').children].forEach((li, i) => {
    li.firstChild.classList.toggle('on', i === stage);
    li.firstChild.setAttribute('aria-pressed', i === stage);
  });
  $('record-tab').replaceChildren(el('span', 'Patient record'), el('span', STAGES[stage][0]));
  $('stage-text').textContent = STAGES[stage][1];
  $('record-total').hidden = stage < 3;
  const column = Math.min(stage, 2) + 1;
  $('record-rows').replaceChildren(...RECORD.filter(row => row[column] !== undefined).map(row => {
    const [value, note] = [row[column]].flat(), changed = stage < 3 && note;
    const shown = value ?? [row[column - 1]].flat()[0];
    const div = el('div', [el('dt', row[0]), el('dd', changed ? [el('span', shown), el('small', note)] : el('span', shown))]);
    if (changed) setTimeout(() => div.classList.add('changed'), still ? 0 : 150);
    if (value === null) div.classList.add('gone');
    if (stage === 3) div.classList.add('faded');
    return div;
  }));
}

function startStory() {
  let touched = false;
  $('stages').append(...STAGES.map(([name, text], i) => {
    const button = el('button', [el('b', name), el('span', text)]);
    button.type = 'button';
    button.onclick = () => { touched = true; showStage(i); };
    return el('li', button);
  }));
  showStage(0);
  if (still) return;
  const seen = new IntersectionObserver(async ([entry]) => {   // plays once, when it comes into view
    if (!entry.isIntersecting) return;
    seen.disconnect();
    for (let stage = 1; stage < STAGES.length; stage++) {
      await wait(stage === 1 ? 2500 : 4500);
      if (touched) return;
      showStage(stage);
    }
  }, {threshold: .5});
  seen.observe($('record'));
}

// --- ask ---

const COMMON = {
  diagnosis: ['44054006', '15777000', '59621000', '55822004', '233604007', '53741008'],
  drug: ['metformin', 'simvastatin', 'lisinopril', 'amlodipine', 'hydrochlorothiazide', 'warfarin'],
  lab: ['4548-4', '2339-0', '2093-3', '8480-6', '39156-5', '2160-0'],
};
const EXAMPLES = [
  ['Diabetes and high blood pressure, never on metformin', {'q-diagnosis': '44054006', 'q-diagnosis2': '59621000', 'q-no-drug': 'metformin'}],
  ['High cholesterol after starting simvastatin', {'q-drug': 'simvastatin', 'q-lab': '2093-3', 'q-limit': '200', 'q-when': 'after'}],
  ['Women who started simvastatin at 40 to 59', {'q-drug': 'simvastatin', 'q-min': '40', 'q-max': '59', 'q-gender': 'F'}],
];
const units = {};

function fillMenu(select, kind, list, blank) {
  const option = o => new Option(o.name, o.code), common = el('optgroup'), all = el('optgroup');
  common.label = 'Common';
  all.label = 'All';
  common.append(...COMMON[kind].map(code => list.find(o => o.code === code)).filter(Boolean).map(option));
  all.append(...list.map(option));
  select.append(new Option(blank, ''), common, all);
}

function showUnit() {
  const code = $('q-lab').value, unit = units[code];
  $('q-unit').textContent = (unit ?? '').replace(/[{}[\]]/g, '');
  $('q-side').parentElement.hidden = $('q-when').hidden = !code;
}

function readForm() {
  const query = new URLSearchParams();
  for (const [name, value] of new FormData($('form'))) if (value && name !== 'lab') query.append(name, value);
  const lab = $('q-lab').value, limit = $('q-limit').value, when = $('q-when').value;
  if (lab) {
    query.append('lab', lab + (limit ? $('q-side').value + limit : ''));
    if (when === 'after') query.append('lab_after_drug', true);
    else if (when) query.append('within_days', when);
  }
  return query;
}

function startAsk(options) {
  for (const o of [...options.diagnosis, ...options.lab]) names[o.code] = o.name;
  for (const o of options.lab) units[o.code] = o.unit;
  for (const [id, kind, blank] of [['q-diagnosis', 'diagnosis', 'any diagnosis'], ['q-drug', 'drug', 'any drug'], ['q-lab', 'lab', 'any lab test'],
    ['q-diagnosis2', 'diagnosis', 'No other'], ['q-no-diagnosis', 'diagnosis', 'Not used'], ['q-no-drug', 'drug', 'Not used'], ['q-no-lab', 'lab', 'Not used']])
    fillMenu($(id), kind, options[kind], blank);
  const answer = new Answer('ask-dots', 'ask-caption', 'ask-refused', 'ask-steps');
  answer.field.fill(total);

  $('q-lab').onchange = showUnit;
  $('form').onsubmit = async e => {
    e.preventDefault();
    const query = readForm();
    if (![...query].length) { answer.caption.textContent = 'Pick at least one thing to count.'; return; }
    const {ok, body} = await get('/steps?' + query);
    if (!ok) {
      answer.refuse(body.detail.map(d => d.msg.replace('Value error, ', '')).join('. '));
      answer.refused.hidden = true;
    } else if (body.status === 'ok') answer.showSteps(body.steps);
    else answer.refuse(body.reason);
    if (matchMedia('(max-width: 900px)').matches) $('reply').scrollIntoView();
  };
  $('examples').append(...EXAMPLES.map(([words, values]) => {
    const button = el('button', words);
    button.type = 'button';
    button.onclick = () => {
      $('form').reset();
      for (const [id, value] of Object.entries(values)) $(id).value = value;
      $('form').querySelector('details').open = Object.keys(values).some(id => $(id).closest('details'));
      showUnit();
      $('form').requestSubmit();
    };
    return button;
  }));
  $('q-diagnosis').value = '15777000';
  showUnit();
}

// --- attack ---

const ATTACK = [
  ['lab=4548-4>9.5', 'How many have an HbA1c above 9.5%?', 'So high is rare. A tiny total would point at someone.'],
  ['drug=metformin', 'How many took metformin?', 'Nothing yet. It is a big, harmless group, so they note the number.'],
  ['drug=metformin&lab=4548-4', 'How many of those ever had an HbA1c test?', 'Take this away from 215, and only the few who never had one are left.'],
  ['drug=metformin&without_lab=4548-4', 'How many took metformin and never had the test?', 'The same few people, asked for directly.'],
];

function startAttack() {
  const replies = ATTACK.map(([, question, hope]) => {
    const out = el('div', 'Not asked yet', 'out');
    $('attacklog').append(el('li', [el('h3', question), el('p', hope), out]));
    return out;
  });
  $('attack').onclick = async () => {
    $('attack').disabled = true;
    replies.forEach(out => { out.className = 'out'; out.textContent = 'Not asked yet'; });
    const refused = [];
    for (const [i, [query]] of ATTACK.entries()) {
      replies[i].textContent = 'Asking…';
      const {body} = await get('/count?' + query);
      await wait(still ? 0 : 1100);
      const no = body.status !== 'ok';
      refused.push(no);
      replies[i].className = 'out ' + (no ? 'no' : 'yes');
      replies[i].replaceChildren(el('b', no ? 'Refused' : body.count.toLocaleString()), no ? body.reason : 'A large group, so this is safe to answer.');
      if (i === 2 && no) {
        $('sum-hidden').textContent = 'Refused';
        $('sum-hidden').className = 'blocked';
        $('sum').lastElementChild.firstChild.className = 'struck';
      }
    }
    if (refused[0] && refused[2] && refused[3]) $('verdict').textContent = 'The attack failed. Without the middle number there is nothing to subtract, so the few stay hidden.';
    $('attack').textContent = 'Run it again';
    $('attack').disabled = false;
  };
}

// --- what the pipeline and the break test reported ---

const RULES = {
  repeated_row: ['repeated rows', 'Removed. The same patient, time, code and value.'],
  wrong_unit_label_corrected: ['wrong unit labels', 'Fixed the label and kept the number.'],
  generic_drug_name: ['drug names', 'Brands and strengths became one plain name.'],
  blank_encounter: ['results with no visit', 'Kept, marked as unknown.'],
  'blank_stop_date (ongoing or not recorded)': ['blank stop dates', 'Kept as unknown: ongoing, or not recorded.'],
  same_drug_and_start_but_different_stop: ['same drug, different stop', 'Kept and flagged. They may be separate prescriptions.'],
  same_test_and_time_but_different_value: ['same test, different value', 'Kept and flagged. Nothing says which is right.'],
  date_after_death: ['events after death', 'Kept and flagged. Death certificates are filed days later.'],
  'identifying_text_or_ecg_trace_withheld (value)': ['identifying values', 'Withheld. A heart trace can identify a person.'],
  unit_spelling: ['unit spellings', 'Written the same way everywhere.'],
  bad_stop_date_blanked: ['stops before the start', 'Blanked the stop date and kept the start.'],
};

function showReport(report) {
  const sum = key => report.files.reduce((n, f) => n + f[key], 0), rows = new Map();
  const add = (rule, n) => rows.set(rule, (rows.get(rule) ?? 0) + n);
  for (const f of report.files) for (const [reason, n] of Object.entries(f.removed)) add(reason, n);
  for (const r of report.rules) if (r.rows) add(r.rule, r.rows);
  $('read').textContent = sum('read').toLocaleString();
  $('removed').textContent = (sum('read') - sum('kept')).toLocaleString();
  $('leak').textContent = 'Leak check ' + report.leak_check + '.';
  $('rules').append(...[...rows].sort((a, b) => b[1] - a[1]).map(([rule, n]) => {
    const [name, did] = RULES[rule] ?? [rule.replaceAll('_', ' '), ''];
    return el('li', [el('b', n.toLocaleString()), el('strong', name), el('span', did)]);
  }));
}

function showBadInputs({ok, body}) {
  if (!ok) { $('badlead').textContent = 'Not run yet. Use: python run.py break --data FOLDER'; return; }
  $('badnote').textContent = `We tried to break it ${body.length} ways. ${body.filter(b => b.passed).length} were handled.`;
  $('bad').append(...body.map(b => {
    const reply = b.response.replaceAll('_', ' ');
    return el('li', [b.input, el('span', reply[0].toUpperCase() + reply.slice(1))], b.passed ? '' : 'failed');
  }));
}

async function start() {
  startStory();
  startAttack();
  const [report, research, options, bad] = await Promise.all(
    ['/quality-report', '/research-question', '/options', '/bad-inputs'].map(get));
  total = report.body.files.find(f => f.file === 'patients.csv').kept;
  showReport(report.body);
  showBadInputs(bad);
  startAsk(options.body);

  const answer = new Answer('dots', 'caption', 'hero-refused', 'steps');
  answer.field.fill(total);
  if (research.body.status !== 'ok') return answer.refuse(research.body.reason);
  await wait(still ? 0 : 700);
  answer.showSteps(research.body.steps);       // ends on the answer, and stays there
}
start();
