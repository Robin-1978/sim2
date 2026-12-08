export async function requestJSON(path, options, token, { onFetchError, onResponse } = {}) {
  let response;
  try {
    response = await fetch(path, {
      ...options,
      headers: {
        "content-type": "application/json",
        ...(token ? { "x-sim2-session": token } : {}),
        ...options.headers,
      },
    });
  } catch (error) {
    onFetchError?.(error);
    throw error;
  }
  const type = response.headers.get("content-type") || "";
  if (!type.includes("application/json")) {
    onResponse?.(response);
    throw new Error(`服务端返回了 ${response.status} ${type || "未知内容"}`);
  }
  const value = await response.json();
  onResponse?.(response, value);
  if (!response.ok) {
    const error = new Error(value?.message || `请求失败 (${response.status})`);
    error.status = response.status;
    error.code = value?.failed_check || value?.status || null;
    error.payload = value;
    throw error;
  }
  return value;
}

export function newIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return `web-${Date.now().toString(36)}-${Math.floor(Math.random() * 1e12).toString(36)}`;
}

export async function writeJSON(request, path, body = {}, key = newIdempotencyKey(), { signal } = {}) {
  const options = {
    method: "POST",
    signal,
    headers: { "Idempotency-Key": key },
    body: JSON.stringify({ ...body, idempotency_key: key }),
  };
  try {
    return await request(path, options);
  } catch (error) {
    if (error instanceof TypeError && !signal?.aborted) return await request(path, options);
    throw error;
  }
}
