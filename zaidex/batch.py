"""Batch Conversion: a queue of files, each with its own result format, run safely and reported honestly."""
from __future__ import annotations

import csv
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import core
from .model import Options, Result
from .util import human_size, size_of

STATUSES = ("waiting", "running", "done", "failed", "cancelled", "skipped")


@dataclass
class BatchItem:
    sources: list
    steps: list
    status: str = "waiting"
    result: Optional[Result] = None
    attempts: int = 0

    @property
    def name(self) -> str:
        return ", ".join(Path(s).name for s in self.sources[:3]) + (" …" if len(self.sources) > 3 else "")

    @property
    def message(self) -> str:
        if self.result is None:
            return ""
        if self.status == "failed":
            return self.result.error or "failed"
        if self.status == "skipped":
            return (self.result.warnings or ["skipped"])[0]
        return "; ".join(self.result.warnings[:2])


class BatchSession:
    """items[i].steps is chosen per file; `run()` processes what is waiting, `retry_failed()` what failed."""

    def __init__(self, items: list, opts: Optional[Options] = None):
        self.items = items
        self.opts = opts or Options()

    def indices(self, statuses: tuple) -> list[int]:
        return [i for i, it in enumerate(self.items) if it.status in statuses]

    def run(self, indices: Optional[list] = None, *, cancel: Optional[threading.Event] = None,
            progress: Optional[Callable] = None, on_item: Optional[Callable] = None) -> None:
        """progress(overall_fraction, index, item_fraction, message). Items not reached stay 'waiting'."""
        cancel = cancel or threading.Event()
        todo = indices if indices is not None else self.indices(("waiting", "cancelled"))
        n = len(todo)
        keep = [Path(s) for it in self.items for s in it.sources]          # protected from "replace"
        keep += [o for it in self.items if it.result for o in it.result.outputs]
        for pos, i in enumerate(todo):
            if cancel.is_set():
                break
            item = self.items[i]
            item.status, item.result = "running", None
            item.attempts += 1
            if on_item:
                on_item(i, item)

            def prog(frac, msg="", pos=pos, i=i):
                if progress:
                    progress((pos + frac) / max(1, n), i, frac, msg)

            r = core.run_job(item.sources, item.steps, self.opts, cancel=cancel, progress=prog, keep=keep)
            keep += r.outputs
            item.result = r
            if r.cancelled:
                item.status = "cancelled"
            elif not r.ok:
                item.status = "failed"
            elif not r.outputs and r.report.get("skipped"):
                item.status = "skipped"
            else:
                item.status = "done"
            if on_item:
                on_item(i, item)
            if item.status == "cancelled":
                break
        if progress and not cancel.is_set():
            progress(1.0, todo[-1] if todo else 0, 1.0, "")

    def retry_failed(self, **kw) -> None:
        self.run(self.indices(("failed",)), **kw)

    def summary(self) -> dict:
        counts = {s: sum(1 for it in self.items if it.status == s) for s in STATUSES}
        before = after = 0
        for it in self.items:
            if it.status == "done" and it.result:
                before += sum(size_of(s) for s in it.sources if Path(s).exists())
                after += sum(size_of(o) for o in it.result.outputs if Path(o).exists())
        pct = round((after - before) / before * 100) if before else 0
        return {**counts, "total": len(self.items), "bytes_before": before, "bytes_after": after, "change_percent": pct}

    def rows(self) -> list[dict]:
        out = []
        for it in self.items:
            r = it.result
            before = sum(size_of(s) for s in it.sources if Path(s).exists())
            after = sum(size_of(o) for o in (r.outputs if r else []) if Path(o).exists())
            out.append({"file": it.name, "steps": " + ".join(s.label() for s in it.steps), "status": it.status,
                        "output": ", ".join(Path(o).name for o in (r.outputs if r else [])),
                        "size_before": before, "size_after": after,
                        "change_percent": round((after - before) / before * 100) if (before and after) else "",
                        "seconds": round(r.seconds, 2) if r else "", "message": it.message})
        return out

    def report_csv(self, path: Path) -> Path:
        rows = self.rows()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["file"])
            w.writeheader()
            w.writerows(rows)
        return Path(path)

    def report_text(self) -> str:
        s = self.summary()
        lines = [f"ZAIDEX batch report - {time.strftime('%Y-%m-%d %H:%M')}",
                 f"Files: {s['total']}   done: {s['done']}   failed: {s['failed']}   skipped: {s['skipped']}   "
                 f"cancelled: {s['cancelled']}   waiting: {s['waiting']}"]
        if s["bytes_before"]:
            lines.append(f"Size: {human_size(s['bytes_before'])} -> {human_size(s['bytes_after'])} ({s['change_percent']:+d}%)")
        lines.append("")
        for row in self.rows():
            tail = f"  - {row['message']}" if row["message"] else ""
            lines.append(f"[{row['status'].upper():9}] {row['file']}  ({row['steps']}){tail}")
        return "\n".join(lines)
