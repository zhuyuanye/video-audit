"""审核任务与步骤日志的数据访问。"""
from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models.audit_task import AuditTask, TaskStatus, TaskStepLog, TASK_PROGRESS


@dataclass(frozen=True)
class StepClaim:
    """Result of the exclusive step claim.

    Workers may perform the step's external side effects only when
    ``claimed`` is true.  An existing started/completed row is deliberately
    not treated as reclaimable; recovery requires a separate lease strategy.
    """

    log: TaskStepLog
    claimed: bool


def create_task(
    session: Session,
    task_id: str,
    video_id: str,
    status: str = TaskStatus.pending.value,
) -> AuditTask:
    """创建审核任务。"""
    task = AuditTask(task_id=task_id, video_id=video_id, status=status)
    session.add(task)
    session.flush()
    return task


def get_by_task_id(session: Session, task_id: str) -> AuditTask | None:
    """按 task_id 查询任务。"""
    stmt = select(AuditTask).where(AuditTask.task_id == task_id)
    return session.execute(stmt).scalar_one_or_none()


def update_status(
    session: Session,
    task_id: str,
    status: TaskStatus,
    current_step: str | None = None,
    error_message: str | None = None,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    increment_retry: bool = False,
) -> None:
    """更新任务状态与进度。进度取自 TASK_PROGRESS 映射。"""
    values: dict[str, Any] = {
        "status": status.value,
        "progress": AuditTask.progress if status == TaskStatus.failed else TASK_PROGRESS.get(status, 85),
    }
    if current_step is not None:
        values["current_step"] = current_step
    if error_message is not None:
        values["error_message"] = error_message
    elif status not in (TaskStatus.failed, TaskStatus.manual_review):
        values["error_message"] = None
    if started_at is not None:
        values["started_at"] = started_at
    if finished_at is not None:
        values["finished_at"] = finished_at
    if increment_retry:
        values["retry_count"] = AuditTask.retry_count + 1
    session.execute(
        update(AuditTask).where(AuditTask.task_id == task_id).values(**values)
    )


def list_pending_reviews(session: Session) -> list[AuditTask]:
    """列出待人工复核的任务。"""
    stmt = select(AuditTask).where(AuditTask.status == TaskStatus.manual_review.value)
    return list(session.execute(stmt).scalars().all())


# ---- 步骤日志（幂等重试辅助） ----


def start_step(
    session: Session, task_id: str, step: str, detail: dict | None = None
) -> StepClaim:
    """Atomically claim a step for execution.

    INSERT claims a new step.  On conflict, only failed/skipped rows may be
    transitioned back to started.  PostgreSQL evaluates the conditional
    update while holding the unique-key conflict lock, so concurrent workers
    cannot both receive an execution claim.
    """
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    values = {"task_id": task_id, "step": step, "status": "started", "detail": detail,
              "started_at": now, "finished_at": None, "duration_ms": None}
    stmt = insert(TaskStepLog).values(**values).on_conflict_do_update(
        constraint="uq_task_step_log_task_step",
        set_=values,
        where=TaskStepLog.status.in_(["failed", "skipped"]),
    ).returning(TaskStepLog)
    log = session.execute(stmt).scalar_one_or_none()
    if log is not None:
        return StepClaim(log=log, claimed=True)
    # Existing started/completed rows (or a concurrent worker's claim) are
    # returned unchanged and never written by this call.
    existing = session.execute(select(TaskStepLog).where(
        TaskStepLog.task_id == task_id, TaskStepLog.step == step
    )).scalar_one()
    return StepClaim(log=existing, claimed=False)


def complete_step(
    session: Session,
    task_id: str,
    step: str,
    duration_ms: int | None = None,
    detail: dict | None = None,
) -> None:
    """记录步骤完成。"""
    session.execute(update(TaskStepLog).where(TaskStepLog.task_id == task_id, TaskStepLog.step == step,
        TaskStepLog.status != "completed").values(
        status="completed", duration_ms=duration_ms, detail=detail,
        finished_at=datetime.now(timezone.utc).replace(tzinfo=None)))


def fail_step(
    session: Session,
    task_id: str,
    step: str,
    duration_ms: int | None = None,
    detail: dict | None = None,
) -> None:
    """记录步骤失败。"""
    session.execute(update(TaskStepLog).where(TaskStepLog.task_id == task_id, TaskStepLog.step == step,
        TaskStepLog.status != "completed").values(
        status="failed", duration_ms=duration_ms, detail=detail,
        finished_at=datetime.now(timezone.utc).replace(tzinfo=None)))


def skip_step(session: Session, task_id: str, step: str, detail: dict | None = None) -> None:
    """记录步骤跳过（幂等重试时跳过已完成步骤）。"""
    session.execute(update(TaskStepLog).where(TaskStepLog.task_id == task_id, TaskStepLog.step == step,
        TaskStepLog.status != "completed").values(
        status="skipped", detail=detail, finished_at=datetime.now(timezone.utc).replace(tzinfo=None)))


def reset_steps(
    session: Session,
    task_id: str,
    steps: list[str],
    detail: dict | None = None,
) -> None:
    """将指定步骤重置为可重新 claim 的失败态。"""
    if not steps:
        return
    session.execute(
        update(TaskStepLog)
        .where(TaskStepLog.task_id == task_id, TaskStepLog.step.in_(steps))
        .values(
            status="failed",
            detail=detail or {"retry_requested": True},
            duration_ms=None,
            finished_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
    )


def is_step_completed(session: Session, task_id: str, step: str) -> bool:
    """判断某步骤是否已完成（用于幂等跳过）。"""
    stmt = (
        select(TaskStepLog)
        .where(
            TaskStepLog.task_id == task_id,
            TaskStepLog.step == step,
            TaskStepLog.status == "completed",
        )
        .limit(1)
    )
    return session.execute(stmt).first() is not None


def get_step_log(session: Session, task_id: str, step: str) -> TaskStepLog | None:
    """读取指定步骤日志。"""
    stmt = select(TaskStepLog).where(TaskStepLog.task_id == task_id, TaskStepLog.step == step)
    return session.execute(stmt).scalar_one_or_none()
