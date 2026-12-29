"Small ordered UAT executor. No scripts, branching, financial posting or hidden expected values."

import socket
import threading
import time
from decimal import Decimal

from sqlalchemy.exc import SQLAlchemyError

from traceledger.db import make_engine
from traceledger.uat_adapters import BrowserAdapter, SQLAdapter, reader_engine
from traceledger.uat_models import Plan, resolve
from traceledger.uat_store import OwnershipLost, Store, claim, evidence_root, query


def execute_plan(store, plan, context, browser, sql):
    """Adapter injection keeps the executor independent of the systems under test."""
    for ordinal, step in enumerate(plan.steps, 1):
        started = time.perf_counter()
        inputs = resolve(step.inputs, context)
        store.start(ordinal, inputs)
        screenshot = None
        try:
            result = (browser if step.kind == "BROWSER" else sql).observe(step, inputs)
            context.update(result.get("entities", {}))
        except Exception:
            result = {
                "status": "ERROR",
                "actual": None,
                "message": "Browser interaction failed or timed out",
            }
        if step.kind == "BROWSER" and result["status"] != "PASSED":
            directory = evidence_root() / str(store.run["id"])
            directory.mkdir(parents=True, exist_ok=True)
            screenshot = browser.screenshot(directory / f"{ordinal}.png")
            if screenshot is None:
                result["message"] += "; screenshot unavailable"
        store.finish(
            ordinal,
            result["status"],
            result["actual"],
            context,
            Decimal(str((time.perf_counter() - started) * 1000)),
            result.get("message"),
            result.get("evidence"),
            screenshot,
        )
        if result["status"] != "PASSED":
            store.complete(result["status"], result.get("message"))
            return
    store.complete("PASSED")


def run(engine, reader, job):
    # Composition root chooses the currently supported domain pack, not the generic executor.
    from traceledger.uat_o2c import TEMPLATES, prepare_fixture, validate

    store = Store(engine, job)
    browser = None
    stop = threading.Event()

    def renew():
        while not stop.wait(5):
            try:
                with engine.begin() as c:
                    query(
                        c,
                        """UPDATE assurance.uat_run SET lease_expires_at=now()+interval '30 seconds'
                        WHERE id=:id AND lease_token=:token AND status='RUNNING'""",
                        {"id": job["id"], "token": job["lease_token"]},
                    )
            except SQLAlchemyError:
                pass

    thread = threading.Thread(target=renew, daemon=True)
    thread.start()
    try:
        plan = validate(Plan.model_validate(job["definition"]))
        context = prepare_fixture(engine, job["id"], plan.fixture_policy)
        store.context(context)
        browser = BrowserAdapter(context)
        execute_plan(store, plan, context, browser, SQLAdapter(reader, TEMPLATES))
    except OwnershipLost:
        pass
    except Exception:
        try:
            store.complete(
                "ERROR", "Execution setup or persistence failed; no actions are replayed"
            )
        except (OwnershipLost, SQLAlchemyError):
            pass
    finally:
        stop.set()
        thread.join(timeout=6)
        if browser:
            browser.close()


def main():
    from traceledger.investigation import process_next
    from traceledger.investigation_o2c import observe

    engine, reader = make_engine(), reader_engine()
    stop = threading.Event()

    def heartbeat():
        while not stop.is_set():
            try:
                with engine.begin() as c:
                    query(
                        c,
                        """INSERT INTO assurance.uat_worker(id) VALUES (:id)
                        ON CONFLICT(id) DO UPDATE SET last_seen_at=now()""",
                        {"id": socket.gethostname()},
                    )
            except SQLAlchemyError:
                pass
            stop.wait(5)

    threading.Thread(target=heartbeat, daemon=True).start()
    try:
        while True:
            try:
                investigated = process_next(engine, reader, observe)
                job = claim(engine)
                if job:
                    run(engine, reader, job)
                elif not investigated:
                    stop.wait(1)
            except SQLAlchemyError:
                print("UAT worker waiting for database connectivity", flush=True)
                stop.wait(1)
    finally:
        stop.set()
        reader.dispose()
        engine.dispose()


if __name__ == "__main__":
    main()
