"""Allow the reviewer to hold a live call open at any receipt boundary."""

from pathlib import Path
from threading import Thread
import webbrowser

from .fixtures import Replay
from .ingestion import accept
from .reviewer import server
from .storage import journal


def run_live(path: Path, fixture: Replay, port: int, launch_browser: bool) -> None:
    call_id = fixture.call.call_id
    with journal(path) as db:
        accept(db, fixture.call, fixture.events[0])
        count, = db.execute("SELECT count(*) FROM receipts WHERE call_id=?", (call_id,)).fetchone()
        with server(path, call_id, port) as http:
            worker = Thread(target=http.serve_forever, daemon=True)
            worker.start()
            try:
                url = f"http://127.0.0.1:{http.server_port}/live/{call_id}"
                print(url, flush=True)
                if launch_browser:
                    webbrowser.open(url)
                for event in fixture.events[count:]:
                    input(f"Press Enter to deliver {event.kind} at {event.received_ms} ms. ")
                    accept(db, fixture.call, event)
                print("Replay complete. Press Ctrl+C to stop the reviewer.", flush=True)
                worker.join()
            except EOFError:
                return
            finally:
                http.shutdown()
                worker.join()
