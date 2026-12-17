"""Replay viewer: plays a recording (made by example_record.py) in the 3D view, in a loop.

    python replay_viewer.py recording.jsonl      # then open http://127.0.0.1:5051
"""
import argparse
import threading
import time

from .client import load_recording
from .web import create_app


class Replay:
    def __init__(self, states):
        self.states = states
        self.start = states[0]["time"]
        self.duration = states[-1]["time"] - self.start
        self.position = 0.0                  # seconds from the start of the recording
        self.playing = True
        self.index = 0
        self.lock = threading.Lock()

    def loop(self):
        last = time.monotonic()
        while True:
            time.sleep(0.01)
            now = time.monotonic()
            with self.lock:
                if self.playing:
                    self.position += now - last
                    if self.position > self.duration:
                        self.position = 0.0
                self.seek_index()
            last = now

    def seek_index(self):
        t = self.start + self.position
        if self.index >= len(self.states) or self.states[self.index]["time"] > t:
            self.index = 0
        while self.index + 1 < len(self.states) and self.states[self.index + 1]["time"] <= t:
            self.index += 1

    def state(self):
        with self.lock:
            state = dict(self.states[self.index])
            state["replay"] = {"position": round(self.position, 3), "duration": round(self.duration, 3),
                               "playing": self.playing, "index": self.index}
            return state

    def command(self, name, args):
        with self.lock:
            if name == "play":
                self.playing = True
            elif name == "pause":
                self.playing = False
            elif name == "seek":
                self.position = min(max(float(args.get("t", 0)), 0.0), self.duration)
                self.seek_index()
            else:
                return False, "Unknown command."
            return True, ""


def main():
    ap = argparse.ArgumentParser(description="Plays a recording of the smart glove in the 3D view")
    ap.add_argument("file", help="recording made by example_record.py (one JSON state per line)")
    ap.add_argument("--host", default="127.0.0.1", help="address of the web page")
    ap.add_argument("--http-port", type=int, default=5051, help="port of the web page (default 5051)")
    args = ap.parse_args()

    states = load_recording(args.file)
    if len(states) < 2:
        raise SystemExit("%s holds less than two states: nothing to play." % args.file)
    replay = Replay(states)
    threading.Thread(target=replay.loop, daemon=True).start()

    info = {"mode": "replay", "file": args.file}
    app = create_app(replay.state, replay.command, info)
    print("Replay of %s: %d states, %.1f s" % (args.file, len(states), replay.duration))
    print("  3D view:  http://%s:%d" % (args.host, args.http_port))
    app.run(host=args.host, port=args.http_port, threaded=True)


if __name__ == "__main__":
    main()
