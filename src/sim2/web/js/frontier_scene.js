import { loadPhaser } from "./transport_scene.js";

const W = 1000;
const H = 670;
const tones = { reed:0xc0b17a, mist:0x9cb7b7, salt:0xdab185, high:0xc3b5c0 };
const roadTints = {open:0xb5a37a, active:0xe3b976, guarded:0xbcd39d, contested:0xe5a078};

function polygon(g, tone, points, alpha = 1) {
  g.fillStyle(tone, alpha).fillPoints(points.map(([x, y]) => ({x, y})), true);
}

function tree(g, x, y, height, tint) {
  g.fillStyle(0x0f241d, .56).fillEllipse(x + 4, y + 4, height * 1.1, height * .44);
  g.lineStyle(2, 0x6a6550, .8).lineBetween(x, y, x, y - height / 2);
  for (let stage = 0; stage < 3; stage++) {
    const top = y - height + stage * height * .19;
    const wide = height * (.16 + stage * .072);
    g.fillStyle(tint).fillTriangle(x, top, x - wide, top + height * .61, x + wide, top + height * .62);
    g.lineStyle(.8, 0x8c956e, .32).lineBetween(x, top, x - wide, top + height * .61);
  }
}

function house(g, x, y, scale, market) {
  const w = 18 * scale;
  const h = 9 * scale;
  g.fillStyle(0x171e18, .75).fillEllipse(x + 6, y + 7, w * 2, h * 1.25);
  polygon(g, 0xc19e78, [[x-w,y-h],[x+w,y-h],[x+w,y+h],[x-w,y+h]]);
  polygon(g, 0x6e503c, [[x+w,y-h],[x+w*1.42,y-h*1.55],[x+w*1.42,y+h*.38],[x+w,y+h]]);
  polygon(g, market ? 0x71504e : 0x925947, [[x-w*1.16,y-h],[x,y-h*2.3],[x+w*1.16,y-h]]);
  polygon(g, market ? 0x99715a : 0xb97455, [[x,y-h*2.3],[x+w*.49,y-h*2.7],[x+w*1.45,y-h*1.63],[x+w*1.16,y-h]]);
  g.fillStyle(0x563c33).fillRect(x - 2 * scale, y, 4 * scale, h);
  g.fillStyle(0xebbc76).fillRect(x - w*.66, y - h*.34, 4 * scale, 4 * scale);
}

function landscape(g, Phaser, flora) {
  g.fillStyle(0x344b40).fillRect(0, 0, W, H);
  g.fillStyle(0x54664e, .73).fillEllipse(610, 371, 1150, 630);
  g.fillStyle(0x7a7659, .24).fillEllipse(740, 503, 810, 420);
  const ridges = [
    [[-60,101],[86,54],[158,124],[294,38],[407,111],[536,7],[681,79],[808,17],[1070,155]],
    [[-80,199],[71,142],[165,192],[295,110],[373,180],[577,94],[698,150],[863,66],[1100,184]],
    [[-79,271],[91,194],[183,249],[309,178],[394,237],[512,190],[718,209],[907,130],[1090,249]],
  ];
  ridges.forEach((ridge, i) => {
    polygon(g, [0x2b3f37,0x3e5144,0x536052][i], [[-90,-5],[1100,-5],...ridge.slice().reverse()]);
    g.lineStyle(1.5, 0xb5bb92, .22).strokePoints(ridge.map(([x,y]) => ({x,y})));
  });
  for (const dot of flora) {
    if (dot.forest) tree(g, dot.x, dot.y, dot.size, dot.tint);
    else g.lineStyle(1, dot.tint, .30).lineBetween(dot.x, dot.y, dot.x + dot.size * .6, dot.y - dot.size * .16);
  }
  const river = new Phaser.Curves.Spline([[351,-32],[290,107],[387,228],[275,356],[303,483],[363,710]]
    .map(([x,y]) => new Phaser.Math.Vector2(x,y))).getPoints(85);
  g.lineStyle(61, 0x323d32).strokePoints(river);
  g.lineStyle(55, 0x8f8f68,.44).strokePoints(river);
  g.lineStyle(44, 0x315d59).strokePoints(river);
  g.lineStyle(29, 0x4b817a,.72).strokePoints(river.map(p => ({x:p.x + 5,y:p.y})));
  g.lineStyle(1, 0xc7d6ac,.50).strokePoints(river.map(p => ({x:p.x - 11,y:p.y})));
  for (const p of river.filter((_, i) => i % 5 === 0)) {
    g.lineStyle(1, 0x9ec1a0, .56).lineBetween(p.x - 6, p.y, p.x + 15, p.y - 3);
  }
  g.lineStyle(6, 0xc2ad80).lineBetween(226, 345, 317, 340);
  g.lineStyle(1.5, 0x645246).lineBetween(226, 341, 317, 336);
  g.lineStyle(1.5, 0x645246).lineBetween(226, 348, 317, 343);
  g.lineStyle(1, 0xd3ba82,.48).strokeRect(12, 12, W - 24, H - 24);
  g.lineStyle(1, 0x222d25,.78).strokeRect(18, 18, W - 36, H - 36);
}

