(() => {
  "use strict";

  const field = { width: 960, height: 552, left: 36, top: 48, right: 924, bottom: 511 };
  const walls = [
    { x: 295, y: 174, width: 141, height: 198 },
    { x: 571, y: 174, width: 134, height: 198 },
  ];
  const exits = [
    { name: "北口", x: 885, y: 126, radius: 35 },
    { name: "盐桥口", x: 885, y: 425, radius: 35 },
  ];
  const turns = [
    { x: 252, y: 126 }, { x: 505, y: 126 }, { x: 753, y: 126 },
    { x: 252, y: 270 }, { x: 505, y: 270 }, { x: 753, y: 270 },
    { x: 252, y: 425 }, { x: 505, y: 425 }, { x: 753, y: 425 },
  ];

  const bodyRadius = 12;
  const pickupRadius = 27;
  const sightRange = 242;
  const windup = 0.34;
  const recovery = 0.72;
  const exitTime = 2;
  const roundTime = 45;

  const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const direction = (from, to) => {
    const gap = distance(from, to);
    return gap ? { x: (to.x - from.x) / gap, y: (to.y - from.y) / gap } : { x: 0, y: 0 };
  };
  const dot = (a, b) => a.x * b.x + a.y * b.y;
  const position = (actor) => ({ x: actor.x, y: actor.y });

  function cutsWall(from, to, wall, margin) {
    let lo = 0;
    let hi = 1;
    for (const [axis, size] of [["x", "width"], ["y", "height"]]) {
      const start = from[axis];
      const displacement = to[axis] - start;
      const min = wall[axis] - margin;
      const max = wall[axis] + wall[size] + margin;
      if (Math.abs(displacement) < 0.0001) {
        if (start < min || start > max) return false;
        continue;
      }
      const first = (min - start) / displacement;
      const last = (max - start) / displacement;
      lo = Math.max(lo, Math.min(first, last));
      hi = Math.min(hi, Math.max(first, last));
      if (lo > hi) return false;
    }
    return true;
  }

  function clearPath(from, to, margin = 0) {
    return walls.every((wall) => !cutsWall(from, to, wall, margin));
  }

  function visible(observer, point) {
    return distance(observer, point) <= sightRange && clearPath(observer, point);
  }

  function actor(id, name, color, x, y, speed) {
    return {
      id, name, color, x, y, speed,
      facing: { x: 1, y: 0 },
      traceFrom: { x, y }, braced: false, strike: null, dazed: 0, recovery: 0, energy: 2,
      nextChoice: 0, nextPoint: { x, y }, lastSeen: null, seenThreat: null,
      clue: null, exit: null, recheckedExit: false, loading: 0, attempt: null, usedDecoy: false,
    };
  }

  function newRound(trial = 0) {
    const north = trial % 2 === 0;
    const player = actor("player", "你", "#f3ca75", 162, 270, 158);
    const hook = actor("hook", "白钩", "#f17d68", 154, 270, 108);
    const sprout = actor("sprout", "乌芽", "#78c6b2", 505, 338, 119);
    const game = {
      time: 0, status: "playing", winner: null, finish: null, trial,
      actors: [player, hook, sprout], traces: [],
      relic: { x: hook.x, y: hook.y, carrier: hook.id, pickupAfter: 0 },
      events: [], serial: 0,
    };
    // Reconstruct the tracks White Hook left before the player arrived.
    // The light tracks on the other branch came from a real trip without the relic.
    walkPrelude(game, hook, { x: 244, y: 270 });
    putDown(game, hook);
    walkPrelude(game, hook, { x: 244, y: north ? 382 : 158 });
    walkPrelude(game, hook, { x: 244, y: 270 });
    take(game, hook);
    walkPrelude(game, hook, { x: 244, y: north ? 126 : 425 });
    walkPrelude(game, hook, { x: 400, y: north ? 126 : 425 });
    for (const mark of game.traces) mark.at -= game.time;
    game.time = 0;
    game.relic.pickupAfter = 0;
    game.events = [];
    hook.exit = north ? exits[0] : exits[1];
    sprout.nextChoice = 2.6;
    notice(game, "start", null, "白钩已经取走遗物。到岔口确认拖痕。");
    observe(game, player);
    return game;
  }

  function walkPrelude(game, who, target) {
    const gap = distance(who, target);
    const heading = direction(who, target);
    const steps = Math.ceil(gap / 10);
    for (let i = 0; i < steps; i++) {
      const stride = gap / steps;
      game.time += stride / speed(game, who);
      who.facing = heading;
      move(game, who, heading.x * stride, heading.y * stride);
    }
  }

  function notice(game, kind, who, text, point = who) {
    const publicToPlayer = !point || who?.id === "player" || visible(game.actors[0], point);
    game.events.push({
      id: ++game.serial, kind, who: who?.id ?? null, text, at: game.time, publicToPlayer,
    });
    if (game.events.length > 48) game.events.shift();
  }

  function speed(game, who) {
    const carrying = game.relic.carrier === who.id;
    return who.speed * (carrying ? 0.61 : 1) * (who.braced ? 0.32 : 1);
  }

  function walkable(x, y) {
    if (x < field.left + bodyRadius || x > field.right - bodyRadius
        || y < field.top + bodyRadius || y > field.bottom - bodyRadius) return false;
    return walls.every((wall) => x < wall.x - bodyRadius || x > wall.x + wall.width + bodyRadius
      || y < wall.y - bodyRadius || y > wall.y + wall.height + bodyRadius);
  }

  function move(game, who, dx, dy) {
    // Small collision steps keep a short burst from crossing a wall.
    const steps = Math.max(1, Math.ceil(Math.hypot(dx, dy) / 7));
    for (let i = 0; i < steps; i++) {
      const x = who.x + dx / steps;
      const y = who.y + dy / steps;
      if (walkable(x, who.y)) who.x = x;
      if (walkable(who.x, y)) who.y = y;
    }
    if (game.relic.carrier === who.id) {
      game.relic.x = who.x;
      game.relic.y = who.y;
    }
    if (distance(who, who.traceFrom) < 25) return;
    game.traces.push({
      ...position(who), direction: direction(who.traceFrom, who), at: game.time,
      kind: game.relic.carrier === who.id ? "drag" : "step",
    });
    who.traceFrom = position(who);
  }

  function take(game, who) {
    if (game.status !== "playing" || game.relic.carrier || game.time < game.relic.pickupAfter
        || who.dazed > 0 || who.strike || distance(who, game.relic) > pickupRadius
        || !clearPath(who, game.relic)) return false;
    Object.assign(game.relic, position(who), { carrier: who.id });
    who.traceFrom = position(who);
    who.exit ??= exits.reduce((near, exit) => distance(who, exit) < distance(who, near) ? exit : near);
    who.recheckedExit = false;
    notice(game, "take", who, who.id === "player" ? "遗物在你手里。移动变慢，放下后才能截击。" : who.name + "捡走了遗物。");
    return true;
  }

  function putDown(game, who, hit = false) {
    if (game.relic.carrier !== who.id) return false;
    Object.assign(game.relic, position(who), { carrier: null, pickupAfter: game.time + 0.18 });
    who.loading = 0;
    who.traceFrom = position(who);
    notice(game, "drop", who, hit ? who.name + "被撞落了遗物。" : who.name + "放下了遗物。");
    return true;
  }

  function interact(game) {
    const player = game.actors[0];
    if (game.status !== "playing" || player.dazed > 0 || player.strike) return false;
    return game.relic.carrier === player.id ? putDown(game, player) : take(game, player);
  }

  function beginStrike(game, who, heading = who.facing) {
    if (game.status !== "playing" || game.relic.carrier === who.id || who.strike
        || who.dazed > 0 || who.recovery > 0 || who.energy < 1 || !Math.hypot(heading.x, heading.y)) return false;
    const facing = direction({ x: 0, y: 0 }, heading);
    who.facing = facing;
    who.strike = { facing, left: windup };
    who.energy -= 1;
    who.braced = false;
    return true;
  }

  function resolveStrike(game, who) {
    const { facing } = who.strike;
    who.strike = null;
    who.recovery = recovery;
    const target = game.actors.filter((other) => other !== who && distance(who, other) <= 104
      && clearPath(who, other) && dot(direction(who, other), facing) > 0.5)
      .sort((a, b) => distance(who, a) - distance(who, b))[0];
    const contact = target ? dot({ x: target.x - who.x, y: target.y - who.y }, facing) - 2 * bodyRadius : 44;
    const stride = Math.min(44, Math.max(0, contact));
    move(game, who, stride * facing.x, stride * facing.y);
    if (!target || distance(who, target) > 60 || !clearPath(who, target)) {
      notice(game, "miss", who, who.name + "扑空，暂时无法再截击。");
      return;
    }
    if (target.braced && dot(target.facing, direction(target, who)) > 0.45) {
      who.dazed = 0.48;
      move(game, who, -16 * facing.x, -16 * facing.y);
      notice(game, "block", who, target.name + "挡住了" + who.name + "的正面截击。", target);
      return;
    }
    target.dazed = 0.8;
    target.braced = false;
    target.strike = null;
    target.loading = 0;
    move(game, target, 19 * facing.x, 19 * facing.y);
    notice(game, "hit", who, who.name + "撞开了" + target.name + "。", target);
    putDown(game, target, true);
  }

  function shortestRoute(from, to) {
    if (clearPath(from, to, bodyRadius + 3)) return { point: to, distance: distance(from, to) };
    const points = [from, ...turns, to];
    const length = points.map(() => Infinity);
    const first = points.map(() => null);
    const done = new Set();
    length[0] = 0;
    while (done.size < points.length) {
      let nearest = -1;
      for (let i = 0; i < points.length; i++) {
        if (!done.has(i) && Number.isFinite(length[i]) && (nearest < 0 || length[i] < length[nearest])) nearest = i;
      }
      if (nearest < 0) break;
      if (nearest === points.length - 1) return { point: first[nearest], distance: length[nearest] };
      done.add(nearest);
      for (let i = 1; i < points.length; i++) {
        if (done.has(i) || !clearPath(points[nearest], points[i], bodyRadius + 3)) continue;
        const cost = length[nearest] + distance(points[nearest], points[i]);
        if (cost < length[i]) {
          length[i] = cost;
          first[i] = first[nearest] ?? points[i];
        }
      }
    }
    return { point: from, distance: Infinity };
  }

  function approachingStrike(game, who) {
    return game.actors.find((other) => other !== who && other.strike
      && other.strike.left <= windup - 0.11 && distance(who, other) < 115
      && visible(who, other) && dot(who.facing, direction(who, other)) > 0.45
      && dot(other.strike.facing, direction(other, who)) > 0.55);
  }

  function chooseExit(game, who, seen) {
    const occupied = (exit) => seen.some((other) => distance(other, exit) < 73 && other.dazed <= 0);
    if (who.recheckedExit || distance(who, who.exit) < 70 || !occupied(who.exit)) return who.exit;
    const cost = (exit) => shortestRoute(who, exit).distance
      + (exit !== who.exit ? 20 : 0)
      + (occupied(exit) ? 420 : 0);
    const next = exits.reduce((best, exit) => cost(exit) < cost(best) ? exit : best);
    if (next !== who.exit) {
      who.exit = next;
      who.recheckedExit = true;
      notice(game, "turn", who, who.name + "从通向另一处出口的连廊转了过去。");
    }
    return next;
  }

  function pursue(game, who) {
    const relic = game.relic;
    if (visible(who, relic)) {
      who.lastSeen = { ...position(relic), at: game.time };
      if (!relic.carrier) {
        take(game, who);
        return relic;
      }
      const target = game.actors.find((other) => other.id === relic.carrier);
      if (distance(who, target) < 84 && who.recovery <= 0
          && !(target.braced && dot(target.facing, direction(target, who)) > 0.45)) {
        beginStrike(game, who, direction(who, target));
      }
      if (target.braced && distance(who, target) < 110) {
        const { facing } = target;
        const flanks = [
          { x: target.x - 46 * facing.y, y: target.y + 46 * facing.x },
          { x: target.x + 46 * facing.y, y: target.y - 46 * facing.x },
        ].filter((point) => walkable(point.x, point.y));
        if (flanks.length) return flanks.sort((a, b) => distance(who, a) - distance(who, b))[0];
      }
      return target;
    }
    const trace = game.traces.findLast((mark) => mark.kind === "drag" && visible(who, mark));
    if (trace && (!who.lastSeen || trace.at > who.lastSeen.at)) who.lastSeen = trace;
    if (who.lastSeen && distance(who, who.lastSeen) > 20 && game.time - who.lastSeen.at < 12) return who.lastSeen;
    if (!who.clue || distance(who, who.clue) < 25) {
      who.clue = who.clue === turns[1] ? turns[7] : turns[1];
    }
    return who.clue;
  }

  function advanceDecoy(game, who) {
    const attempt = who.attempt;
    if (!attempt) return null;
    if (game.relic.carrier && game.relic.carrier !== who.id && visible(who, game.relic)) {
      who.attempt = null;
      return null;
    }
    if (!attempt.comingBack && distance(who, attempt.point) < 18) attempt.comingBack = true;
    if (!attempt.comingBack) return attempt.point;
    if (distance(who, attempt.cache) > pickupRadius) return attempt.cache;
    take(game, who);
    who.attempt = null;
    return null;
  }

  function chooseOpponent(game, who) {
    const decoy = advanceDecoy(game, who);
    if (decoy) return decoy;
    if (game.relic.carrier !== who.id) return pursue(game, who);
    const seen = game.actors.filter((other) => other !== who && visible(who, other));
    const exit = chooseExit(game, who, seen);
    const forkX = who.x < 276 ? 252 : 505;
    if (who.id === "hook" && !who.usedDecoy && Math.abs(who.x - forkX) < 44
        && seen.length && seen.every((other) => distance(who, other) > 165)) {
      who.usedDecoy = true;
      putDown(game, who);
      who.attempt = { cache: position(who), point: { x: forkX, y: exit === exits[0] ? 358 : 195 }, comingBack: false };
      return who.attempt.point;
    }
    return exit;
  }

  function moveOpponent(game, who, dt) {
    if (who.dazed > 0 || who.strike) return;
    who.braced = Boolean(approachingStrike(game, who));
    if (who.braced) return;
    if (game.time >= who.nextChoice) {
      who.nextChoice = game.time + 0.13;
      who.nextPoint = shortestRoute(who, chooseOpponent(game, who)).point;
    }
    if (distance(who, who.nextPoint) < 3 || who.strike) return;
    const heading = direction(who, who.nextPoint);
    who.facing = heading;
    const stride = Math.min(distance(who, who.nextPoint), dt * speed(game, who));
    move(game, who, stride * heading.x, stride * heading.y);
  }

  function movePlayer(game, player, input, dt) {
    if (player.dazed > 0 || player.strike) return;
    player.braced = Boolean(input.brace);
    if (player.braced && input.aim && distance(player, input.aim) > 2) {
      player.facing = direction(player, input.aim);
    }
    const length = Math.hypot(input.x, input.y);
    if (!length) return;
    const heading = { x: input.x / length, y: input.y / length };
    if (!player.braced) player.facing = heading;
    const stride = speed(game, player) * dt;
    move(game, player, stride * heading.x, stride * heading.y);
  }

  function settleExit(game, who, dt) {
    if (game.relic.carrier !== who.id || who.dazed > 0 || !exits.some((exit) => distance(who, exit) <= exit.radius)) {
      who.loading = 0;
      return;
    }
    if (!who.loading) notice(game, "loading", who, who.name + "已到出口，正在装载。");
    who.loading += dt;
    if (who.loading < exitTime) return;
    game.status = "finished";
    game.finish = "exit";
    game.winner = who.id;
    notice(game, "escaped", who, who.name === "你" ? "你带着遗物撤出了无门库。" : who.name + "带着遗物撤离。", null);
  }

  function observe(game, player) {
    if (visible(player, game.relic)) game.lastPlayerSight = { ...position(game.relic), at: game.time, carrier: game.relic.carrier };
    for (const mark of game.traces) {
      if (game.time - mark.at <= 15 && visible(player, mark)) mark.seen = true;
    }
  }

  function step(game, input, dt) {
    if (game.status !== "playing") return;
    game.time += dt;
    for (const who of game.actors) {
      who.dazed = Math.max(0, who.dazed - dt);
      who.recovery = Math.max(0, who.recovery - dt);
      if (who.recovery === 0 && !who.strike) who.energy = Math.min(2, who.energy + dt / 3);
      if (!who.strike) continue;
      who.strike.left -= dt;
      if (who.strike.left <= 0) resolveStrike(game, who);
    }
    movePlayer(game, game.actors[0], input, dt);
    for (const who of game.actors.slice(1)) moveOpponent(game, who, dt);
    game.traces = game.traces.filter((mark) => game.time - mark.at <= 15);
    observe(game, game.actors[0]);
    if (game.relic.carrier) settleExit(game, game.actors.find((who) => who.id === game.relic.carrier), dt);
    if (game.time >= roundTime && game.status === "playing") {
      game.status = "finished";
      game.finish = "timeout";
      notice(game, "timeout", null, "出口封闭。遗物留在无门库。");
    }
  }

  globalThis.BonesChase = {
    field, walls, exits, roundTime, exitTime, pickupRadius, distance, visible, newRound, beginStrike, interact, step,
  };
})();
