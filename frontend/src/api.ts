import type {Context, Entry, Instance, Task, World} from "./contracts";

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) { super(message); }
}

type CommandResult = {
  status: string;
  message?: string;
  failed_check?: string;
  errors?: unknown[];
};
export function requireStatus<T extends CommandResult>(result: T, ...statuses: string[]): T {
  if (!statuses.includes(result.status)) {
    const diagnostic = result.errors?.map(item => typeof item === "string" ? item : JSON.stringify(item)).join("；");
    throw new ApiError(result.message || diagnostic || result.failed_check || "服务端未接受操作", 409, result.failed_check);
  }
  return result;
}
export function readStored<T>(key: string, storage = localStorage): T | null {
  try { return JSON.parse(storage.getItem(key) || "null") as T | null; }
  catch { return null; }
}
export function store(key: string, value: unknown, storage = localStorage) {
  if (value === null) storage.removeItem(key);
  else storage.setItem(key, JSON.stringify(value));
}
export function requestKey(bytes = 24) {
  return Array.from(crypto.getRandomValues(new Uint8Array(bytes)), byte => byte.toString(16).padStart(2, "0")).join("");
}
export class Client {
  constructor(readonly token = "", readonly signal?: AbortSignal) {}
  async get<T>(path: string): Promise<T> { return this.request<T>(path); }
  async post<T>(path: string, body: object, key = requestKey()): Promise<T> {
    const options = {
      method: "POST",
      body: JSON.stringify({...body, idempotency_key: key}),
      headers: {"idempotency-key": key},
    };
    try { return await this.request<T>(path, options); }
    catch (error) {
      if (!(error instanceof TypeError) || this.signal?.aborted) throw error;
      return this.request<T>(path, options);
    }
  }
  private async request<T>(path: string, options?: RequestInit): Promise<T> {
    const response = await fetch("/api/v1" + path, {
      ...options, signal: this.signal, cache: "no-store",
      headers: {
        ...(options?.body ? {"content-type": "application/json"} : {}),
        ...(this.token ? {"x-sim2-session": this.token} : {}),
        ...options?.headers,
      },
    });
    const value = await response.json();
    if (!response.ok) throw new ApiError(value.message || `请求失败（${response.status}）`, response.status, value.failed_check || value.code);
    return value as T;
  }
}
export const operatorKey = "sim2.game.operator";
export const playerKey = "sim2.game.player";
export interface PlayerSession {id: string; name: string; token: string; instanceId: string; sessionGeneration?: Entry["session_generation"]}

export async function loadContext(client = new Client()): Promise<Context> {
  const [entry, world, {worlds}, {instances}] = await Promise.all([
    client.get<Entry>("/player/entry"), client.get<World>("/world"),
    client.get<{worlds: World[]}>("/worlds"), client.get<{instances: Instance[]}>("/instances"),
  ]);
  return {entry, world, worlds, instances};
}
export async function unlock(token: string) {
  const response = requireStatus(await new Client().post<CommandResult & {session_token: string}>(
    "/session", {role: "operator", operator_token: token.trim()},
  ), "ok");
  sessionStorage.setItem(operatorKey, response.session_token);
  return response.session_token;
}
export async function consumeOwnerLink() {
  const match = location.hash.match(/^#owner=([^&]+)/);
  if (match) {
    history.replaceState(null, "", location.pathname + location.search);
    return unlock(decodeURIComponent(match[1]));
  }
  return sessionStorage.getItem(operatorKey) || "";
}
export function savedPlayer(instance: string) {
  const saved = readStored<PlayerSession>("sim2.v2.player." + instance) ?? readStored<PlayerSession>(playerKey);
  return saved?.instanceId === instance ? saved : null;
}
export async function enterPlayer(entry: Entry, data: {player_id?: string; name?: string; origin_id?: string}, authorization = "") {
  if (!entry.instance_id) throw new Error("请先打开世界。");
  const pending = "sim2.pending-owner." + entry.instance_id;
  const ownerKey = (id: string) => "sim2.owner." + JSON.stringify([entry.instance_id, id]);
  let proof = (data.player_id && readStored<string>(ownerKey(data.player_id))) || localStorage.getItem(pending) || "";
  if (!data.player_id && !/^[a-f0-9]{64}$/.test(proof)) {
    proof = requestKey(32);
    localStorage.setItem(pending, proof);
  }
  const response = requireStatus(await new Client(authorization).post<CommandResult & {
    player_id: string; name?: string; resume_token?: string; session_token: string;
    instance_id: string; session_generation: Entry["session_generation"];
  }>("/player/enter", {...data, resume_token: proof}), "accepted");
  const session = {id: response.player_id, name: response.name || data.name || response.player_id,
    token: response.session_token, instanceId: response.instance_id, sessionGeneration: response.session_generation};
  if (response.resume_token) store(ownerKey(session.id), response.resume_token);
  localStorage.removeItem(pending);
  store("sim2.v2.player." + session.instanceId, session);
  store(playerKey, session);
  return session;
}
export const playerPath = (id: string) => "/player/" + encodeURIComponent(id);
export const taskFinished = (task: Task) => ["completed", "failed", "cancelled"].includes(task.state);
