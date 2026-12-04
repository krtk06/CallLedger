"""Allow the reviewer to hold a live call open at any receipt boundary."""

from pathlib import Path
from threading import Thread
import webbrowser

from .fixtures import Replay
from .simulator import deliver
from .reviewer import server
from .storage import journal
from .final_worker import review_worker


def run_live(path: Path, fixture: Replay, port: int, launch_browser: bool,
             model_dir: Path = Path(".audit/models/whisper-tiny")) -> None:
    call_id = fixture.call.call_id
    with journal(path) as db:
        deliver(db, fixture.call, fixture.events[0])
        count, = db.execute("SELECT count(*) FROM simulator_inputs WHERE call_id=?", (call_id,)).fetchone()
        with review_worker(path, model_dir), server(path, call_id, port) as http:
            worker = Thread(target=http.serve_forever, daemon=True)
            worker.start()
            try:
                url = f"http://127.0.0.1:{http.server_port}/live/{call_id}"
                print(url, flush=True)
                if launch_browser:
                    webbrowser.open(url)
                for event in fixture.events[count:]:
                    label = event.payload.action if event.kind == "observation" else event.kind
                    input(f"Press Enter to process {label} at {event.received_ms} ms. ")
                    if not deliver(db, fixture.call, event):
                        if event.kind == "turn":
                            print("Voice agent paused. The scheduled turn was suppressed.", flush=True)
                        elif event.kind == "completed":
                            print("Handoff pending. The borrower remains on the call.", flush=True)
                print("All scripted inputs delivered. Press Ctrl+C to stop the reviewer.", flush=True)
                worker.join()
            except EOFError:
                return
            finally:
                http.shutdown()
                worker.join()
