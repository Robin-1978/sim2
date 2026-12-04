import {useEffect, useRef, useState} from "react";
import type {FormEvent, ReactNode} from "react";
import {unlock} from "./api";
import type {Json, ObjectData} from "./contracts";

export function useCommand() {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<{message: string; error: boolean} | null>(null);
  async function run(fn: () => Promise<unknown>, success = "") {
    if (lock.current) return false;
    lock.current = true;
    setPending(true);
    setNotice(null);
    try {
      await fn();
      if (success) setNotice({message: success, error: false});
      return true;
    } catch (error) {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        setNotice({message: error instanceof Error ? error.message : String(error), error: true});
      }
      return false;
    } finally {
      lock.current = false;
      setPending(false);
    }
  }
  return {run, pending, notice};
}

export function Notice({notice}: {notice: ReturnType<typeof useCommand>["notice"]}) {
  return notice && <p className={notice.error ? "notice error" : "notice"} role={notice.error ? "alert" : "status"}>{notice.message}</p>;
}

export function OperatorLogin({onUnlock}: {onUnlock: (token: string) => void}) {
  const command = useCommand();
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = String(new FormData(event.currentTarget).get("key") || "");
    void command.run(async () => onUnlock(await unlock(token)));
  }
  return <form className="stack" onSubmit={submit}>
    <label>管理口令<input name="key" type="password" autoComplete="off" required/></label>
    <button disabled={command.pending}>解锁工作台</button>
    <Notice notice={command.notice}/>
  </form>;
}

export function Dialog({title, onClose, children}: {title: string; onClose: () => void; children: ReactNode}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog ref={ref} aria-label={title} onCancel={event => {event.preventDefault(); onClose();}}>
    <header className="row spread"><h2>{title}</h2><button className="quiet" onClick={onClose}>关闭</button></header>
    {children}
  </dialog>;
}

export const text = (value: Json | undefined) => typeof value === "string" || typeof value === "number" ? String(value) : "";
export const list = (value: Json | undefined): Json[] => Array.isArray(value) ? value : [];
export const obj = (value: Json | undefined): ObjectData => value && typeof value === "object" && !Array.isArray(value) ? value : {};
export function caption(value: Json | undefined): string {
  const data = obj(value);
  return text(value) || text(data.label || data.name || data.summary || data.description || data.message || data.id);
}
export function DataDetails({label, value}: {label: string; value: unknown}) {
  return <details><summary>{label}</summary><pre>{JSON.stringify(value, null, 2)}</pre></details>;
}
export function download(content: Blob, name: string) {
  const url = URL.createObjectURL(content);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
