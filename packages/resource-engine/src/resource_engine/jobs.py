"""Background work in one process: periodic jobs and long-running services.

```python
runner = JobRunner(locks=SqlAlchemyLocks(sessions, locks_table(metadata)))
runner.add("outbox", OutboxRelay(uow, publisher), every=1)
runner.add("audit", AuditJanitor(uow, retention=..., sealer=sealer), at="03:00")
runner.add("hourly", Sync(...), cron="5 * * * *")
runner.add_service("billing", MessageConsumer(source, processor))
await runner.run_forever()
```

A job is anything with ``run_once()`` or an async callable. ``single=True``
jobs take a lease from the ``LockProvider`` before each run, so they run on one
worker at a time however many workers are started. Jobs with ``at=`` or
``cron=`` run at wall-clock times, once per slot across all workers (see
``resource_engine.schedules``). Services are objects with
``run_forever(stop=...)`` (``MessageConsumer``) and run until the runner stops.

With ``activity=`` an ``ActivityLog`` the runner reports to the explorer
(docs/explorer.md#jobs): it registers its jobs and their schedules, records
every run, and runs the jobs someone asked to "run now", through
``run_job`` so leases hold. See docs/jobs.md.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import os
import socket
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol, override

from resource_engine.errors import ConfigurationError
from resource_engine.logs import bind_log_context
from resource_engine.ports.locks import LockProvider
from resource_engine.schedules import Cron, zone
from resource_engine.schedules import at as at_times
from resource_engine.tracing import get_tracer

logger = logging.getLogger("resource_engine.jobs")

type Outcome = Literal["ok", "failed", "skipped"]


class JobObserver(Protocol):
    """Called after every job run: ``(job, outcome, seconds, error)``.
    ``skipped`` means a ``single`` job's lease was held by another worker."""

    def __call__(
        self, job: str, outcome: Outcome, seconds: float, error: BaseException | None
    ) -> Awaitable[None] | None:
        """Observe one job run."""
        ...


@dataclass
class Job:
    """A job the worker runs every ``every`` seconds, or at the slots of its
    ``schedule`` (``at=`` / ``cron=``); ``single`` ones hold a lease so only
    one worker runs them."""

    name: str
    run: Callable[[], Awaitable[Any]]
    every: float
    single: bool = False
    ttl: timedelta = field(default_factory=lambda: timedelta(minutes=10))
    run_at_start: bool = True
    schedule: Cron | None = None
    catch_up: timedelta = timedelta(0)


@dataclass
class Service:
    """A long-running service the worker starts and stops with the jobs."""

    name: str
    target: Any


@dataclass(frozen=True)
class JobRun:
    """The result of one run of a job."""

    job: str
    outcome: Outcome
    seconds: float
    result: Any = None
    error: BaseException | None = None


def default_owner() -> str:
    """An owner name unique to this process: host, process id and a random part."""
    return f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def _seconds(value: float | timedelta) -> float:
    return value.total_seconds() if isinstance(value, timedelta) else float(value)


