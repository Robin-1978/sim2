"""Receipts for Frontier actions that can outlast an HTTP request."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from threading import Lock, Thread

from ...platform.frontier.economy import FrontierConflict
from .context import ApiError


_LOGGER = logging.getLogger(__name__)
_OPERATION_ID = re.compile(r"[a-zA-Z0-9_-]{1,128}")


@dataclass
class Operation:
    command: dict
    receipt: dict = field(default_factory=lambda: {"state": "running"})


class FrontierOperations:
    COMPLETED_LIMIT = 32

    def __init__(self, server):
        self.server = server
        self.lock = Lock()
        self.operations: dict[tuple[int, str, str], Operation] = {}
        self.active: tuple[int, str, str] | None = None

    def submit(self, player: str, operation_id: str, command: dict, instance_id: str | None) -> dict:
        if not _OPERATION_ID.fullmatch(operation_id):
            raise ApiError(422, "invalid_operation", "行动编号无效。")
        payload = {key: value for key, value in command.items() if key != "idempotency_key"}
        with self.lock:
            if instance_id is not None and instance_id != self.server.instance_id:
                raise ApiError(409, "instance_changed", "世界实例已经切换。")
            key = self.server.world_generation, player, operation_id
            existing = self.operations.get(key)
            if existing is not None:
                if existing.command != payload:
                    raise ApiError(409, "operation_mismatch", "这个行动编号已用于另一项操作。")
                return existing.receipt
            if self.active is not None:
                raise ApiError(409, "frontier_busy", "当前世界还有行动正在结算。", failed_check="frontier_busy")
            operation = self.operations[key] = Operation(payload)
            self.active = key
            thread = Thread(target=self._run, args=(key, operation), name="sim2-frontier-action", daemon=True)
            thread.start()
            return operation.receipt

    def get(self, player: str, operation_id: str) -> dict:
        with self.lock:
            operation = self.operations.get((self.server.world_generation, player, operation_id))
            if operation is None:
                raise ApiError(404, "operation_missing", "此行动的回执已找不到。")
            return operation.receipt

    def _run(self, key: tuple[int, str, str], operation: Operation) -> None:
        generation, player, _ = key
        try:
            with self.server._control_lock:
                if self.server._closed or generation != self.server.world_generation:
                    raise ApiError(409, "instance_changed", "世界实例已经切换。")
                view = self.server.frontier_command(player, operation.command)
            receipt = {"state": "completed", "view": view}
        except FrontierConflict as exc:
            receipt = {"state": "failed", "error": {"status": 409, "message": str(exc)}}
        except ApiError as exc:
            receipt = {"state": "failed", "error": {"status": exc.status, "message": exc.message}}
        except Exception:
            _LOGGER.exception("Frontier background action failed")
            receipt = {"state": "failed", "error": {"status": 500, "message": "结算中断，可以读取存档确认结果。"}}
        with self.lock:
            operation.receipt = receipt
            self.active = None
            while len(self.operations) > self.COMPLETED_LIMIT:
                self.operations.pop(next(iter(self.operations)))