function drawSite(g, node, town, active) {
  const x = node.point[0]*W;
  const y = node.point[1]*H;
  if (active) {
    g.fillStyle(0xffd68b,.13).fillEllipse(x,y,137,76);
    g.lineStyle(1,0xffd68b,.72).strokeEllipse(x,y,113,62);
  }
  if (town) {
    const buildings = [[-18,7,.78],[13,10,.92],[-4,-14,.62],[37,-7,.70],[-40,14,.61],[26,-25,.55]];
    const count = Math.min(buildings.length, 2 + Math.floor(node.households / 3));
    for (const [index, [dx, dy, size]] of buildings.slice(0, count).entries()) house(g,x+dx,y+dy,size,index === 0);
    if (node.canal) g.lineStyle(3,0x8fb6a6).lineBetween(x-32,y+24,x+31,y+19);
    return;
  }
  const tone = tones[node.biome] || 0xc9b786;
  g.fillStyle(0x182d28,.8).fillEllipse(x,y+6,80,31);
  if (node.camp) polygon(g,tone,[[x-16,y+8],[x,y-18],[x+16,y+8]]);
  else if (node.biome === "high") polygon(g,tone,[[x-25,y+9],[x-10,y-10],[x-2,y-4],[x+11,y-24],[x+29,y+9]]);
  else {
    g.lineStyle(2,tone,.85);
    for (let i = -2; i <= 2; i++) g.lineBetween(x+i*8,y+7,x+i*9+2,y-12-(i%2)*5);
    g.fillStyle(tone,.64).fillEllipse(x,y+6,42,6);
  }
}

function drawArena(g, tone, x, y) {
  g.fillStyle(0x142720).fillRect(0,0,W,H);
  g.fillStyle(tone,.12).fillEllipse(x,y-118,840,486);
  g.fillStyle(tone,.12).fillEllipse(x,y-109,540,401);
  g.fillStyle(tone,.14).fillCircle(x+176,y-158,72);
  for (let i = 0; i < 3; i++) {
    polygon(g,[0x35493a,0x263d31,0x20362b][i],[[0,436+i*29],[0,280+i*32],
      [138,228+i*52],[238,284+i*39],[353,256+i*61],[465,313+i*37],[632,250+i*53],
      [762,282+i*60],[877,218+i*49],[1000,278+i*41],[1000,520+i*60]]);
  }
  g.fillStyle(0x263d33).fillEllipse(x, y+144,1110,279);
  g.fillStyle(tone,.13).fillEllipse(x,y+110,642,151);
  for (let i = 0; i < 39; i++) {
    const px = 29 + (i*93)%950, py = 504 + (i*29)%112;
    const height = 7 + (i*31)%48;
    g.lineStyle(2,i%5===0 ? tone : 0x779177,.30).lineBetween(px,py,px-6,py-height);
    if (i%5 === 0) g.fillStyle(tone,.38).fillEllipse(px-6,py-height,6,13);
  }
}

