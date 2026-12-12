(() => {
  "use strict";

  const rules = globalThis.BonesChase;
  const canvas = document.getElementById("arena");
  const ctx = canvas.getContext("2d");
  const ui = Object.fromEntries([
    "clock", "relic-status", "pause", "restart", "overlay", "overlay-title", "overlay-copy", "start", "receipts", "endurance",
  ].map((id) => [id, document.getElementById(id)]));
  const pressed = new Set();
  const energyLabel = ui.endurance.querySelector("strong");
  const controls = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
    "KeyW", "KeyA", "KeyS", "KeyD", "KeyE", "Space", "ShiftLeft", "ShiftRight"]);
  let game = rules.newRound();
  let mode = "ready";
  let receiptVersion = "";
  let lastFrame = performance.now();
  let accumulator = 0;
  let aim = null;
  const tick = 1 / 60;

  function readInput() {
    const key = (...codes) => Number(codes.some((code) => pressed.has(code)));
    return {
      x: key("ArrowRight", "KeyD") - key("ArrowLeft", "KeyA"),
      y: key("ArrowDown", "KeyS") - key("ArrowUp", "KeyW"),
      brace: key("ShiftLeft", "ShiftRight"),
      aim,
    };
  }

  function showOverlay(title, copy, action) {
    ui["overlay-title"].textContent = title;
    ui["overlay-copy"].textContent = copy;
    ui.start.textContent = action;
    ui.overlay.hidden = false;
    pressed.clear();
    aim = null;
    ui.pause.disabled = true;
  }

  function start() {
    if (mode === "finished") {
      game = rules.newRound(game.trial + 1);
      receiptVersion = "";
    }
    mode = "running";
    pressed.clear();
    ui.overlay.hidden = true;
    ui.start.blur();
    ui.pause.disabled = false;
    ui.restart.disabled = false;
  }

  function pause() {
    if (mode !== "running") return;
    mode = "paused";
    showOverlay("追夺暂停", "现场和遗物都留在原处。", "继续");
  }

  function restart() {
    game = rules.newRound(game.trial + 1);
    receiptVersion = "";
    mode = "ready";
    showOverlay("另一场追夺", "白钩留下了新痕迹。先观察，他也许已经换路。", "开始追夺");
  }

  ui.start.addEventListener("click", start);
  ui.pause.addEventListener("click", pause);
  ui.restart.addEventListener("click", restart);
  window.addEventListener("keydown", (event) => {
    if (mode !== "running") return;
    if (event.code === "Escape") pause();
    if (!controls.has(event.code)) return;
    event.preventDefault();
    pressed.add(event.code);
    if (event.repeat) return;
    if (event.code === "Space") {
      rules.beginStrike(game, game.actors[0]);
    }
    if (event.code === "KeyE") rules.interact(game);
  });
  window.addEventListener("keyup", (event) => pressed.delete(event.code));
  window.addEventListener("blur", pause);
  function cursor(event) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) * canvas.width / rect.width,
      y: (event.clientY - rect.top) * canvas.height / rect.height,
    };
  }
  canvas.addEventListener("pointermove", (event) => { aim = cursor(event); });
  canvas.addEventListener("pointerleave", () => { aim = null; });
  canvas.addEventListener("pointerdown", (event) => {
    if (mode !== "running" || event.button !== 0) return;
    const player = game.actors[0];
    const { x, y } = cursor(event);
    rules.beginStrike(game, player, { x: x - player.x, y: y - player.y });
  });

  function updateText() {
    const left = Math.max(0, Math.ceil(rules.roundTime - game.time));
    ui.clock.textContent = "00:" + String(left).padStart(2, "0");
    const player = game.actors[0];
    energyLabel.textContent = player.energy.toFixed(1) + " / 2";
    if (game.relic.carrier === player.id) {
      const progress = player.loading ? " · 撤离 " + (rules.exitTime - player.loading).toFixed(1) + " 秒" : "";
      ui["relic-status"].textContent = "你在搬运" + progress;
    } else if (rules.visible(player, game.relic)) {
      const holder = game.actors.find((who) => who.id === game.relic.carrier);
      ui["relic-status"].textContent = holder ? holder.name + "持物" : "遗物落地";
    } else if (game.lastPlayerSight) {
      const last = game.actors.find((who) => who.id === game.lastPlayerSight.carrier);
      ui["relic-status"].textContent = last ? "最后目击 · " + last.name : "最后目击 · 地面";
    } else {
      ui["relic-status"].textContent = "白钩取走遗物";
    }

    const events = game.events.filter((item) => item.publicToPlayer).slice(-5).reverse();
    const version = events.map((item) => item.id).join(",");
    if (version === receiptVersion) return;
    receiptVersion = version;
    ui.receipts.replaceChildren(...events.map((item) => {
      const row = document.createElement("li");
      const time = document.createElement("time");
      time.textContent = item.at.toFixed(1) + " 秒";
      const copy = document.createElement("span");
      copy.textContent = item.text;
      row.append(time, copy);
      return row;
    }));
  }

  function circle(x, y, radius, fill, stroke) {
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.stroke();
    }
  }

  function label(text, x, y, color = "#afc0b5", font = "13px sans-serif") {
    ctx.fillStyle = color;
    ctx.font = font;
    ctx.textAlign = "center";
    ctx.fillText(text, x, y);
  }

  function createGround() {
    const texture = document.createElement("canvas");
    texture.width = canvas.width;
    texture.height = canvas.height;
    const floor = texture.getContext("2d");
    const gradient = floor.createRadialGradient(478, 270, 50, 478, 270, 550);
    gradient.addColorStop(0, "#283b32");
    gradient.addColorStop(1, "#14221f");
    floor.fillStyle = gradient;
    floor.fillRect(0, 0, texture.width, texture.height);
    floor.strokeStyle = "#526452";
    floor.strokeRect(rules.field.left, rules.field.top,
      rules.field.right - rules.field.left, rules.field.bottom - rules.field.top);
    for (let y = 54; y < 511; y += 11) {
      for (let x = 42; x < 924; x += 15) {
        const n = (x * 9 + y * 7) % 13;
        floor.fillStyle = n < 3 ? "#9c987010" : "#14201b40";
        floor.fillRect(x + n, y + n % 5, 2 + n % 6, 1 + n % 3);
      }
    }
    for (const rock of rules.walls) {
      floor.fillStyle = "#0d171466";
      floor.fillRect(rock.x + 5, rock.y + 8, rock.width, rock.height);
      floor.fillStyle = "#172421";
      floor.fillRect(rock.x, rock.y, rock.width, rock.height);
      floor.strokeStyle = "#4e5e50";
      floor.strokeRect(rock.x + 1, rock.y + 1, rock.width - 2, rock.height - 2);
      floor.strokeStyle = "#304239";
      floor.strokeRect(rock.x + 9, rock.y + 9, rock.width - 18, rock.height - 18);
      for (let y = rock.y + 28; y < rock.y + rock.height - 15; y += 32) {
        floor.beginPath();
        floor.moveTo(rock.x + 10, y);
        floor.lineTo(rock.x + rock.width - 10, y + 6);
        floor.stroke();
      }
    }
    return texture;
  }

  const ground = createGround();

  function drawPlace() {
    ctx.drawImage(ground, 0, 0);
    label("库门", 110, 270);
    label("岔口", 241, 302);
    label("中路", 505, 274);
    for (const exit of rules.exits) {
      ctx.lineWidth = 2;
      circle(exit.x, exit.y, exit.radius, "#85ad8433", "#8faf86");
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 5]);
      circle(exit.x, exit.y, exit.radius - 7, null, "#bdceaa");
      ctx.setLineDash([]);
      label(exit.name, exit.x, exit.y - exit.radius - 11, "#d7ead1", "bold 14px sans-serif");
    }
    const player = game.actors[0];
    const dark = ctx.createRadialGradient(player.x, player.y, 110, player.x, player.y, 380);
    dark.addColorStop(0, "#111b1900");
    dark.addColorStop(1, "#111b1955");
    ctx.fillStyle = dark;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }

  function drawTracks(player) {
    for (const mark of game.traces) {
      if (!mark.seen) continue;
      ctx.save();
      ctx.translate(mark.x, mark.y);
      ctx.rotate(Math.atan2(mark.direction.y, mark.direction.x));
      ctx.globalAlpha = Math.max(.12, .84 - Math.max(0, game.time - mark.at) * .042);
      ctx.strokeStyle = mark.kind === "drag" ? "#e9ca82" : "#9eaf9d";
      ctx.lineWidth = mark.kind === "drag" ? 1.6 : 2.7;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(-10, -4);
      ctx.lineTo(mark.kind === "drag" ? 7 : -5, -4);
      ctx.moveTo(mark.kind === "drag" ? -10 : -2, 4);
      ctx.lineTo(7, 4);
      ctx.stroke();
      ctx.restore();
    }
    const sight = game.lastPlayerSight;
    if (sight && !rules.visible(player, game.relic)) {
      ctx.setLineDash([2, 5]);
      circle(sight.x, sight.y, 16, null, "#e6c47477");
      ctx.setLineDash([]);
    }
  }

  function drawRelic(x, y, radius) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(Math.PI / 4);
    ctx.fillStyle = "#f6d38a";
    ctx.strokeStyle = "#fff0b0";
    ctx.shadowColor = "#ffd886";
    ctx.shadowBlur = 12;
    ctx.fillRect(-radius, -radius, radius * 2, radius * 2);
    ctx.strokeRect(-radius, -radius, radius * 2, radius * 2);
    ctx.restore();
  }

  function drawActor(who) {
    const angle = Math.atan2(who.facing.y, who.facing.x);
    circle(who.x + 2, who.y + 7, 13, "#060e0b88");
    ctx.lineWidth = 2;
    circle(who.x, who.y, 12, who.color, who.dazed > 0 ? "#f8ebbf" : "#101c18");
    ctx.beginPath();
    ctx.moveTo(who.x + who.facing.x * 7, who.y + who.facing.y * 7);
    ctx.lineTo(who.x + who.facing.x * 18, who.y + who.facing.y * 18);
    ctx.strokeStyle = who.color;
    ctx.stroke();
    label(who.name, who.x, who.y - 21, "#efeadd", "bold 12px sans-serif");

    if (who.strike || who.braced) {
      ctx.strokeStyle = who.strike ? "#ffad79" : "#b7dfda";
      ctx.lineWidth = who.strike ? 2 : 4;
      ctx.beginPath();
      ctx.arc(who.x, who.y, who.strike ? 31 : 20, angle - .82, angle + .82);
      ctx.stroke();
      if (who.strike) {
        ctx.beginPath();
        ctx.moveTo(who.x + who.facing.x * 22, who.y + who.facing.y * 22);
        ctx.lineTo(who.x + who.facing.x * 66, who.y + who.facing.y * 66);
        ctx.stroke();
      }
    }
    if (game.relic.carrier === who.id) drawRelic(who.x + 13, who.y + 11, 4);
    if (who.loading) {
      ctx.beginPath();
      ctx.arc(who.x, who.y, 23, -Math.PI / 2, Math.PI * 2 * who.loading / rules.exitTime - Math.PI / 2);
      ctx.strokeStyle = "#f3ca75";
      ctx.lineWidth = 3;
      ctx.stroke();
    }
  }

  function draw() {
    drawPlace();
    const player = game.actors[0];
    drawTracks(player);
    for (const who of game.actors) {
      if (who === player || rules.visible(player, who)) drawActor(who);
    }
    if (!game.relic.carrier && rules.visible(player, game.relic)) {
      circle(game.relic.x, game.relic.y, 19, "#eec66b22", "#e1be6488");
      drawRelic(game.relic.x, game.relic.y, 6);
      if (rules.distance(player, game.relic) < rules.pickupRadius) {
        label("E  拾取", game.relic.x, game.relic.y + 34, "#ffe0a5", "bold 13px sans-serif");
      }
    }
    ctx.lineWidth = 1;
  }

  function finish() {
    mode = "finished";
    const victor = game.actors.find((who) => who.id === game.winner);
    if (victor?.id === "player") {
      showOverlay("你夺回了遗物", "遗物跟着你出了无门库。下一场会留下不同的痕迹。", "再追一场");
      return;
    }
    const lost = game.events.findLast((item) => item.kind === "drop" && item.who === "player");
    const detail = lost ? lost.at.toFixed(1) + " 秒，" + lost.text : "再看一次岔口，试着从中路切到持有者前面。";
    if (victor) showOverlay(victor.name + "带走了遗物", detail, "再追一场");
    else showOverlay("出口封闭", "遗物仍在场内。" + detail, "再追一场");
  }

  function frame(now) {
    if (mode === "running") {
      accumulator += Math.min(0.08, (now - lastFrame) / 1000);
      const input = readInput();
      while (accumulator >= tick) {
        rules.step(game, input, tick);
        accumulator -= tick;
      }
      if (game.status === "finished") finish();
    } else {
      accumulator = 0;
    }
    lastFrame = now;
    draw();
    updateText();
    requestAnimationFrame(frame);
  }

  requestAnimationFrame(frame);
})();
