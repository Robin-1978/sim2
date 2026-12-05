const colors = {
  gold: 0xf9d889, teal: 0x9cddd9, coral: 0xea936f, pale: 0xffebc2,
  idle: 0x8db5c0, shadow: 0x102b3a,
};

export function createCampaignLayer(Phaser, scene, pixel, openReceipt) {
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const stage = scene.game.canvas.parentElement;
  const layer = scene.add.container(0, 0).setVisible(false);
  const routes = scene.add.graphics();
  const highlights = scene.add.graphics();
  const vessels = scene.add.container();
  layer.add([routes, highlights, vessels]);
  let lastId = null;
  let current;
  let playbacks = [];

  function curve({from, to, via}) {
    const start = pixel(from);
    const end = pixel(to);
    const midpoint = new Phaser.Math.Vector2((start.x + end.x) / 2, (start.y + end.y) / 2);
    const waypoint = via ? pixel(via) : midpoint;
    const control = new Phaser.Math.Vector2(2 * waypoint.x - midpoint.x, 2 * waypoint.y - midpoint.y);
    return new Phaser.Curves.QuadraticBezier(start, control, end);
  }

  function paint(map) {
    routes.clear();
    highlights.clear();
    for (const sailing of map.sailings) {
      const points = curve(sailing).getPoints(32);
      routes.lineStyle(9, colors.shadow, 0.65).strokePoints(points);
      routes.lineStyle(2, sailing.player ? colors.gold : colors.teal, 0.72).strokePoints(points);
    }
    if (map.preview) {
      const points = curve(map.preview).getPoints(30);
      routes.lineStyle(3, colors.pale, 0.8);
      for (let i = 0; i + 1 < points.length; i += 2) {
        routes.lineBetween(points[i].x, points[i].y, points[i + 1].x, points[i + 1].y);
      }
    }
    for (const port of map.ports) {
      const {x, y} = pixel(port.dock || port.point);
      const lively = port.arrived || port.opened || port.activity || port.selected;
      const color = port.shortage ? colors.coral : port.opened || port.activity ? colors.gold : lively ? colors.teal : colors.idle;
      highlights.fillStyle(color, lively ? 0.17 : 0.08).fillEllipse(x, y, 86, 36);
      highlights.lineStyle(lively ? 2 : 1, color, 0.8).strokeEllipse(x, y, 64, 26);
      highlights.fillStyle(color, 0.85).fillCircle(x, y, 4);
    }
  }

  function clearShips() {
    for (const tween of playbacks) tween.remove();
    playbacks = [];
    vessels.removeAll(true);
  }

  function addShip(sailing, animate, index, onDock) {
    const path = curve(sailing);
    const color = sailing.player ? colors.gold : colors.teal;
    const wake = scene.add.graphics();
    const hull = scene.add.image(0, 0, "boat").setDisplaySize(91, 37);
    const pennant = scene.add.circle(-19, -9, 5, color).setStrokeStyle(2, colors.shadow);
    const ship = scene.add.container(0, 0, [hull, pennant])
      .setSize(93, 39).setInteractive({useHandCursor: true});
    ship.on("pointerup", () => openReceipt(sailing.id));

    const texture = `cargo-${sailing.cargoSprite}`;
    const cargo = scene.textures.exists(texture)
      ? scene.add.image(0, 0, texture).setDisplaySize(22, 22)
      : scene.add.rectangle(0, 0, 16, 15, 0xb79161).setStrokeStyle(1, colors.pale);
    const count = scene.add.text(17, 0, `×${sailing.units}`, {
      fontFamily: "sans-serif", fontSize: "15px", color: "#fff0cf",
      stroke: "#102b3a", strokeThickness: 4,
    }).setOrigin(0, 0.5);
    const dock = path.getEndPoint();
    const goods = scene.add.container(dock.x + 20, dock.y - 23, [cargo, count]).setVisible(false);
    vessels.add([wake, ship, goods]);

    function place(progress) {
      // The ending position is offshore so landed cargo remains readable.
      const head = path.getPoint(Math.min(0.94, progress));
      const direction = path.getTangent(Math.min(0.94, progress));
      ship.setPosition(head.x, head.y).setRotation(Math.atan2(direction.y, direction.x));
      wake.clear();
      if (progress < 1) {
        const tail = path.getPoint(Math.max(0, progress - 0.12));
        wake.lineStyle(3, color, 0.8).lineBetween(tail.x, tail.y, head.x, head.y);
      }
      goods.setVisible(progress >= 1);
    }

    place(animate ? 0 : 1);
    if (animate) {
      playbacks.push(scene.tweens.addCounter({
        from: 0, to: 1, duration: 1050, delay: index * 125, ease: "Sine.InOut",
        onUpdate(tween) { place(tween.getValue()); },
        onComplete() {
          place(1);
          onDock?.();
        },
      }));
    }
  }

  function sail(map, animate) {
    clearShips();
    const moving = animate && !motion.matches && map.sailings.length > 0;
    stage.dataset.voyage = moving ? "replaying" : "docked";
    const docked = () => { stage.dataset.voyage = "docked"; };
    map.sailings.forEach((sailing, index) => {
      addShip(sailing, moving, index, index === map.sailings.length - 1 ? docked : null);
    });
  }

  return {
    draw(map) {
      if (!map) {
        if (current) clearShips();
        current = null;
        lastId = null;
        delete stage.dataset.voyage;
        layer.setVisible(false);
        return;
      }
      layer.setVisible(true);
      paint(map);
      if (lastId !== map.id) {
        sail(map, lastId !== null);
        lastId = map.id;
      }
      current = map;
    },
    replay() {
      if (current) sail(current, true);
    },
  };
}