function drawBeast(g, fight, backdrop) {
  const tone = tones[fight.biome] || tones.reed;
  const x = 510, y = 354;
  const veiled = fight.stance === "veil";
  const curled = ["curl","shell"].includes(fight.stance);
  if (backdrop) drawArena(g, tone, x, y);
  g.fillStyle(0x070f0d,.62).fillEllipse(x+18,y+95,438,62);
  if (fight.biome === "mist") {
    const wing = [[0,4],[24,-64],[87,-103],[152,-115],[191,-89],[177,-54],[139,-22],[101,-2],
      [125,21],[117,53],[97,75],[63,75],[39,57],[19,38]];
    const ribs = [[[17,0],[68,-51],[108,-84],[159,-98]], [[14,3],[76,-25],[136,-47],[173,-71]],
      [[16,8],[57,11],[95,26],[112,45]], [[17,11],[44,31],[64,57],[83,69]]];
    for (const side of [-1,1]) {
      const reflect = ([dx,dy]) => [x + dx * side,y + dy];
      const alpha = veiled ? .5 : 1;
      polygon(g, 0x283e43, wing.map(reflect), alpha);
      polygon(g, tone, [[9,3],[37,-58],[98,-94],[154,-104],[179,-85],[162,-58],[108,-30],[57,-9]].map(reflect), alpha * .8);
      polygon(g, 0x687b83, [[8,8],[66,2],[98,17],[114,39],[100,63],[67,70],[40,52]].map(reflect), alpha * .92);
      for (const line of ribs) {
        g.lineStyle(1.7, 0xe2dcc0, alpha * .58).strokePoints(line.map(reflect).map(([px,py]) => ({x:px,y:py})));
      }
      for (const [dx,dy,radius] of [[133,-68,16],[99,-55,8],[71,-34,5],[88,39,12],[58,23,5]]) {
        const [px,py] = reflect([dx,dy]);
        g.fillStyle(0x324c50,alpha).fillCircle(px,py,radius);
        g.lineStyle(2,0xced7b9,alpha * .8).strokeCircle(px,py,radius-2);
        g.fillStyle(0xece4bc,alpha * .78).fillEllipse(px-2*side,py-2,radius*.8,radius*1.12);
      }
      g.lineStyle(1.4,0xabbaa3,.9).lineBetween(x+side*5,y-38,x+side*28,y-69);
    }
    g.fillStyle(0x253b3c).fillEllipse(x,y+11,28,102);
    for (let segment = 0; segment < 6; segment++) {
      g.fillStyle(segment % 2 ? 0x8e9d8b : 0x657a75,.82).fillEllipse(x,y-5+segment*9,24-segment*2,5);
    }
    g.fillStyle(0x526f6c).fillEllipse(x,y-26,36,40);
    g.fillStyle(0xf5d286).fillCircle(x-7,y-31,4).fillCircle(x+7,y-31,4);
  } else if (fight.biome === "salt") {
    g.fillStyle(0x84765a).fillEllipse(x + 19,y+59,309,70);
    g.fillStyle(0xa16e51).fillCircle(x-28,y-8,116);
    for (let i = 0; i < 4; i++) {
      g.lineStyle(7-i,tones.salt,.60).strokeCircle(x-16+i*7,y-12+i*7,90-i*20);
    }
    if (!curled) {
      g.fillStyle(tone).fillEllipse(x+136,y+34,79,69);
      g.lineStyle(4,tone).lineBetween(x+144,y+9,x+156,y-47);
      g.lineStyle(4,tone).lineBetween(x+129,y+7,x+124,y-39);
      g.fillStyle(0xfee389,.19).fillCircle(x+155,y-47,29);
      g.fillStyle(0xfee389).fillCircle(x+155,y-47,8);
    }
  } else if (fight.biome === "high") {
    const wings = [[-190,-82],[-63,-111],[-15,-62],[34,-79],[149,-147],[117,-41],[159,-49],[85,7],[52,15],[38,73],[-11,105],[-22,48],[-97,19],[-146,-28]];
    polygon(g,tone,wings.map(([dx,dy])=>[x+dx,y+dy]));
    polygon(g,0x756b75,[[-169,-77],[-53,-90],[17,-54],[96,-84],[68,3],[10,59],[-5,-12]].map(([dx,dy])=>[x+dx,y+dy]));
    polygon(g,0xeaca89,[[x+32,y-26],[x+102,y-6],[x+39,y+8]]);
    g.fillStyle(0x2d3b34).fillCircle(x+46,y-27,7);
  } else {
    g.fillStyle(0x8c775c).fillEllipse(x-7,y+20,curled ? 242:292,curled ? 209:158);
    g.fillStyle(tone,.73).fillEllipse(x-21,y-5,214,132);
    for (let i = 0; i < 9; i++) {
      const px = x-99+i*22, prong = 34-Math.abs(4-i)*4;
      polygon(g,i%2 ? 0x927c55 : 0xc0a873,[[px,y-44],[px-16,y-63-prong],[px+17,y-46]]);
    }
    if (curled) {
      g.fillStyle(0x655342).fillEllipse(x+45,y+44,89,66);
      polygon(g,0xc1a976,[[x+27,y+32],[x+19,y-5],[x+55,y+24]]);
      g.fillStyle(0xb7956f).fillEllipse(x+79,y+58,73,43);
      g.fillStyle(0x513e32).fillEllipse(x+105,y+56,16,14);
      g.lineStyle(2,0xe7c58a,.85).lineBetween(x+69,y+41,x+82,y+42);
    } else {
      polygon(g,0x685543,[[x-77,y+35],[x-88,y+108],[x-50,y+108],[x-38,y+52]]);
      polygon(g,0x685543,[[x+52,y+37],[x+67,y+108],[x+96,y+108],[x+99,y+44]]);
      g.fillStyle(0xb59469).fillEllipse(x+119,y+13,118,100);
      polygon(g,tone,[[x+78,y-19],[x+71,y-71],[x+118,y-26]]);
      g.fillStyle(0xf4d88b).fillCircle(x+144,y-6,6);
    }
    for(let i=0;i<8;i++) {
      const row = i%3;
      g.lineStyle(2,0x544b3c,.45).lineBetween(x-95+i*22,y-38+row*19,x-81+i*22,y-26+row*18);
    }
  }
}

