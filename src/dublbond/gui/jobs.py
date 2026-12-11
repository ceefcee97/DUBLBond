"""Spawn-isolated generation jobs for the local GUI."""

import multiprocessing as mp
import queue
from dataclasses import dataclass, field
from time import monotonic
from typing import Any
from uuid import uuid4

from ..api import generate
from ..config import Config
from ..fragments import FragmentTemplate
from ..libraries import Palette
from ..projects import Project, load_project, new_project, project_bytes

WORKER_TIMEOUT = 305.0
CANCEL_GRACE = 5.0


def _worker(
    source: bytes,
    config_json: str,
    cancellation: Any,
    messages: Any,
    palette_json: str | None,
    fragments_json: tuple[str, ...],
) -> None:
    """Run the real core in a spawned child, exchanging bounded immutable messages."""
    try:
        config = Config.model_validate_json(config_json)
        if config.optimization.time_limit is None:
            options = config.optimization.model_copy(update={"time_limit": 300.0})
            config = config.model_copy(update={"optimization": options})
        palette = Palette.model_validate_json(palette_json) if palette_json else None
        fragments = tuple(FragmentTemplate.model_validate_json(item) for item in fragments_json)
        messages.put(
            {"kind": "progress", "stage": "Preparing source", "evaluations": 0, "limit": None}
        )

        def report(attempted: int, limit: int) -> None:
            if attempted == 1 or attempted % 5 == 0:
                messages.put(
                    {
                        "kind": "progress",
                        "stage": "Building candidates",
                        "evaluations": attempted,
                        "limit": limit,
                    }
                )

        result = generate(
            source,
            config=config,
            cancellation=cancellation.is_set,
            palette=palette,
            fragments=fragments,
            progress=report,
        )
        search = result.search
        messages.put(
            {
                "kind": "result",
                "status": result.status,
                "termination": search.termination if search else result.status,
                "evaluations": search.discrete_evaluations if search else None,
                "project": project_bytes(new_project(source, result)),
                "diagnostics": [item.model_dump(mode="json") for item in result.diagnostics],
            }
        )
    except Exception as exc:
        messages.put({"kind": "error", "message": str(exc)})


@dataclass(slots=True)
class Job:
    """Server-owned record for one process and its observed state."""

    id: str
    workspace_id: str
    process: Any
    cancellation: Any
    messages: Any
    started: float = field(default_factory=monotonic)
    cancelled_at: float | None = None
    status: str = "running"
    progress: dict[str, Any] = field(default_factory=dict)
    project: Project | None = None
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    published: bool = False

    @property
    def active(self) -> bool:
        return self.status in {"running", "cancelling"}

    def response(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "workspace_id": self.workspace_id,
            "status": self.status,
            "progress": self.progress,
            "diagnostics": self.diagnostics,
            "elapsed": monotonic() - self.started,
            "valid_candidates": len(self.project.record.runs[-1].candidates) if self.project else 0,
        }


class Jobs:
    """Own at most one active job and preserve terminal results for reconnecting clients."""

    def __init__(self) -> None:
        self.context = mp.get_context("spawn")
        self.jobs: dict[str, Job] = {}

    def start(
        self,
        workspace_id: str,
        source: bytes,
        config: Config,
        *,
        palette: Palette | None = None,
        fragments: tuple[FragmentTemplate, ...] = (),
    ) -> Job:
        self.drain()
        if any(item.active for item in self.jobs.values()):
            raise ValueError("Another generation job is already active.")
        if len(self.jobs) >= 40:
            oldest = min(self.jobs.values(), key=lambda job: job.started)
            oldest.process.join(timeout=0.1)
            oldest.messages.close()
            del self.jobs[oldest.id]
        cancellation = self.context.Event()
        messages = self.context.Queue()
        process = self.context.Process(
            target=_worker,
            args=(
                source,
                config.model_dump_json(),
                cancellation,
                messages,
                palette.model_dump_json() if palette is not None else None,
                tuple(item.model_dump_json() for item in fragments),
            ),
        )
        identifier = uuid4().hex
        job = Job(identifier, workspace_id, process, cancellation, messages)
        process.start()
        self.jobs[identifier] = job
        return job

    def cancel(self, job: Job) -> None:
        if job.status == "running":
            job.cancellation.set()
            job.cancelled_at = monotonic()
            job.status = "cancelling"

    def drain(self) -> None:
        for job in self.jobs.values():
            if not job.active:
                continue
            while True:
                try:
                    message = job.messages.get_nowait()
                except queue.Empty:
                    break
                if message["kind"] == "progress":
                    job.progress = message
                elif message["kind"] == "result":
                    job.project = load_project(message["project"])
                    job.diagnostics = message["diagnostics"]
                    job.status = {
                        "completed": "completed",
                        "partial": "partial",
                        "infeasible": "failed",
                    }[message["status"]]
                    if (
                        message["termination"] == "cancelled"
                        and not job.project.record.runs[-1].candidates
                    ):
                        job.status = "cancelled"
                    job.progress = {**job.progress, "evaluations": message["evaluations"]}
                else:
                    job.status = "failed"
                    job.diagnostics = [{"code": "generation_worker", "message": message["message"]}]
            if not job.active:
                job.process.join(timeout=0.1)
            elif job.cancelled_at is not None and monotonic() - job.cancelled_at > CANCEL_GRACE:
                job.process.terminate()
                job.process.join(timeout=0.5)
                job.status = "cancelled"
            elif monotonic() - job.started > WORKER_TIMEOUT:
                job.process.terminate()
                job.process.join(timeout=0.5)
                job.status = "failed"
                job.diagnostics = [
                    {"code": "worker_timeout", "message": "The generation worker timed out."}
                ]
            elif job.process.exitcode is not None:
                job.status = "failed"
                job.diagnostics = [
                    {
                        "code": "worker_exit",
                        "message": "The generation worker exited before returning a result.",
                    }
                ]
                job.process.join(timeout=0.1)

    def close(self) -> None:
        for job in self.jobs.values():
            if job.process.is_alive():
                job.cancellation.set()
                job.process.join(timeout=0.5)
                if job.process.is_alive():
                    job.process.terminate()
                    job.process.join(timeout=0.5)
            job.messages.close()