class JobRunner:
    """Runs periodic jobs and services until stopped.

    Args:
        locks: Needed for ``single`` jobs.
        owner: This worker's name in leases (host, pid and a random suffix by
            default).
        observers: ``JobObserver`` callbacks, for metrics. Failures are logged
            and ignored.
        activity: An ``ActivityLog``: the jobs, their runs and "run now"
            requests, shared with the explorer.
        requests_every: Seconds between checks for "run now" requests.
        heartbeat: Seconds between re-registrations of the jobs (the
            explorer lists the workers seen recently).
        timezone: Time zone of ``at=`` and ``cron=`` jobs that don't name
            one (an IANA name; UTC by default).
        clock: Returns the current time (aware); for tests.
    """

    def __init__(
        self,
        *,
        locks: LockProvider | None = None,
        owner: str | None = None,
        observers: Sequence[JobObserver] = (),
        activity: Any = None,
        requests_every: float = 2.0,
        heartbeat: float = 60.0,
        timezone: str | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.locks = locks
        self.owner = owner or default_owner()
        self.observers = list(observers)
        self.activity = activity
        self.requests_every = requests_every
        self.heartbeat = heartbeat
        self.timezone = zone(timezone)
        self.clock = clock or (lambda: datetime.now(UTC))
        if activity is not None:
            self.observers.append(ActivityJobObserver(activity, self.owner))
        self.jobs: dict[str, Job] = {}
        self.services: dict[str, Service] = {}

    # ----------------------------------------------------------- registration

    def add(
        self,
        name: str,
        target: Any,
        *,
        every: float | timedelta | None = None,
        at: str | Sequence[str] | None = None,
        cron: str | None = None,
        timezone: str | None = None,
        catch_up: timedelta | None = None,
        single: bool = False,
        ttl: timedelta | None = None,
        run_at_start: bool | None = None,
    ) -> Job:
        """Add a periodic job: ``target.run_once()`` or ``await target()``.

        Give exactly one of ``every``, ``at`` or ``cron``.

        Args:
            every: Pause between the end of a run and the start of the next.
            at: Wall-clock times of day, ``"07:00"`` or a list of them.
            cron: A five-field cron expression, such as ``"0 7 * * mon-fri"``.
            timezone: Time zone of ``at`` and ``cron`` (the runner's by default).
            catch_up: A worker that starts this long after a slot nobody ran
                (a deploy, a crash) runs it; missed slots are skipped otherwise.
                ``at`` and ``cron`` jobs run once per slot across workers, so
                they need ``locks``.
            single: Run on one worker at a time (needs ``locks``).
            ttl: How long the lease lasts (10 minutes by default). The worker
                renews it every third of the ttl while the job runs; it's how
                long the others wait when a worker dies holding it.
            run_at_start: Run as soon as the runner starts, then every
                ``every``; otherwise wait first (``every`` jobs only).
        """
        self._check_name(name)
        given = [k for k, v in (("every", every), ("at", at), ("cron", cron)) if v is not None]
        if len(given) != 1:
            raise ConfigurationError(
                f"Job {name!r}: give exactly one of every=, at= or cron=, not "
                f"{', '.join(given) or 'none'}",
                doc="docs/jobs.md#jobs",
            )
        schedule: Cron | None = None
        if every is None:
            if run_at_start is not None:
                raise ConfigurationError(
                    f"Job {name!r}: run_at_start applies to every= jobs only",
                    hint="Scheduled jobs run at their slots; catch_up= runs a missed one.",
                    doc="docs/jobs.md#clock-times-and-cron",
                )
            if self.locks is None:
                raise ConfigurationError(
                    f"Job {name!r} runs at={at!r} cron={cron!r} but the runner has no locks",
                    hint="Each slot runs once across workers: pass JobRunner(locks="
                    "SqlAlchemyLocks(...)), or InMemoryLocks() for a single worker.",
                    doc="docs/jobs.md#clock-times-and-cron",
                )
            tz = zone(timezone) if timezone is not None else self.timezone
            schedule = Cron.parse(cron, tz) if cron is not None else at_times(at or (), tz)
            single = True
        elif timezone is not None or catch_up is not None:
            raise ConfigurationError(
                f"Job {name!r}: timezone= and catch_up= apply to at= and cron= jobs",
                doc="docs/jobs.md#clock-times-and-cron",
            )
        interval = _seconds(every) if every is not None else 0.0
        if every is not None and interval <= 0:
            raise ConfigurationError(f"Job {name!r}: every must be positive")
        if catch_up is not None and catch_up < timedelta(0):
            raise ConfigurationError(f"Job {name!r}: catch_up can't be negative")
        if single and self.locks is None:
            raise ConfigurationError(
                f"Job {name!r} is single but the runner has no locks",
                hint="Pass JobRunner(locks=SqlAlchemyLocks(...)) or InMemoryLocks() "
                "for a single worker.",
                doc="docs/jobs.md#one-worker-at-a-time",
            )
        run = getattr(target, "run_once", None) or target
        if not callable(run):
            raise ConfigurationError(f"Job {name!r}: needs run_once() or a callable")
        job = Job(
            name,
            run,
            interval,
            single,
            ttl or timedelta(minutes=10),
            True if run_at_start is None else run_at_start,
            schedule,
            catch_up or timedelta(0),
        )
        if job.ttl <= timedelta(0):
            raise ConfigurationError(f"Job {name!r}: ttl must be positive")
        self.jobs[name] = job
        return job

    def add_service(self, name: str, target: Any) -> Service:
        """Add a long-running service: ``await target.run_forever(stop=event)``."""
        self._check_name(name)
        if not callable(getattr(target, "run_forever", None)):
            raise ConfigurationError(f"Service {name!r}: needs run_forever(stop=...)")
        service = Service(name, target)
        self.services[name] = service
        return service

    def _check_name(self, name: str) -> None:
        if name in self.jobs or name in self.services:
            raise ConfigurationError(f"A job or service named {name!r} already exists")

    # ---------------------------------------------------------------- running

    async def _keep_lease(self, job: Job) -> None:
        """Renew a single job's lease every third of its ttl while it runs, so
        a run longer than the ttl doesn't let another worker start it too.
        Leases of workers that die still expire after the ttl."""
        assert self.locks is not None
        every = job.ttl.total_seconds() / 3
        while True:
            await asyncio.sleep(every)
            try:
                if not await self.locks.acquire(job.name, self.owner, job.ttl):
                    logger.warning("Job %s: another worker took the lease mid-run", job.name)
                    return
            except Exception:
                logger.exception("Job %s: renewing the lease failed", job.name)

    async def run_job(self, name: str) -> JobRun:
        """Run one job now (honouring ``single``). Errors are caught and reported."""
        job = self.jobs[name]
        if job.single:
            assert self.locks is not None
            if not await self.locks.acquire(job.name, self.owner, job.ttl):
                run = JobRun(job.name, "skipped", 0.0)
                await self._observe(run)
                return run
        started = time.perf_counter()
        keeper = asyncio.create_task(self._keep_lease(job)) if job.single else None
        try:
            with bind_log_context(job=job.name):
                async with get_tracer().span(
                    f"job {job.name}", attributes={"resource_engine.job": job.name}
                ):
                    result = job.run()
                    if inspect.isawaitable(result):
                        result = await result
            run = JobRun(job.name, "ok", time.perf_counter() - started, result)
        except Exception as exc:
            from resource_engine.reporting import report_error

            with bind_log_context(job=job.name):
                await report_error(exc, where="job", force=True)
            run = JobRun(job.name, "failed", time.perf_counter() - started, error=exc)
        finally:
            if keeper is not None:
                keeper.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await keeper
            if job.single:
                assert self.locks is not None
                try:
                    await self.locks.release(job.name, self.owner)
                except Exception:
                    logger.exception("Job %s: releasing the lease failed", job.name)
        await self._observe(run)
        return run

    async def run_slot(self, name: str, slot: datetime) -> JobRun:
        """Run a scheduled job's ``slot`` unless a worker already has: the
        first to take the slot's lease runs it (``skipped`` for the others).
        The lease is kept until it expires, so a worker that comes late
        doesn't run the slot again."""
        job = self.jobs[name]
        assert self.locks is not None
        lease = f"{job.name}@{slot.astimezone(UTC):%Y-%m-%dT%H:%MZ}"
        if not await self.locks.acquire(lease, self.owner, job.ttl + job.catch_up):
            run = JobRun(job.name, "skipped", 0.0)
            await self._observe(run)
            return run
        return await self.run_job(job.name)

    def next_run(self, name: str) -> datetime | None:
        """When a scheduled job runs next (``None`` for ``every`` jobs)."""
        job = self.jobs[name]
        return job.schedule.next_after(self.clock()) if job.schedule else None

    def describe(self) -> list[Any]:
        """The jobs and their schedules (``JobInfo``), for the explorer."""
        from resource_engine.ports.activity import JobInfo

        return [
            JobInfo(
                job.name,
                job.every,
                job.single,
                job.ttl.total_seconds(),
                job.run_at_start,
                schedule=job.schedule.describe() if job.schedule else None,
                next_run=self.next_run(job.name),
            )
            for job in self.jobs.values()
        ]

    async def register(self) -> None:
        """Tell the activity log which jobs this worker runs."""
        if self.activity is not None:
            await self.activity.register_jobs(self.owner, self.describe())

    async def serve_requests(self) -> int:
        """Run the pending "run now" requests for this worker's jobs; returns
        how many. Each goes through ``run_job``, so a ``single`` job whose lease
        another worker holds is ``skipped``."""
        if self.activity is None or not self.jobs:
            return 0
        requests = await self.activity.claim_requests(self.owner, list(self.jobs))
        for request in requests:
            with bind_log_context(job=request.job):
                logger.info("Job %s: run now, asked by %s", request.job, request.requested_by)
            run = await self.run_job(request.job)
            await self.activity.finish_request(request.id, run.outcome, _error_text(run.error))
        return len(requests)

    async def _serve_activity(self, stop: asyncio.Event) -> None:
        last_beat: float | None = None  # register at once (monotonic time may start near 0)
        while not stop.is_set():
            try:
                if last_beat is None or time.monotonic() - last_beat >= self.heartbeat:
                    await self.register()
                    last_beat = time.monotonic()
                await self.serve_requests()
            except Exception:
                logger.exception("Worker %s: the activity log failed", self.owner)
            if await _wait(stop, self.requests_every):
                return

    async def run_once(self, names: Sequence[str] | None = None) -> list[JobRun]:
        """Run every job once (or only ``names``), in the order they were
        added; for an outside scheduler and tests. Raises ``KeyError`` for
        unknown names."""
        wanted = list(self.jobs) if names is None else list(names)
        unknown = [n for n in wanted if n not in self.jobs]
        if unknown:
            raise KeyError(f"Unknown jobs: {', '.join(unknown)}")
        return [await self.run_job(name) for name in self.jobs if name in wanted]

    async def run_forever(self, stop: asyncio.Event | None = None) -> None:
        """Run jobs on their intervals and every service until ``stop`` is set.
        A service that crashes is logged and restarted after a pause."""
        stop = stop or asyncio.Event()
        if not self.jobs and not self.services:
            raise ConfigurationError("JobRunner has no jobs or services")
        tasks = [
            asyncio.create_task(self._loop(job, stop), name=job.name) for job in self.jobs.values()
        ]
        tasks += [
            asyncio.create_task(self._serve(service, stop), name=service.name)
            for service in self.services.values()
        ]
        if self.activity is not None:
            tasks.append(asyncio.create_task(self._serve_activity(stop), name="activity"))
        logger.info(
            "Worker %s: %d jobs, %d services", self.owner, len(self.jobs), len(self.services)
        )
        try:
            await stop.wait()
        finally:
            stop.set()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _loop(self, job: Job, stop: asyncio.Event) -> None:
        if job.schedule is not None:
            await self._scheduled(job, job.schedule, stop)
            return
        if not job.run_at_start and await _wait(stop, job.every):
            return
        while not stop.is_set():
            await self.run_job(job.name)
            if await _wait(stop, job.every):
                return

    async def _scheduled(self, job: Job, schedule: Cron, stop: asyncio.Event) -> None:
        """Run ``job`` at each slot. Sleeps in steps of at most a minute and
        reads the clock again, so a host that was suspended or a clock that
        moved doesn't fire a slot early; a slot later than its catch-up
        window (a minute at least) is skipped and logged."""
        late_limit = max(job.catch_up, _LATE)
        slot = schedule.next_after(self.clock() - job.catch_up - _LATE)
        while not stop.is_set():
            now = self.clock()
            wait = (slot - now).total_seconds()
            if wait > 0:
                if await _wait(stop, min(wait, 60.0)):
                    return
                continue
            if now - slot > late_limit:
                with bind_log_context(job=job.name):
                    logger.warning("Job %s: missed the %s slot", job.name, slot.isoformat())
            else:
                await self.run_slot(job.name, slot)
            slot = schedule.next_after(slot)

    async def _serve(self, service: Service, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await service.target.run_forever(stop=stop)
            except Exception:
                logger.exception("Service %s crashed; restarting in 5 s", service.name)
            else:
                if not stop.is_set():
                    logger.warning("Service %s returned; restarting in 5 s", service.name)
            if await _wait(stop, 5.0):
                return

    async def _observe(self, run: JobRun) -> None:
        for observer in self.observers:
            try:
                result = observer(run.job, run.outcome, run.seconds, run.error)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.exception("Job observer failed")


#: How late a scheduled slot may start and still run (without catch_up).
_LATE = timedelta(minutes=1)


def _error_text(error: BaseException | None) -> str | None:
    if error is None:
        return None
    code = getattr(error, "code", None)
    message = getattr(error, "message", None) or str(error)
    return f"{code or type(error).__name__}: {message}"[:1000]


class ActivityJobObserver(JobObserver):
    """``JobObserver`` recording every run in an ``ActivityLog`` (added by
    ``JobRunner(activity=...)``)."""

    def __init__(self, log: Any, owner: str) -> None:
        self.log = log
        self.owner = owner

    @override
    async def __call__(
        self, job: str, outcome: Outcome, seconds: float, error: BaseException | None
    ) -> None:
        from resource_engine.ports.activity import JobRunRecord

        await self.log.record_job_run(
            JobRunRecord(job, outcome, seconds, self.owner, _error_text(error))
        )


async def _wait(stop: asyncio.Event, seconds: float) -> bool:
    """Sleep ``seconds`` or until ``stop``; True when stopped."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    return stop.is_set()


__all__ = [
    "ActivityJobObserver",
    "Job",
    "JobObserver",
    "JobRun",
    "JobRunner",
    "Service",
    "default_owner",
]
