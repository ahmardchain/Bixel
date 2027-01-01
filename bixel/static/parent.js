// Show the chosen photo, and say what is happening while a form is working.
const photo = document.querySelector('.photo');
photo.querySelector('input').onchange = e => {
  const file = e.target.files[0], img = photo.querySelector('img');
  img.hidden = !file;
  if (file) img.src = URL.createObjectURL(file);
  if (file) img.onload = () => effects.landed(photo);
  photo.querySelector('span').textContent = file ? 'Use a different photo' : 'Photograph a workbook page';
};
document.querySelectorAll('form[data-busy]').forEach(f => f.addEventListener('submit', () => {
  const b = f.querySelector('button');
  b.textContent = f.dataset.busy; b.disabled = true;
}));
addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
