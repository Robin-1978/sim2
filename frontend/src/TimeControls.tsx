import {useState} from "react";
import {taskFinished} from "./api";
import type {PlayerView, Task} from "./contracts";
import {visibleNews} from "./WorldWatch";
import {text} from "./ui";

export function TimeControls({view, task, blocked, running, wait, cancel}: {
  view: PlayerView; task: Task | null; blocked: boolean; running: boolean;
  wait: (minutes: number, purpose: string) => void; cancel: () => void;
}) {
  const [minutes, setMinutes] = useState(1);
  const active = view.active_task;
  const remaining = active?.remaining_minutes || 0;
  const advancing = task && !taskFinished(task);
  const news = task?.state === "completed" && view.server_minute >= task.world_minute
    ? visibleNews(view).find(({row}) => Number(row.minute) > task.start_minute && Number(row.minute) <= task.world_minute)
    : undefined;
  return <section className="time-controls" aria-label="当前任务">
    <div className="time-state">
      <small>当前任务</small>
      <strong>{active?.name || active?.action || active?.bt || "空闲"}</strong>
      {remaining > 0 && <small>剩余 {remaining} 分钟</small>}
    </div>
    {advancing ? <div className="row time-progress">
      <div><progress aria-label="时间推进" value={task.completed_minutes} max={task.requested_minutes}/>
        <small role="status">已推进 {task.completed_minutes} / {task.requested_minutes} 分钟</small></div>
      <button onClick={cancel}>停止推进</button>
    </div> : running ? <p>世界正在自动推进。</p> :
      <form className="row time-actions" onSubmit={event => {
        event.preventDefault();
        wait(minutes, "wait");
      }}>
        <label>等待时长（分钟）<input type="number" min={1} max={480} value={minutes || ""}
          onChange={event => setMinutes(Number(event.target.value))} required/></label>
        <button disabled={blocked} className={remaining ? "" : "primary"}>等待</button>
        {remaining > 0 && <button type="button" className="primary" disabled={blocked}
          onClick={() => wait(remaining, "action")}>继续行动 · {remaining} 分钟</button>}
      </form>}
    {task?.state === "completed" && <p className="time-result" role="status">经过了 {task.completed_minutes} 分钟。
      {news && <a href={`#world-event-${text(news.row.id)}`}>{text(news.row.title)}</a>}
    </p>}
    {task?.state === "cancelled" && <p className="time-result" role="status">推进停在第 {task.world_minute} 分钟，经过了 {task.completed_minutes} 分钟。</p>}
    {task?.state === "failed" && <p className="time-result notice error" role="alert">{task.error || task.message || "推进失败"}</p>}
  </section>;
}
