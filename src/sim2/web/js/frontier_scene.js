import { loadPhaser } from "./transport_scene.js";

const W = 1000;
const H = 670;
const colors = { reed: 0x8d9e61, mist: 0x748c9e, salt: 0xb68b65, high: 0x9295a6 };

export async function createFrontierScene(host, read) {
  const Phaser = await loadPhaser();
  if (!host.isConnected) return null;
  let paint;
  function tree(g, x, y, s) {
    g.fillStyle(0x302e24).fillRect(x - 2, y, 4, s * 0.5);
    g.fillStyle(0x263f37).fillTriangle(x, y - s, x - s * .7, y + 7, x + s * .7, y + 7);
    g.fillStyle(0x3c5846).fillTriangle(x, y - s, x - s * .7, y + 7, x + 1, y + 3);
  }
  const game = new Phaser.Game({
    type: Phaser.CANVAS, parent: host, width: W, height: H, banner: false, audio: { noAudio: true },
    scene: {
      create() {
        const g = this.add.graphics();
        const layout = new Phaser.Math.RandomDataGenerator(["valley"]);
        const grain = Array.from({length: 290}, () => [layout.between(0, W), layout.between(15, H), layout.between(5, 38)]);
        paint = () => {
          const {towns, regions, actor} = read();
          g.clear().fillGradientStyle?.(0x1c3030, 0x394639, 0x536448, 0x243b37);
          g.fillStyle(0x344941).fillRect(0, 0, W, H);
          g.fillStyle(0x627052, .65).fillEllipse(600, 320, 1180, 660);
          g.fillStyle(0x778266, .24).fillEllipse(730, 105, 770, 250);
          g.fillStyle(0x283b38, .8).fillEllipse(178, 5, 630, 400);
          for (const [x, y, s] of grain) {
            if (x > 420 && y > 145 && y < 460) {
              g.lineStyle(1, 0xbbc190, .36).lineBetween(x, y, x + s, y + 1);
            } else if (s < 17) {
              tree(g, x, y, s);
            }
          }
          const water = new Phaser.Curves.Spline([
            new Phaser.Math.Vector2(310, -40), new Phaser.Math.Vector2(207, 150),
            new Phaser.Math.Vector2(306, 290), new Phaser.Math.Vector2(290, 450),
            new Phaser.Math.Vector2(335, 710),
          ]).getPoints(44);
          g.lineStyle(68, 0x304e4d).strokePoints(water);
          g.lineStyle(48, 0x54797a).strokePoints(water);
          g.lineStyle(32, 0x698f8d, .7).strokePoints(water.map(p => ({x:p.x + 3,y:p.y})));
          const worldNodes = {...towns, ...regions};
          for (const region of Object.values(regions)) {
            const origin = worldNodes[region.parent] || towns[region.town];
            g.lineStyle(3, 0xd1bd81, .7).lineBetween(origin.point[0]*W, origin.point[1]*H, region.point[0]*W, region.point[1]*H);
          }
          for (const [key, node] of Object.entries(worldNodes)) {
            const [x, y] = [node.point[0] * W, node.point[1] * H];
            const active = key === (actor.region || actor.town);
            g.fillStyle(0x142c26, .7).fillEllipse(x, y + 5, 94, 41);
            if (towns[key]) {
              for (const [dx, dy] of [[-21, 4], [6, 3], [17,-13], [-6,-18]]) {
                g.fillStyle(0xdcc59b).fillRect(x+dx-8, y+dy-8, 17, 12);
                g.fillStyle(0x805843).fillTriangle(x+dx-11, y+dy-7, x+dx, y+dy-20, x+dx+11, y+dy-7);
              }
              if (node.canal) g.lineStyle(3, 0xa2d2cc).lineBetween(x-25, y+17, x+22, y+17);
            } else {
              g.fillStyle(colors[node.biome], .85).fillEllipse(x, y, 68, 36);
              g.fillStyle(0xf2d283).fillCircle(x, y-3, node.camp ? 8 : 4);
            }
            if (active) g.lineStyle(2, 0xf5d37e).strokeEllipse(x, y + 2, 86, 51);
          }
          if (actor.fight) {
            const colors = {curl: 0x9f8065, veil: 0x8facc6, shift: 0xcea7d8, lantern: 0xe9b46e};
            const tone = colors[actor.fight.stance] || 0xc9d09b;
            g.fillStyle(0x172a27, .94).fillRoundedRect(270, 140, 480, 350, 29);
            g.fillStyle(0x41594d).fillEllipse(512, 394, 240, 41);
            g.fillStyle(tone, actor.fight.stance === "veil" ? .48 : 1);
            if (actor.fight.stance === "veil" || actor.fight.beast.includes("蛾")) {
              g.fillEllipse(475, 305, 114, 117).fillEllipse(560, 305, 114, 117).fillEllipse(515, 328, 45, 120);
            } else {
              g.fillEllipse(518, 338, 176, 117).fillEllipse(568, 315, 86, 70);
            }
            g.fillStyle(0xf7df8e).fillCircle(573, 312, 7);
          }
        };
        paint();
      },
    },
  });
  return { refresh: () => paint?.(), destroy: () => game.destroy(true) };
}
