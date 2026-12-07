"""Timezone-aware recurring production slots and durable queue execution.

This is application-owned scheduling logic. A host such as GitHub Actions, cron, or a
persistent worker must invoke ``enqueue_day`` and ``run_due``; this module does not
create an unattended cloud schedule by itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import json
import os
from typing import Any, Callable, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .state import StateStore


class ScheduleError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ProductionSlot:
    slot_id: str
    local_time: str
    scheduled_at_utc: str
    timezone_name: str
    day: str

    @property
    def content_key(self) -> str:
        return f"daily-slot:{self.day}:{self.timezone_name}:{self.local_time}"


@dataclass(frozen=True, slots=True)
class ExecutionOutcome:
    slot_id: str
    status: str
    detail: str | None = None


def parse_slot_times(raw: str | None, target: int) -> tuple[time, ...]:
    defaults = ("07:00", "12:00", "18:00", "15:00", "20:00")
    values = [part.strip() for part in (raw.split(",") if raw else defaults[:target]) if part.strip()]
    if len(values) < target or len(set(values)) != len(values):
        raise ScheduleError("PUBLISH_TIMES must contain at least target distinct HH:MM slots")
    result: list[time] = []
    for value in values:
        try:
            hour, minute = map(int, value.split(":"))
            result.append(time(hour, minute))
        except (ValueError, TypeError):
            raise ScheduleError(f"Invalid schedule time: {value}; expected HH:MM") from None
    return tuple(sorted(result)[:target])


class DailyScheduler:
    def __init__(self, *, target: int = 3, timezone_name: str = "Asia/Dhaka",
                 times: Sequence[time] | None = None):
        if not 3 <= target <= 5:
            raise ScheduleError("daily production target must be between 3 and 5")
        self.target = target
        self.timezone_name = timezone_name
        try:
            self.tz = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            raise ScheduleError(f"Unknown time zone: {timezone_name}") from None
        self.times = tuple(times) if times is not None else parse_slot_times(os.getenv("PUBLISH_TIMES"), target)
        if len(self.times) < target or len(set(self.times)) != len(self.times):
            raise ScheduleError("At least target distinct local times are required")

    def plan_day(self, day: date) -> tuple[ProductionSlot, ...]:
        slots = []
        for index, local_time in enumerate(sorted(self.times)[:self.target], start=1):
            local = datetime.combine(day, local_time, tzinfo=self.tz)
            utc = local.astimezone(timezone.utc)
            slots.append(ProductionSlot(f"{day.isoformat()}-{index:02d}", local_time.strftime("%H:%M"),
                                        utc.isoformat(timespec="seconds"), self.timezone_name, day.isoformat()))
        return tuple(slots)

    def enqueue_day(self, store: StateStore, day: date) -> tuple[ProductionSlot, ...]:
        slots = self.plan_day(day)
        for slot in slots:
            store.create_job(slot.slot_id, slot.content_key, "scheduled_long_video",
                             {"slot_id": slot.slot_id, "local_time": slot.local_time,
                              "scheduled_at_utc": slot.scheduled_at_utc,
                              "timezone": slot.timezone_name, "day": slot.day})
        return slots

    def run_due(self, store: StateStore, executor: Callable[[dict[str, Any]], Any], *,
                now: datetime | None = None, max_attempts: int = 3) -> list[ExecutionOutcome]:
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        outcomes = []
        due_jobs = []
        for job in store.list_jobs(limit=500):
            if job["kind"] != "scheduled_long_video" or job["status"] not in {"queued", "failed"}:
                continue
            full = store.get_job(job["job_id"])
            scheduled = datetime.fromisoformat(full["payload"]["scheduled_at_utc"])
            if scheduled > current:
                continue
            due_jobs.append((scheduled, job["job_id"], full))
        for _, job_id, full in sorted(due_jobs, key=lambda item: (item[0], item[1])):
            if not store.claim_job(job_id, max_attempts=max_attempts):
                continue
            try:
                result = executor(full)
                store.checkpoint(job_id, "production_finished", status="complete",
                                 output={"executor_result": result if isinstance(result, dict) else {"result": str(result)}})
                outcomes.append(ExecutionOutcome(job_id, "complete"))
            except Exception as exc:
                # Store only exception class; provider errors can include user content or secrets.
                store.fail(job_id, "production", f"Executor error ({type(exc).__name__})")
                outcomes.append(ExecutionOutcome(job_id, "failed", type(exc).__name__))
        return outcomes
