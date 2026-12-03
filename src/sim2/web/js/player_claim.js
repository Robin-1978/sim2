// Save proof before creation so a lost first response is recoverable after reload.
export function entryCredential(instanceId, playerId) {
  if (!instanceId) throw new Error("请先重新载入世界入口。");
  if (playerId) {
    const owner = localStorage.getItem("sim2.owner." + JSON.stringify([instanceId, playerId]));
    if (owner) return JSON.parse(owner);
  }
  const key = "sim2.pending-owner." + instanceId;
  let secret = localStorage.getItem(key);
  if (!secret && !playerId) {
    const bytes = crypto.getRandomValues(new Uint8Array(32));
    secret = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
    localStorage.setItem(key, secret);
  }
  return secret || "";
}
