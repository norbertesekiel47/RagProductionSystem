"""Load the handbook snapshot into the old system, using the old system's own ingestion code.

Run it with the old checkout's Python, from the old checkout's `backend` folder. See README.md here.
Older versions go first, so the old version chain works as its authors meant it to. Each page's group
becomes its `access_level`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import structlog  # noqa: E402

structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
from app.ingestion.pipeline import Pipeline  # noqa: E402

CORPUS = Path(__file__).resolve().parents[2] / "corpus"


async def main(parallel: int) -> None:
    pages = json.loads((CORPUS / "manifest.json").read_text())
    gate = asyncio.Semaphore(parallel)
    started = time.time()

    async def load(page: dict) -> None:
        async with gate:
            for attempt in range(3):
                try:
                    result = await Pipeline().run(
                        str(CORPUS / "pages" / page["file"]),
                        filename=page["file"],
                        source_uri=page["source"],
                        department=page["group"],
                        access_level=page["group"],
                    )
                    break
                except Exception as error:  # noqa: BLE001 - report and try again
                    result = {"status": f"error {type(error).__name__}: {str(error)[:120]}", "chunk_count": 0}
                    await asyncio.sleep(5 * (attempt + 1))
            print(f"{time.time() - started:6.0f}s {result['status']} {result['chunk_count']} {page['file']}", flush=True)

    for current in (False, True):
        await asyncio.gather(*(load(page) for page in pages if page["current"] is current))


asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 8))
