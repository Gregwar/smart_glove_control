"""Smart glove monitor: reads the glove, shows it in 3D in the browser and publishes its state on ZeroMQ.

    python monitor.py                  # finds the Arduino by itself, then open http://127.0.0.1:5050
    python monitor.py --port /dev/ttyACM0
    python monitor.py --simulate       # no hardware: made-up readings

The state is published as JSON on tcp://<host>:5556 (ZeroMQ PUB) each time a reading arrives from the glove,
25 times a second. Read it with GloveClient.
"""
import argparse
import json
import threading

import zmq

from .client import PORT, RATE
from .glove import Glove, serial_loop, simulate_loop
from .web import create_app


def publish_loop(glove, socket):
    """Publishes the state each time a new reading arrives from the glove."""
    while True:
        glove.new_reading.wait()
        glove.new_reading.clear()
        socket.send_string(json.dumps(glove.state()))


def main():
    ap = argparse.ArgumentParser(description="Smart glove monitor")
    ap.add_argument("--port", help="serial port of the Arduino (default: found automatically)")
    ap.add_argument("--simulate", action="store_true", help="made-up readings instead of the serial port")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address of the web page and of ZeroMQ (0.0.0.0 to open them to other computers)")
    ap.add_argument("--http-port", type=int, default=5050, help="port of the web page (default 5050)")
    ap.add_argument("--zmq-port", type=int, default=PORT, help="port of ZeroMQ (default %d)" % PORT)
    ap.add_argument("--imu-axes", default="x,y,z",
                    help="IMU axis along each hand axis (toward the little finger, toward the fingertips, out of "
                         "the back of the hand), for instance -y,x,z; default x,y,z")
    args = ap.parse_args()

    glove = Glove(args.imu_axes)
    if args.simulate:
        threading.Thread(target=simulate_loop, args=(glove,), daemon=True).start()
    else:
        threading.Thread(target=serial_loop, args=(glove, args.port), daemon=True).start()

    socket = zmq.Context.instance().socket(zmq.PUB)
    socket.bind("tcp://%s:%d" % (args.host, args.zmq_port))
    threading.Thread(target=publish_loop, args=(glove, socket), daemon=True).start()

    info = {"mode": "live", "zmq": "tcp://%s:%d" % (args.host, args.zmq_port), "rate": RATE}
    app = create_app(glove.state, lambda name, _args: glove.command(name), info)
    print("Smart glove monitor")
    print("  3D view:  http://%s:%d" % (args.host, args.http_port))
    print("  ZeroMQ:   tcp://%s:%d, one message per reading of the glove (%d per second)"
          % (args.host, args.zmq_port, RATE))
    app.run(host=args.host, port=args.http_port, threaded=True)


if __name__ == "__main__":
    main()
