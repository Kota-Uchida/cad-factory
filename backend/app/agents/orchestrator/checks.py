"""Engineering checks (DESIGN §6.1): advisory reports on the merged assembly.

They run in the background after every checkpoint (and at startup and after a reset) so they
never delay ``run.finished``, and on demand from ``POST /api/checks``. Results arrive as a
``checks.report`` event; the bus replays the last one to new clients.
"""

from __future__ import annotations

import asyncio
import logging

from ...cad.checks import run_checks
from ...cad.runner import load_geometry
from ...models.checks import ChecksResult
from ...models.events import ChecksReport

log = logging.getLogger(__name__)


class ChecksMixin:
    async def check_assembly(self, run_id: str | None = None) -> ChecksResult:
        """Check the current last good assembly and publish the report."""
        async with self.checks_lock:
            builds = dict(self.last_good)
            commit = self.repo.head()
            spec = self.store.build_spec()
            owned = set(builds) - self.template_parts()

            def work():
                geoms = {p: load_geometry(b) for p, b in builds.items()}
                return run_checks(geoms, spec, owned)

            findings, mass, ms = await asyncio.to_thread(work)
            self._checks_n += 1
            result = ChecksResult(report_id=f"c{self._checks_n}", commit=commit,
                                  parts=sorted(builds), findings=findings, mass=mass,
                                  duration_ms=round(ms, 1))
            self.emit(ChecksReport, run_id=run_id, result=result)
            return result

    def schedule_checks(self, run_id: str | None = None) -> None:
        """Run the checks in the background (if AUTO_CHECKS is on); errors are only logged."""
        if not self.settings.auto_checks:
            return

        async def go():
            try:
                await self.check_assembly(run_id)
            except Exception as e:
                log.exception("engineering checks failed")
                self.log(f"engineering checks failed: {e}", level="warning")

        task = asyncio.get_running_loop().create_task(go())
        self.background.add(task)
        task.add_done_callback(self.background.discard)