function drawTrailhead(g, flora) {
  g.fillStyle(0x273d32).fillRect(0,0,W,H);
  g.fillStyle(0x758054,.65).fillEllipse(540,363,967,451);
  g.fillStyle(0x487370).fillEllipse(32,526,620,224);
  g.lineStyle(3,0x96ab84,.54).strokeEllipse(32,526,620,224);
  for (const {x,y,size,tint} of flora) {
    if (x < 278 && y > 420 && y < 590) continue;
    g.lineStyle(1,tint,.54).lineBetween(x,y,x-4,y-size);
  }
  const near = [[494,646],[430,552],[335,510],[293,452],[291,415]];
  const far = [[494,646],[535,545],[587,444],[653,379],[700,330]];
  for (const [points, tone] of [[near,0xcaba87],[far,0xdfac75]]) {
    const path = points.map(([x,y]) => ({x,y}));
    g.lineStyle(13,0x25362d,.76).strokePoints(path);
    g.lineStyle(3,tone,.79).strokePoints(path);
    for (const [x,y] of points.slice(1)) {
      g.fillStyle(tone,.71).fillEllipse(x-9,y+4,6,12).fillEllipse(x+4,y-4,6,12);
    }
  }
  g.lineStyle(1,0xd3ba82,.48).strokeRect(12,12,W-24,H-24);
}

