"""The product brief and the design review of requests against it (DESIGN §5.4)."""

from __future__ import annotations

import asyncio
import logging

from ...models.events import (
    BriefUpdated,
    ReviewNoted,
    ReviewRequired,
    ReviewResolved,
)
from ..brief import BRIEF_FIELDS, brief_note_text, review

log = logging.getLogger(__name__)


class DesignReviewMixin:
    def brief(self) -> dict | None:
        notes = self.store.load()
        if "brief" not in notes:
            return None
        fm = notes["brief"].frontmatter
        return {k: fm.get(k) for k in BRIEF_FIELDS}

    def brief_rev(self) -> int:
        notes = self.store.load()
        return notes["brief"].rev if "brief" in notes else 0

    def write_brief(self, brief: dict, changes: list[str]) -> int:
        rev = self.brief_rev() + 1
        (self.ws / "spec" / "brief.md").write_text(brief_note_text(brief, rev), encoding="utf-8")
        self.repo.commit(f"brief rev {rev}: {brief.get('product', '')}"
                         + ("\n\n" + "\n".join(f"- {c}" for c in changes) if changes else ""),
                         author="human", paths=["spec/brief.md"])
        self.emit(BriefUpdated, run_id=None, rev=rev, product=brief.get("product", ""),
                  changes=changes)
        self.log(f"product brief rev {rev} confirmed" + (f": {'; '.join(changes)}" if changes
                                                          else ""))
        return rev

    async def review_gate(self, request: str) -> str | None:
        async with self.review_lock:
            return await self._review_gate(request)

    async def _review_gate(self, request: str) -> str | None:
        """Judge the request against the brief. Returns the request to execute, or None."""
        if self.provider == "mock":
            from ..demo import mock

            self.log("Design review: checking the request against the product brief…")
            res = await mock.review(self, request)
        elif self.provider != "openai" or not self.brief():
            return request
        else:
            self.log("Design review: checking the request against the product brief…")
            res = await review(self, request, self.references_text())
        severity = {p["id"]: p.get("severity", "guideline")
                    for p in (self.brief() or {}).get("principles") or []}
        critical = [c for c in res["conflicts"] if severity.get(c["principle_id"]) == "critical"]
        if res["verdict"] == "conflict" and not critical:
            res["verdict"] = "note"  # only critical principles may stop the user's request
        if res["verdict"] == "aligned":
            self.log(f"Design review: aligned — {res['summary']}")
            return request
        if res["verdict"] == "note":
            self.emit(ReviewNoted, request=request, summary=res["summary"],
                      conflicts=res["conflicts"])
            self.log(f"Design review note (proceeding): {res['summary']}")
            return request
        res["conflicts"] = critical
        self._review_n += 1
        rid = f"rv{self._review_n}"
        loop = asyncio.get_running_loop()
        self.pending_review = {"id": rid, "res": res, "request": request,
                               "future": loop.create_future()}
        self.emit(ReviewRequired, review_id=rid, request=request, verdict=res["verdict"],
                  summary=res["summary"], conflicts=res["conflicts"],
                  alternatives=res["alternatives"])
        self.log(f"Design review: {res['verdict']} — waiting for your decision", level="warning")
        try:
            decision, alt = await self.pending_review["future"]
        except asyncio.CancelledError:  # e.g. the agent was stopped: withdraw the question
            self.emit(ReviewResolved, review_id=rid, decision="cancel", prompt="")
            raise
        finally:
            self.pending_review = None
        if decision == "alternative":
            chosen = res["alternatives"][alt]["prompt"]
        elif decision == "proceed":
            names = ", ".join(c["principle_id"] for c in res["conflicts"]) or "the brief"
            chosen = (f"{request}\n\n(The user reviewed the conflict with {names} and decided "
                      "to proceed anyway. Do exactly what was asked.)")
        else:
            chosen = ""
        self.emit(ReviewResolved, review_id=rid, decision=decision, prompt=chosen)
        return chosen or None

    def resolve_review(self, decision: str, alternative: int | None) -> str:
        pr = self.pending_review
        if pr is None:
            raise RuntimeError("no design review is waiting")
        if decision == "alternative":
            alts = pr["res"]["alternatives"]
            if alternative is None or not 0 <= alternative < len(alts):
                raise ValueError(f"alternative must be 0..{len(alts) - 1}")
        pr["future"].set_result((decision, alternative))
        return decision
