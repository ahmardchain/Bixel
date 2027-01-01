// One step at a time: read the lesson, then each answer colours in part of the picture.
let player = null;
async function say(text) {
  if (player) player.pause();
  try {
    const r = await fetch('/api/tts?text=' + encodeURIComponent(text.slice(0, 1800)));
    if (r.status === 200) {
      player = new Audio(URL.createObjectURL(await r.blob()));
      await player.play();
      return;
    }
  } catch (e) { return; }
  if ('speechSynthesis' in window) {  // no Deepgram: the browser's own voice
    speechSynthesis.cancel(); speechSynthesis.speak(new SpeechSynthesisUtterance(text));
  }
}
document.querySelectorAll('[data-say]').forEach(b => b.onclick = () => say(b.dataset.say));

const learn = document.getElementById('learn');
const done = document.getElementById('done');
const cards = [...document.querySelectorAll('.q')];
const firstOpen = () => cards.find(c => !c.dataset.state);

function go(step) {
  document.querySelectorAll('.step').forEach(s => s.hidden = s !== step);
  const part = step.dataset.part;
  document.querySelectorAll('.sheet .px').forEach(p => p.classList.toggle('now', p.dataset.part === part));
  if (step !== learn) step.querySelector('h1, h2').focus({preventScroll: true});
  document.body.classList.toggle('asking', step.matches('.q'));
  const top = document.querySelector('.work').getBoundingClientRect().top;
  if (top < 0) scrollTo({top: 0});
}

function colour(part, correct) {
  document.querySelectorAll(`.sheet .px[data-part="${part}"]`).forEach((p, i) => {
    setTimeout(() => p.classList.add('on', correct ? 'pop' : 'again'), i * 22);
  });
}

