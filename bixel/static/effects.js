// Sakuga VFX (MIT, github.com/finktheartist/sakuga-vfx) in Bixel's own colours.
// Big effects are kept for a right answer, a finished picture and a photo landing.
window.effects = (() => {
  const fx = window.SakugaFX;
  if (!fx) return {right() {}, again() {}, finished() {}, landed() {}};
  Object.assign(fx.P, {shade: '#ffe39a', shadeDeep: '#ffc52e', line: '#1b2a49', accent: '#ffc52e', ink: '#1b2a49', sfx: ['#1b2a49', '#ffffff']});
  const small = el => Math.min(1, fx.at(el).w / 380);
  return {
    right(el) {
      const c = fx.at(el), s = small(el);
      fx.burst(c.x, c.y, {r: 84 * s, spikes: 15, life: .4});
      fx.shards(c.x, c.y, {n: 9, speed: 240, size: 8, life: .8, arc: fx.TAU, grav: 300});
      fx.sfx('don', c.x + c.w * .24, c.y - c.h * .12, {size: 130 * s, life: .9});
    },
    again(el) {
      const c = fx.at(el);
      for (const d of [-1, 1]) fx.puff(c.x + d * c.w * .4, c.y + c.h * .3, {size: 9, n: 3, vx: d * 24, vy: -10, life: .6});
    },
    finished(el) {
      const c = fx.at(el), s = small(el), floor = c.y + c.h * .42;
      fx.yutaponCubes(c.x, floor, {n: 14, speed: 300 * s, size: 15 * s, life: 1, grav: 320, spread: c.w * .3, dir: -Math.PI / 2, arc: 2.6});
      for (const d of [-1, 1]) fx.puff(c.x + d * c.w * .4, floor, {size: 14, n: 5, vx: d * 46, vy: -14, life: .9});
      fx.sfx('don', c.x + c.w * .2, c.y - c.h * .2, {size: 150 * s, life: 1.1});
      fx.later(260, () => { fx.kira(c.x - c.w * .4, c.y - c.h * .36, {r: 16, life: .9}); fx.kira(c.x + c.w * .44, c.y - c.h * .1, {r: 11, life: .8}); });
    },
    landed(el) {
      const c = fx.at(el);
      fx.yutaponCubes(c.x, c.y, {n: 10, speed: 260, size: 14, life: .7, grav: 320, spread: 60});
      for (const d of [-1, 1]) fx.puff(c.x + d * c.w * .46, c.y + c.h * .4, {size: 11, n: 4, vx: d * 34, vy: -10, life: .7});
      fx.sfx('don', c.x + c.w * .3, c.y - c.h * .4, {size: 96, life: .8});
    },
  };
})();
