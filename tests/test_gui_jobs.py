"""Exercise the desktop application's spawn boundary and recovery."""

from time import monotonic, sleep

from dublbond.config import Config, GenerationSettings, OptimizationSettings
from dublbond.gui.jobs import Jobs

SOURCE = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 40">
  <path d="M5 30 30 10 55 30 90 10" fill="none" stroke="black"/></svg>"""


def test_real_worker_exit_does_not_block_a_retried_run() -> None:
    jobs = Jobs()
    config = Config(
        generation=GenerationSettings(mode="outline", num_candidates=2),
        optimization=OptimizationSettings(effort="quick", evaluation_budget=10),
    )
    try:
        failed = jobs.start("project", SOURCE, config)
        failed.process.terminate()
        failed.process.join(timeout=10)
        jobs.drain()
        assert failed.status == "failed"
        assert failed.diagnostics[0]["code"] == "worker_exit"
        assert failed.project is None

        second = jobs.start("project", SOURCE, config)
        deadline = monotonic() + 30
        while second.active and monotonic() < deadline:
            jobs.drain()
            sleep(0.05)
        assert second.status in {"partial", "completed"}
        assert second.project is not None
        candidates = second.project.record.runs[-1].candidates
        assert candidates
        assert all(record.report.valid for record in candidates)
    finally:
        jobs.close()
