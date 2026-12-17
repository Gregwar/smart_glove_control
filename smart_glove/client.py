"""Client of the monitor: receives the state of the glove published by monitor.py over ZeroMQ."""
import json

import zmq

PORT = 5556        # ZeroMQ port of monitor.py
RATE = 25          # readings per second of the glove: monitor.py publishes one message per reading


class GloveClient:
    """Connects to monitor.py and receives the state of the glove at each reading, 25 times a second.

        glove = GloveClient()
        state = glove.read()
        print(state["flex"]["index"])
    """

    def __init__(self, host="localhost", port=PORT):
        self.socket = zmq.Context.instance().socket(zmq.SUB)
        self.socket.setsockopt_string(zmq.SUBSCRIBE, "")
        self.socket.connect("tcp://%s:%d" % (host, port))

    def read(self, timeout=5.0):
        """Waits for the next message and returns it (a dictionary). Every message is returned, in order."""
        if not self.socket.poll(timeout * 1000):
            raise TimeoutError("No data from the glove after %g s: is monitor.py running, and the glove "
                               "plugged in?" % timeout)
        return json.loads(self.socket.recv_string())

    def latest(self, timeout=5.0):
        """Returns the newest message, skipping the ones that arrived since the last call.
        Use it when your loop is slower than 25 times a second."""
        state = self.read(timeout)
        while self.socket.poll(0):
            state = json.loads(self.socket.recv_string())
        return state

    def close(self):
        self.socket.close()


def load_recording(path):
    """Reads a recording made by example_record.py: a list of states, one per line of the file."""
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]