function drawSaltFlats(g, flora) {
  g.fillStyle(0x344644).fillRect(0, 0, W, H);
  g.fillStyle(0xe3b17c, .18).fillEllipse(700, 179, 784, 170);
  polygon(g, 0x3b514b, [[0,298],[133,202],[212,229],[363,125],[439,178],[528,151],[681,224],[811,136],[1000,229],[1000,440],[0,438]]);
  polygon(g, 0x697060, [[0,302],[172,248],[267,283],[399,206],[467,256],[531,241],[686,271],[805,236],[1000,288],[1000,438],[0,438]]);
  polygon(g, 0xa69774, [[0,323],[214,290],[412,311],[600,293],[812,317],[1000,285],[1000,H],[0,H]]);
  polygon(g, 0xc1ab83, [[0,522],[133,434],[318,407],[459,366],[609,368],[721,398],[1000,334],[1000,H],[0,H]]);
  for (const [x,y,w,h] of [[105,401,289,51],[747,351,302,37],[884,508,393,83],[398,617,355,102]]) {
    g.fillStyle(0xe5c991, .44).fillEllipse(x,y,w+23,h+11);
    g.fillStyle(0x526d66,.91).fillEllipse(x,y,w,h);
    g.fillStyle(0x8ca096,.56).fillEllipse(x-2,y-5,w*.84,h*.48);
  }
  for (const dot of flora) {
    if (dot.y < 323) continue;
    const span = 1 + dot.size * (dot.y - 298) / 240;
    g.lineStyle(1, dot.forest ? 0x755c49 : 0xe9d0a1,.31).lineBetween(dot.x,dot.y,dot.x+span,dot.y+2);
  }
  g.lineStyle(5, 0x6e5d49,.65).strokePoints([[77,670],[174,548],[266,405],[399,347],[582,322]].map(([x,y]) => ({x,y})));
  for (const [x,y] of [[116,625],[173,551],[231,462],[266,406],[335,372],[399,347]]) {
    polygon(g,0x645b4f,[[x-13,y],[x-8,y-13],[x+8,y-14],[x+14,y-3],[x+8,y+4]]);
    g.lineStyle(1,0xe0c391,.75).lineBetween(x-8,y-13,x+8,y-14);
  }
}

function drawDepot(g, rations) {
  g.fillStyle(0x3b3328,.32).fillEllipse(273,424,117,25);
  polygon(g, 0x674d35, [[228,410],[295,408],[318,419],[247,425]]);
  g.lineStyle(5, 0x574631).lineBetween(234,421,236,376).lineBetween(292,418,293,371)
    .lineBetween(306,407,307,369).lineBetween(254,410,253,371);
  g.lineStyle(1, 0xb2976b,.9).lineBetween(233,420,236,378).lineBetween(291,418,293,375)
    .lineBetween(248,421,312,416).lineBetween(247,424,318,419);
  polygon(g, 0x7d6142, [[224,379],[269,347],[293,367],[313,384],[292,384],[271,376],[259,381],[242,379]]);
  polygon(g, 0xb59765, [[269,347],[286,344],[320,373],[313,384],[293,367]]);
  polygon(g, 0x9a794d, [[225,377],[270,354],[290,373],[278,376],[260,378],[238,377]]);
  for (let i = 0; i < 13; i++) {
    const tx = 228 + i * 6;
    const peak = Math.max(349, 379 - (31 - Math.min(31, Math.abs(269 - tx))) * .75);
    g.lineStyle(.9, i % 2 ? 0xd2b783 : 0x554533,.61).lineBetween(tx,peak,tx+3,378+(i%3)*2);
  }
  for (let bag = 0; bag < Math.min(rations, 6); bag++) {
    const x = 248 + bag * 9;
    const y = 412 + (bag % 2) * 5;
    g.fillStyle(0x433627,.63).fillEllipse(x+2,y+4,13,7);
    g.fillStyle(0xc1a475).fillEllipse(x,y,11,14);
    g.fillStyle(0x80664b).fillEllipse(x,y-6,5,3);
  }
  g.lineStyle(2,0x392b22).lineBetween(292,384,292,396);
  if (rations) {
    g.fillStyle(0xf9b65e,.17).fillCircle(292,398,24);
    g.fillStyle(0xffcd7c,.23).fillCircle(292,398,13);
  }
  g.fillStyle(rations ? 0xffd08a : 0x695d4c).fillRoundedRect(288,393,8,11,2);
}

