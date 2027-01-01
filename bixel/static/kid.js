// Child's page: answer by typing, tapping or speaking; hear anything read aloud.
let player = null;
async function say(text) {
  try {
    const r = await fetch('/api/tts?text=' + encodeURIComponent(text.slice(0, 1800)));
    if (r.status === 200) {
      const url = URL.createObjectURL(await r.blob());
      if (player) player.pause();
      player = new Audio(url); player.play(); return;
    }
  } catch (e) {}
  if ('speechSynthesis' in window) {  // fallback: the browser's own voice
    speechSynthesis.cancel(); speechSynthesis.speak(new SpeechSynthesisUtterance(text));
  }
}
document.querySelectorAll('.read').forEach(b => b.onclick = () => say(b.dataset.say));

function show(card, res) {
  card.classList.remove('right', 'wrong');
  card.classList.add(res.correct ? 'right' : 'wrong');
  const heard = res.transcript ? `I heard "${res.transcript}". ` : '';
  card.querySelector('.result').textContent = heard + res.feedback;
  if (!res.retry) card.querySelectorAll('form, .choices, .mic').forEach(x => x.remove());
  say(res.feedback);
  if (res.lesson_done) setTimeout(() => document.getElementById('done').classList.remove('hidden'), 1200);
}

async function send(card, text) {
  const r = await fetch('/api/answer', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({qid: card.dataset.qid, text})});
  show(card, await r.json());
}

document.querySelectorAll('.q').forEach(card => {
  const f = card.querySelector('form.answer');
  if (f) f.onsubmit = e => { e.preventDefault(); const v = f.a.value.trim(); if (v) send(card, v); };
  card.querySelectorAll('.choice').forEach(b => b.onclick = () => send(card, b.dataset.val));
  const mic = card.querySelector('.mic');
  if (!mic) return;
  let rec = null, chunks = [];
  mic.onclick = async () => {
    if (rec && rec.state === 'recording') { rec.stop(); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({audio: true}); }
    catch (e) { card.querySelector('.result').textContent = 'Microphone not allowed. You can type instead.'; return; }
    rec = new MediaRecorder(stream); chunks = [];
    rec.ondataavailable = e => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach(t => t.stop());
      mic.classList.remove('on'); mic.textContent = '🎤 Say it';
      const fd = new FormData();
      fd.append('qid', card.dataset.qid);
      fd.append('audio', new Blob(chunks, {type: rec.mimeType || 'audio/webm'}), 'answer.webm');
      chunks = [];
      card.querySelector('.result').textContent = 'Listening...';
      const r = await fetch('/api/answer-voice', {method: 'POST', body: fd});
      show(card, await r.json());
    };
    rec.start(); mic.classList.add('on'); mic.textContent = '⏹ Stop';
    setTimeout(() => rec.state === 'recording' && rec.stop(), 8000);
  };
});
