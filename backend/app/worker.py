"""Background worker: `python -m app.worker` (one Procrastinate worker, one job at a time).

`python -m app.worker --recover` re-queues jobs cut off by the last shutdown; deploy/run.sh runs it once at
start-up, before any worker. While running, each worker also re-queues the jobs of dead workers (a crashed worker
restarted by run.sh gets its job back within seconds; see app.jobs). See app.jobs / app.tasks.

Why one process per worker with concurrency=1 (deploy/run.sh starts REEL_WORKERS of them): each process holds its
own ML models (Whisper, torch, ONNX OCR, embeddings), which are not safe to drive from several threads at
once, and a native crash in one of them then takes down only that process (run.sh restarts it; its job is
recovered). Only the main worker (REEL_WORKER_ROLE != helper) takes the hourly-chores queue.
"""
import asyncio
import logging
import os
import sys

from app.config import get_settings
from app.pipeline.source_registry import build_fetchers
from app.pipeline.index import FastEmbedder
from app.search_models import embed_model, sync_at_startup
from app.pipeline.steps import Deps
from app.pipeline.transcribers import ConfiguredTranscriber
from app.pipeline.craft import LLMCraftAnalyst
from app.pipeline.understand import LLMAnalyzer
from app.pipeline.verify import LLMChecker
from app.pipeline.visual import EasyOcrEngine, HybridOcr, RapidOcrEngine, TransNetShotDetector
from app.storage import Storage
from app.synthesis import LLMSynthesizer
from app.connect import LLMLinker
from app.creators import LLMCreatorAnalyst
from app.notify import WebPushNotifier
from app.research import Researcher
from app.tag_tidy import LLMMerger
from app.themes import LLMNamer
from app.tidy import LLMSuggester


def build_deps() -> Deps:
    s = get_settings()
    fetchers = build_fetchers(s)  # built-in sources + any `scrollback.sources` plugins
    return Deps(
        storage=Storage(s.data_dir.resolve()),
        fetchers=fetchers,
        transcriber=ConfiguredTranscriber(),  # engine/model/device/language follow the config per job
        shots=TransNetShotDetector(),
        ocr=HybridOcr(RapidOcrEngine(), EasyOcrEngine(s.ocr_languages, min_confidence=0.2)),  # only its Devanagari lines are used
        analyzer=LLMAnalyzer(),
        embedder=FastEmbedder(embed_model()),
        synthesizer=LLMSynthesizer(),
        suggester=LLMSuggester(),
        notifier=WebPushNotifier(),
        linker=LLMLinker(),
        analyst=LLMCreatorAnalyst(),
        craft=LLMCraftAnalyst(),
        verifier=LLMChecker(),
        researcher=Researcher(),
        namer=LLMNamer(),
        tag_merger=LLMMerger(),
    )


HEARTBEAT_EVERY_S = 30


async def _beat_forever(data_dir) -> None:
    from app.jobs import beat

    while True:
        beat(data_dir)
        await asyncio.sleep(HEARTBEAT_EVERY_S)


async def _watch_forever(app, every_s: float) -> None:
    """Re-queue jobs of dead workers. Runs on this process's event loop, beside the job thread, so it never waits
    behind queued items (it used to be a periodic job in the item queue: a backlog delayed recovery by minutes)."""
    from app.jobs import recover_stalled_jobs

    log = logging.getLogger("reel.worker")
    while True:
        await asyncio.sleep(every_s)
        try:
            if n := await recover_stalled_jobs(app):
                log.warning("recovered %s stalled job(s)", n)
        except Exception:  # noqa: BLE001 — try again next round
            log.exception("stalled-job check failed")


async def _register_when_started(worker, data_dir) -> None:
    from app.jobs import register_worker_process

    while worker.worker_id is None:
        await asyncio.sleep(0.2)
    worker.registry_file = register_worker_process(worker.worker_id, data_dir)


async def run(helper: bool) -> None:
    from procrastinate.exceptions import AlreadyEnqueued

    from app import tasks
    from app.jobs import (DEFAULT_QUEUE, HEARTBEAT_EVERY_S, MAINTENANCE_QUEUE, STALLED_AFTER_S, WATCHDOG_EVERY_S, queue,
                          reap_dead_workers, recover_stalled_jobs)

    log = logging.getLogger("reel.worker")
    data_dir = get_settings().data_dir
    async with queue.open_async():
        # A worker that crashed and was restarted (deploy/run.sh): its old registration is still "alive" for up to
        # STALLED_AFTER_S. Its process is gone, so drop it and re-queue its job now, before loading the models.
        if await reap_dead_workers(queue, data_dir):
            if n := await recover_stalled_jobs(queue):
                log.warning("recovered %s job(s) of crashed workers", n)
        sync_at_startup()  # which embedding model / reranker this install uses (app.search_models)
        await tasks.on_job_thread(tasks.get_deps)  # load the models before taking jobs
        if os.environ.get("REEL_WARMUP", "1") == "1":
            from app import model_warmup

            model_warmup.start()  # downloads the models in the background, with progress for the app; never blocks
        if not helper:  # chores once at start-up too, as the old worker did when it first went idle
            try:
                await queue.configure_task(name="maintenance", queue=MAINTENANCE_QUEUE,
                                           queueing_lock="maintenance").defer_async()
            except AlreadyEnqueued:
                pass
        queue.perform_import_paths()
        worker = queue._worker(  # Procrastinate 3.12 (pinned): run_worker_async without hiding the Worker
            queues=[DEFAULT_QUEUE] if helper else [DEFAULT_QUEUE, MAINTENANCE_QUEUE],
            concurrency=1, name=f"{'helper' if helper else 'main'}-{os.getpid()}",
            update_heartbeat_interval=HEARTBEAT_EVERY_S, stalled_worker_timeout=STALLED_AFTER_S,
        )
        worker.registry_file = None
        side = [asyncio.create_task(_beat_forever(data_dir)), asyncio.create_task(_watch_forever(queue, WATCHDOG_EVERY_S)),
                asyncio.create_task(_register_when_started(worker, data_dir))]
        log.info("worker started (%s)", "helper" if helper else "main")
        try:
            await worker.run()
        finally:
            for t in side:
                t.cancel()
            if worker.registry_file is not None:
                worker.registry_file.unlink(missing_ok=True)


async def recover_interrupted() -> int:
    from app.jobs import queue, recover_stalled_jobs

    async with queue.open_async():
        return await recover_stalled_jobs(queue, startup=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from app.config import ConfigError

    try:
        get_settings()
    except ConfigError as e:
        logging.getLogger("reel.worker").error("%s", e)
        raise SystemExit(2)
    if "--recover" in sys.argv[1:]:
        print(f"requeued {asyncio.run(recover_interrupted())} interrupted job(s)")
        return
    asyncio.run(run(helper=os.environ.get("REEL_WORKER_ROLE") == "helper"))


if __name__ == "__main__":
    main()