export async function createFrontierScene(host, read) {
  const Phaser = await loadPhaser();
  if (!host.isConnected) return null;
  let paint;
  const game = new Phaser.Game({
    type:Phaser.CANVAS, parent:host, width:W, height:H, banner:false, transparent:true, audio:{noAudio:true},
    scene:{
      create() {
        const ground = this.add.graphics();
        const landmarks = this.add.graphics();
        const layout = new Phaser.Math.RandomDataGenerator(["valley-014"]);
        const flora = Array.from({length:960}, () => {
          const x = layout.between(0,W), y = layout.between(15,H);
          const forest = (x + y > 690 && y < 520) || (x < 156 && y > 165) || y < 156;
          return {x,y,forest,size:layout.between(forest ? 6 : 2,forest ? 27 : 16),
            tint:layout.pick(forest ? [0x263c31,0x334c37,0x455a3f,0x516043] : [0xa7ad7d,0x303c2e,0x777a54])};
        });
        landscape(ground, Phaser, flora);
        paint = () => {
          const {view, mode, hasArt, hasBeast} = read();
          const {towns, regions, actor, shipments, turn, road_charters, roadworks} = view;
          const nodes = {...towns,...regions};
          landmarks.clear();
          ground.setVisible(mode === "atlas" && !hasArt);
          if (mode === "battle") {
            if (!hasBeast) drawBeast(landmarks, actor.fight, !hasArt);
            else landmarks.fillStyle(0x101712, .44).fillEllipse(510, 457, 330, 38);
            return;
          }
          if (mode === "field") {
            const site = regions[actor.region];
            if (!hasArt) {
              if (site.biome === "salt") drawSaltFlats(landmarks, flora);
              else drawTrailhead(landmarks, flora);
            }
            if (site.depot) drawDepot(landmarks, site.depot.stock.ration || 0);
            return;
          }
          if (mode !== "atlas") return;
          for (const road of road_charters) {
            const [a, b] = road.towns.map(key => towns[key].point);
            const endpoints = [a[0] * W, a[1] * H, b[0] * W, b[1] * H];
            const maintained = roadworks?.[road.id]?.active;
            landmarks.lineStyle(9, 0x24342a, .82).lineBetween(...endpoints);
            landmarks.lineStyle(road.status === "open" && !maintained ? 2 : 4,
              maintained && road.status === "open" ? 0xdfc696 : roadTints[road.status], .82).lineBetween(...endpoints);
            if (road.term) {
              const x = (a[0] + b[0]) * W / 2, y = (a[1] + b[1]) * H / 2 - 20;
              landmarks.lineStyle(2, 0x252d23).lineBetween(x - 17, y - 12, x - 17, y + 11);
              polygon(landmarks, roadTints[road.status], [[x-17,y-13],[x+3,y-9],[x-17,y-4]]);
            }
          }
          for (const region of Object.values(regions)) {
            const origin = nodes[region.parent] || towns[region.town];
            landmarks.lineStyle(1.4,0xe5c68d,.72)
              .lineBetween(origin.point[0]*W,origin.point[1]*H,region.point[0]*W,region.point[1]*H);
          }
          for (const [key,node] of Object.entries(nodes)) {
            drawSite(landmarks,node,Boolean(towns[key]),key === (actor.region || actor.town));
          }
          for (const cargo of shipments.filter(row => row.status === "transit")) {
            const origin = towns[cargo.origin].point, destination = towns[cargo.destination].point;
            const p = .12 + .76 * (1 - (cargo.due - turn) / cargo.turns);
            const x = W * (origin[0] + (destination[0] - origin[0]) * p);
            const y = H * (origin[1] + (destination[1] - origin[1]) * p);
            const tint = cargo.guarded ? 0xbdcc92 : 0xf3c77c;
            landmarks.lineStyle(2, tint, .62).lineBetween(origin[0]*W,origin[1]*H,destination[0]*W,destination[1]*H);
            landmarks.fillStyle(0x1b2923).fillCircle(x,y,13);
            landmarks.fillStyle(tint).fillRect(x-7,y-4,14,7).fillCircle(x-4,y+5,3).fillCircle(x+5,y+5,3);
          }
        };
        paint();
      },
    },
  });
  return {refresh:() => paint?.(), destroy:() => game.destroy(true)};
}
