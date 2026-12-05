import { createCampaignLayer } from "./campaign_scene.js";

const WIDTH = 1440;
const HEIGHT = 810;

let phaserPromise;

export function loadPhaser() {
  phaserPromise ??= new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "/vendor/phaser.min.js";
    script.onload = () => resolve(window.Phaser);
    script.onerror = () => {
      script.remove();
      phaserPromise = null;
      reject(new Error("地图引擎加载失败。"));
    };
    document.head.append(script);
  });
  return phaserPromise;
}

export async function createTransportScene(parent, read, select, openReceipt) {
  const Phaser = await loadPhaser();
  if (!parent.isConnected) return null;
  const data = read();
  const bridgeOrigin = pixel(data.bridge_point);
  let scene;
  let prologue;
  let campaign;
  let graphics;
  let bridge;
  let dragging = false;
  let candidate = "";
  let previousPort = "";
  let boat;
  let boatDestination = "";
  const lamps = new Map();
  const deliveries = new Map();

  function pixel(point) {
    return new Phaser.Math.Vector2(point[0] * WIDTH / 100, point[1] * HEIGHT / 100);
  }

  function destination(key) {
    return pixel(data.places[data.cargo[key].destination].point);
  }

  function drawBridge(target, preview) {
    const angle = Phaser.Math.Angle.BetweenPoints(bridgeOrigin, target);
    const distance = Phaser.Math.Distance.BetweenPoints(bridgeOrigin, target);
    bridge.setRotation(angle).setDisplaySize(distance, 26).setAlpha(preview ? 0.62 : 1);
  }

  function dashed(from, to, color) {
    graphics.lineStyle(3, color, 0.9);
    const length = Phaser.Math.Distance.BetweenPoints(from, to);
    const line = new Phaser.Geom.Line(from.x, from.y, to.x, to.y);
    for (let distance = 0; distance < length; distance += 18) {
      const left = Phaser.Geom.Line.GetPoint(line, distance / length);
      const right = Phaser.Geom.Line.GetPoint(line, Math.min(1, (distance + 10) / length));
      graphics.lineBetween(left.x, left.y, right.x, right.y);
    }
  }

  function redraw() {
    if (!scene) return;
    const model = read();
    prologue.setVisible(!model.campaign);
    campaign.draw(model.campaignMap || null);
    if (model.campaign) return;
    const latest = model.state;
    const flags = latest.flags;
    const port = flags.bridge || "";
    graphics.clear();
    if (!dragging) {
      const target = port ? destination(port) : {x: bridgeOrigin.x + 125, y: bridgeOrigin.y};
      if (previousPort !== port && previousPort !== "" && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
        scene.tweens.killTweensOf(bridge);
        scene.tweens.add({targets: bridge, rotation: Phaser.Math.Angle.BetweenPoints(bridgeOrigin, target), duration: 220});
        bridge.setDisplaySize(Phaser.Math.Distance.BetweenPoints(bridgeOrigin, target), 26).setAlpha(1);
      } else drawBridge(target, false);
      previousPort = port;
    }
    if (model.selected && !port) dashed(bridgeOrigin, destination(model.selected), 0xffe1a1);
    const landing = flags.boat_landing || (model.state.berth === "open" && flags.apprentice === "accept" ? model.berth : model.landing);
    if (["both", "one_way"].includes(flags.pilot)) {
      dashed(pixel(model.boat_point), pixel(model.places[landing].point), 0x95c8d3);
    }
    const nextBoat = flags.boat_loaded || flags.received ? flags.received && latest.location === model.origin && flags.pilot === "both" ? "" : landing : "";
    if (nextBoat !== boatDestination) {
      boatDestination = nextBoat;
      const target = pixel(nextBoat ? model.places[nextBoat].point : model.boat_point);
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) boat.setPosition(target.x, target.y);
      else {
        scene.tweens.killTweensOf(boat);
        scene.tweens.add({targets: boat, ...target, duration: 550, ease: "Sine.InOut"});
      }
    }
    const currentCargo = new Map();
    for (const event of latest.history) {
      if (event.night !== latest.night + 1 || event.kind !== "delivery") continue;
      const key = event.cargo_id;
      const amount = key === model.boat_cargo ? event.units : 1;
      currentCargo.set(key, (currentCargo.get(key) || 0) + amount);
    }
    for (const [key, sprites] of deliveries) {
      if (currentCargo.has(key)) continue;
      sprites.forEach(sprite => sprite.destroy());
      deliveries.delete(key);
    }
    for (const [key, amount] of currentCargo) {
      if (!scene.textures.exists(`cargo-${key}`)) continue;
      const sprites = deliveries.get(key) || [];
      const target = destination(key);
      const source = pixel(model.places[model.origin].point);
      while (sprites.length < amount) {
        const x = target.x + 18 + sprites.length * 25;
        const y = target.y + 30;
        const instant = matchMedia("(prefers-reduced-motion: reduce)").matches;
        const cargo = scene.add.image(instant ? x : source.x, instant ? y : source.y, `cargo-${key}`).setDisplaySize(30, 30);
        prologue.add(cargo);
        if (!instant) scene.tweens.add({targets: cargo, x, y, duration: 420, ease: "Sine.Out"});
        sprites.push(cargo);
      }
      deliveries.set(key, sprites);
    }
    const lights = [[flags.prepared, model.landing], [flags.clinic_light, model.cargo[model.boat_cargo].destination]];
    for (const [active, place] of lights) {
      const pt = pixel(model.places[place].point);
      if (scene.textures.exists("lamp") && !lamps.has(place)) {
        const lamp = scene.add.image(pt.x, pt.y - 20, "lamp").setDisplaySize(21, 29);
        prologue.add(lamp);
        lamps.set(place, lamp);
      }
      lamps.get(place)?.setVisible(Boolean(active));
      if (!active) continue;
      graphics.fillStyle(0xffc15c, 0.24).fillCircle(pt.x, pt.y - 10, 36);
      graphics.fillStyle(0xffdb8d, 0.95).fillCircle(pt.x, pt.y - 10, 8);
    }
  }

  const game = new Phaser.Game({
    type: Phaser.AUTO, parent, width: WIDTH, height: HEIGHT,
    transparent: true, banner: false, audio: {noAudio: true},
    scale: {mode: Phaser.Scale.FIT, autoCenter: Phaser.Scale.CENTER_BOTH},
    scene: {
      preload() {
        if (data.art) this.load.image("map", data.art);
        if (data.sprite_art?.lamp) this.load.image("lamp", data.sprite_art.lamp);
        for (const [key, url] of Object.entries(data.sprite_art || {})) {
          if (!["bridge", "boat", "lamp"].includes(key)) this.load.image(`cargo-${key}`, url);
        }
        if (data.sprite_art?.bridge) this.load.image("board", data.sprite_art.bridge);
        if (data.sprite_art?.boat) this.load.image("boat", data.sprite_art.boat);
      },
      create() {
        scene = this;
        this.game.canvas.setAttribute("aria-hidden", "true");
        if (this.textures.exists("map")) this.add.image(WIDTH / 2, HEIGHT / 2, "map").setDisplaySize(WIDTH, HEIGHT);
        graphics = this.add.graphics();
        if (!this.textures.exists("board") || !this.textures.exists("boat")) {
          const shapes = this.make.graphics({add: false});
          if (!this.textures.exists("board")) {
            shapes.fillStyle(0xc59765).fillRoundedRect(0, 0, 128, 24, 4).generateTexture("board", 128, 24);
          }
          if (!this.textures.exists("boat")) {
            shapes.clear().fillStyle(0x9a723f).fillEllipse(48, 16, 96, 32).generateTexture("boat", 96, 32);
          }
          shapes.destroy();
        }
        bridge = this.add.image(bridgeOrigin.x, bridgeOrigin.y, "board").setOrigin(0, 0.5).setInteractive({useHandCursor: true});
        const start = pixel(data.boat_point);
        boat = this.add.image(start.x, start.y, "boat").setDisplaySize(105, 38);
        prologue = this.add.container(0, 0, [graphics, bridge, boat]);
        campaign = createCampaignLayer(Phaser, this, pixel, openReceipt);
        this.input.setDraggable(bridge);
        this.input.on("dragstart", () => {
          const model = read();
          dragging = !model.campaign && !model.state.flags.bridge && Boolean(model.commands.commit);
        });
        this.input.on("drag", pointer => {
          if (!dragging) return;
          candidate = Object.keys(read().cargo).sort((a, b) =>
            Phaser.Math.Distance.BetweenPoints(pointer, destination(a)) - Phaser.Math.Distance.BetweenPoints(pointer, destination(b)))[0];
          drawBridge(destination(candidate), true);
        });
        this.input.on("dragend", () => {
          if (dragging && candidate) select(candidate);
          dragging = false;
          candidate = "";
          redraw();
        });
        redraw();
      },
    },
  });
  return {draw: redraw, replay() { campaign?.replay(); }, destroy() { game.destroy(true); scene = null; }};
}