// The finished picture squashes, hops and lands, and a few of its own squares fly off.
function hop() {
  const pic = document.querySelector('.sheet .drawing');
  if (!pic.animate || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  pic.animate([
    {transform: 'none'}, {transform: 'scale(1.06,.9)', offset: .18}, {transform: 'translateY(-7%) scale(.96,1.06)', offset: .45},
    {transform: 'scale(1.07,.92)', offset: .7}, {transform: 'scale(.99,1.02)', offset: .86}, {transform: 'none'},
  ], {duration: 700, easing: 'ease-in-out'});
  const box = pic.getBoundingClientRect(), size = box.width / 16, inks = [...pic.querySelectorAll('.ink')];
  for (let i = 0; i < 22; i++) {
    const bit = document.createElement('i'), side = i % 2 ? 1 : -1, far = size * (2 + Math.random() * 5);
    bit.className = 'bit';
    bit.style.cssText = `left:${box.left + box.width * (.5 + side * .3)}px;top:${box.top + box.height * .8}px;width:${size * .6}px;height:${size * .6}px;background:${inks[Math.floor(Math.random() * inks.length)].getAttribute('fill')}`;
    document.body.append(bit);
    bit.animate([
      {transform: 'none', opacity: 1}, {transform: `translate(${side * far * .6}px,${-size * (2 + Math.random() * 6)}px) rotate(${side * 120}deg)`, opacity: 1, offset: .45, easing: 'ease-in'},
      {transform: `translate(${side * far}px,${size * 3}px) rotate(${side * 260}deg)`, opacity: 0},
    ], {duration: 800 + Math.random() * 300, delay: 480, easing: 'ease-out', fill: 'backwards'}).onfinish = () => bit.remove();
  }
}

function finish() {
  const right = cards.filter(c => c.dataset.state === 'right').length;
  document.getElementById('tally').textContent = right === cards.length
    ? `All ${right} answers were right, so every square is full colour.`
    : `${right} of ${cards.length} right. The pencil-shaded part will come back for another go.`;
  const list = done.querySelector('.recap');
  list.replaceChildren(...cards.map(c => {
    const li = document.createElement('li'), q = document.createElement('span'), a = document.createElement('b');
    q.textContent = c.querySelector('h2').textContent; a.textContent = c.dataset.answer;
    li.className = c.dataset.state; li.append(q, a); return li;
  }));
  go(done);
}

function show(card, res) {
  const out = card.querySelector('.result');
  const heard = res.transcript ? `I heard "${res.transcript}". ` : '';
  if (res.retry) { out.textContent = res.feedback; return; }
  const told = res.correct || res.feedback.toLowerCase().includes(String(res.answer).toLowerCase());
  out.textContent = heard + res.feedback + (told ? '' : ` The answer is ${res.answer}.`);
  card.dataset.state = res.correct ? 'right' : 'again';
  card.dataset.answer = res.answer;
  card.querySelector('.reply').remove();
  card.querySelector('.back').remove();
  const next = card.querySelector('.next');
  next.hidden = false; next.focus({preventScroll: true});
  if (!firstOpen()) next.firstChild.textContent = 'See my picture ';
  next.onclick = () => firstOpen() ? go(firstOpen()) : (finish(), hop());
  colour(card.dataset.part, res.correct);
  say(res.feedback);
}

async function ask(card, url, options) {
  const out = card.querySelector('.result'), controls = card.querySelectorAll('.reply button, .reply input');
  out.textContent = 'Checking';
  controls.forEach(c => c.disabled = true);
  try {
    const r = await fetch(url, {method: 'POST', ...options});
    if (!r.ok) throw new Error(r.status);
    show(card, await r.json());
  } catch (e) { out.textContent = "That didn't send. Check the internet and try again."; }
  controls.forEach(c => c.disabled = false);
}
const send = (card, text) => ask(card, '/api/answer', {headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({qid: card.dataset.qid, text})});

function meter(stream, mic) {  // five squares that fill with how loud the child is speaking
  const ctx = new AudioContext(), node = ctx.createAnalyser(), squares = [...mic.querySelectorAll('.level i')];
  ctx.createMediaStreamSource(stream).connect(node);
  const wave = new Uint8Array(node.fftSize);
  const timer = setInterval(() => {
    node.getByteTimeDomainData(wave);
    const loud = Math.max(...wave.map(v => Math.abs(v - 128))) / 10;
    squares.forEach((s, i) => s.classList.toggle('on', loud > i + .5));
  }, 80);
  return () => { clearInterval(timer); ctx.close(); squares.forEach(s => s.classList.remove('on')); };
}

cards.forEach(card => {
  const form = card.querySelector('form.answer'), mic = card.querySelector('.mic');
  if (form) form.onsubmit = e => { e.preventDefault(); const v = form.a.value.trim(); if (v) send(card, v); };
  if (card.querySelector('.pad')) {
    if (matchMedia('(pointer: coarse)').matches) form.a.inputMode = 'none';  // our own number pad, so the picture stays in view
    card.querySelectorAll('.pad button').forEach(b => b.onclick = () => { if (form.a.value.length < 8) form.a.value += b.dataset.key; });
    card.querySelector('.rub').onclick = () => form.a.value = form.a.value.slice(0, -1);
  }
  card.querySelectorAll('.choice').forEach(b => b.onclick = () => send(card, b.dataset.val));
  card.querySelector('.back').onclick = () => go(learn);
  const label = mic.querySelector('span');
  let rec = null;
  mic.onclick = async () => {
    if (rec && rec.state === 'recording') { rec.stop(); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({audio: true}); }
    catch (e) { card.querySelector('.result').textContent = 'The microphone is off. You can type instead.'; return; }
    if (player) player.pause();
    const chunks = [], stopMeter = meter(stream, mic);
    rec = new MediaRecorder(stream);
    rec.ondataavailable = e => chunks.push(e.data);
    rec.onstop = () => {
      stream.getTracks().forEach(t => t.stop()); stopMeter();
      mic.classList.remove('on'); label.textContent = 'Say it';
      const body = new FormData();
      body.append('qid', card.dataset.qid);
      body.append('audio', new Blob(chunks, {type: rec.mimeType || 'audio/webm'}), 'answer.webm');
      ask(card, '/api/answer-voice', {body});
    };
    rec.start(); mic.classList.add('on'); label.textContent = 'Tap when done';
    setTimeout(() => rec.state === 'recording' && rec.stop(), 8000);
  };
});

if (learn) {
  const begun = cards.some(c => c.dataset.state), start = document.getElementById('start');
  if (begun) start.firstChild.textContent = 'Carry on colouring ';
  start.onclick = () => firstOpen() ? go(firstOpen()) : finish();
  if (!firstOpen()) finish();
}
