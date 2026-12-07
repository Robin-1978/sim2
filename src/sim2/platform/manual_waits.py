"""Durable status of player-initiated world clock advances."""

from typing import Any

from ..infra.storage.store import WorldStore


class ManualWaitHistory:
    LIMIT = 200

    def __init__(self, store: WorldStore):
        self.store = store
        self.metadata = store.repositories.metadata

    def save(self, snapshot: dict[str, Any]) -> None:
        task_id = snapshot["task_id"]
        key = f"manual_wait:{task_id}"
        with self.store.transaction():
            if self.metadata.get(key) is None:
                ids = self.metadata.get("manual_wait_ids", []) + [task_id]
                for expired in ids[:-self.LIMIT]:
                    self.metadata.delete(f"manual_wait:{expired}")
                self.metadata.set("manual_wait_ids", ids[-self.LIMIT:])
            self.metadata.set(key, snapshot)

    def get(self, player_id: str, task_id: str) -> dict[str, Any] | None:
        task = self.metadata.get(f"manual_wait:{task_id}")
        if task and task["player_id"] == player_id:
            return task
        return None

    def recover(self) -> None:
        # Called while opening a world, before it can accept new waits or ticks.
        minute = self.metadata.world_minute()
        for task_id in self.metadata.get("manual_wait_ids", []):
            key = f"manual_wait:{task_id}"
            task = self.metadata.get(key)
            if task["state"] not in {"queued", "running", "cancelling"}:
                continue
            start = task["start_minute"]
            done = max(0, min(minute - start, task["requested_minutes"]))
            complete = done == task["requested_minutes"]
            reason = "completed" if complete else "interrupted"
            end = start + done
            report = {
                "start_minute": start, "end_minute": end, "stop_reason": reason,
                "decisions": task["decisions"], "llm_errors": task["llm_errors"],
            }
            task.update(
                state="completed" if complete else "cancelled",
                completed_minutes=done, world_minute=end, stop_reason=reason,
                result={"status": "accepted" if complete else "rejected", "world_minute": end, "report": report},
            )
            with self.store.transaction():
                self.metadata.set(key, task)
