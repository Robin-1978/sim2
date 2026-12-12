const assert = require("node:assert/strict");
const test = require("node:test");
require("./encounter.js");

const rules = globalThis.BonesChase;
const idle = { x: 0, y: 0 };
const tick = 1 / 60;

function advance(game, frames, input = idle) {
  for (let i = 0; i < frames; i++) rules.step(game, input, tick);
}

function park(who, x, y, facing = { x: 1, y: 0 }) {
  Object.assign(who, { x, y, facing, traceFrom: { x, y }, nextPoint: { x, y }, nextChoice: Infinity });
}

function encounter(facing) {
  const game = rules.newRound();
  const [player, hook, sprout] = game.actors;
  park(player, 150, 126);
  park(hook, 218, 126, facing);
  park(sprout, 900, 435);
  Object.assign(game.relic, { x: hook.x, y: hook.y });
  return { game, player, hook, sprout };
}

test("carrying leaves drag marks and the other branch has only boot prints", () => {
  for (const trial of [0, 1]) {
    const game = rules.newRound(trial);
    const north = trial === 0;
    const branch = (mark) => north ? mark.y < 200 : mark.y > 335;
    const decoy = (mark) => north ? mark.y > 335 : mark.y < 200;
    assert.equal(game.relic.carrier, "hook");
    assert.ok(game.traces.some((mark) => branch(mark) && mark.kind === "drag" && mark.seen));
    assert.ok(game.traces.some((mark) => decoy(mark) && mark.kind === "step" && mark.seen));
    assert.equal(game.traces.some((mark) => decoy(mark) && mark.kind === "drag"), false);
    assert.equal(rules.visible(game.actors[0], game.relic), false);
  }
});

test("a visible frontal charge is blocked and leaves the attacker open", () => {
  const { game, player, hook } = encounter({ x: -1, y: 0 });
  assert.ok(rules.beginStrike(game, player));
  advance(game, 22);
  assert.equal(game.relic.carrier, hook.id);
  assert.ok(player.dazed > 0);
  assert.ok(game.events.some((item) => item.kind === "block"));
});

test("windup locks the aim and a miss consumes energy", () => {
  const { game, player, hook } = encounter();
  park(hook, 266, 126);
  assert.ok(rules.beginStrike(game, player, { x: -1, y: 0 }));
  advance(game, 22, { x: 1, y: 0 });
  assert.equal(game.relic.carrier, hook.id);
  assert.ok(player.x < 150);
  assert.equal(player.energy, 1);
  assert.equal(rules.beginStrike(game, player), false);
  assert.ok(game.events.some((item) => item.kind === "miss"));
});

test("a flank can dislodge the relic and a third person can take it first", () => {
  const { game, player, hook, sprout } = encounter();
  park(sprout, 239, 159);
  sprout.nextChoice = 0.58;
  assert.ok(rules.beginStrike(game, player));
  advance(game, 22);
  assert.equal(game.relic.carrier, null);
  assert.equal(game.relic.x, hook.x);
  assert.ok(hook.dazed > 0);
  assert.equal(rules.interact(game), false);
  advance(game, 26);
  assert.equal(game.relic.carrier, sprout.id);
  assert.ok(game.events.some((item) => item.kind === "take" && item.who === sprout.id));
});

test("a point-blank strike stops at the defender instead of crossing them", () => {
  const { game, player, hook } = encounter();
  park(hook, 166, 126);
  Object.assign(game.relic, { x: hook.x, y: hook.y });
  assert.ok(rules.beginStrike(game, player));
  advance(game, 22);
  assert.equal(game.relic.carrier, null);
  assert.equal(player.x, 150);
  assert.ok(hook.dazed > 0);
});

test("White Hook changes exit after seeing an opponent at the approach", () => {
  const { game, player, hook } = encounter();
  const [north, south] = rules.exits;
  park(hook, 796, 126);
  hook.nextChoice = 0;
  hook.usedDecoy = true;
  hook.exit = north;
  Object.assign(game.relic, { x: hook.x, y: hook.y });
  park(player, north.x, north.y);
  advance(game, 1);
  assert.equal(hook.exit, south);
  assert.ok(game.events.some((item) => item.kind === "turn" && item.who === hook.id));
  park(player, south.x, south.y);
  advance(game, 25);
  assert.equal(hook.exit, south);
});

test("loading at an exit starts over after an interruption", () => {
  const { game, player } = encounter();
  const exit = rules.exits[0];
  park(player, exit.x, exit.y);
  Object.assign(game.relic, { x: player.x, y: player.y, carrier: null, pickupAfter: 0 });
  assert.ok(rules.interact(game));
  advance(game, 90);
  assert.equal(game.status, "playing");
  assert.ok(player.loading > 1);
  assert.ok(rules.interact(game));
  assert.equal(player.loading, 0);
  advance(game, 20);
  assert.ok(rules.interact(game));
  advance(game, 90);
  assert.equal(game.status, "playing");
  advance(game, 31);
  assert.equal(game.winner, "player");
});

test("both opening routes finish when the player yields the relic", () => {
  for (const trial of [0, 1]) {
    const game = rules.newRound(trial);
    advance(game, 2701);
    assert.equal(game.finish, "exit");
    assert.ok(["hook", "sprout"].includes(game.winner));
    assert.equal(game.winner, game.relic.carrier);
  }
});
