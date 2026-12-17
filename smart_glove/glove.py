"""Reads the glove: the text lines of the Arduino Uno (firmware/smart_glove), the finger calibration and the
orientation filter. The result is one dictionary, the "state" of the glove, described in the README."""
import json
import math
import os
import threading
import time
from collections import deque

FINGERS = ["index", "middle", "ring", "little"]      # the thumb has no sensor mounted: its reading is ignored
CALIBRATION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "calibration.json")

# scale of the raw readings, updated by the "#" line of the firmware
SCALE = {"flex_uV_per_lsb": 125.0, "accel_ug_per_lsb": 122.0, "gyro_udps_per_lsb": 70000.0}
# readings expected before any calibration, in ADC counts (74 mm sensors, 10 k and 12 k dividers): only indicative
DEFAULT_FLAT = {"index": 11300, "middle": 11300, "ring": 11300, "little": 12800}
DEFAULT_FIST = {"index": 5700, "middle": 5700, "ring": 5700, "little": 6700}
MIN_SPAN = 400            # counts: flat and fist closer than this cannot be told apart
ARDUINO_IDS = {0x2341, 0x2A03, 0x1A86, 0x0403, 0x10C4}     # USB vendors of the Uno and of its usual clones


# ------------------------------------------------------------------------------------------- orientation
def q_mul(a, b):
    return (a[0] * b[0] - a[1] * b[1] - a[2] * b[2] - a[3] * b[3],
            a[0] * b[1] + a[1] * b[0] + a[2] * b[3] - a[3] * b[2],
            a[0] * b[2] - a[1] * b[3] + a[2] * b[0] + a[3] * b[1],
            a[0] * b[3] + a[1] * b[2] - a[2] * b[1] + a[3] * b[0])


def euler_angles(quat):
    """Roll, pitch and yaw in degrees from a quaternion [w, x, y, z].
    roll: about the fingers axis (y), pitch: about the x axis (toward the little finger), yaw: heading (about z)."""
    w, x, y, z = quat
    pitch = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    roll = math.asin(max(-1.0, min(1.0, 2 * (w * y - z * x))))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return math.degrees(roll), math.degrees(pitch), math.degrees(yaw)


class Orientation:
    """Mahony filter on the gyroscope and the accelerometer. The quaternion (w, x, y, z) turns hand axes into world
    axes, z up. Without a magnetometer the heading drifts slowly: "zero heading" sets it back."""

    KP = 1.2              # pull of the accelerometer toward the vertical
    STILL_DPS = 1.5       # the hand is at rest when the gyroscope stays within this band for two seconds

    def __init__(self):
        self.q = None
        self.bias = [0.0, 0.0, 0.0]
        self.window = deque(maxlen=50)
        self.yaw0 = 0.0

    def update(self, accel, gyro, dt):
        """accel in g, gyro in degrees per second, both in hand axes."""
        norm = math.sqrt(sum(a * a for a in accel))
        self.window.append(gyro)
        if len(self.window) == self.window.maxlen and abs(norm - 1) < 0.06:
            spans = [max(g[k] for g in self.window) - min(g[k] for g in self.window) for k in range(3)]
            if max(spans) < self.STILL_DPS:
                self.bias = [sum(g[k] for g in self.window) / len(self.window) for k in range(3)]
        if norm < 0.2:
            return
        a = [v / norm for v in accel]
        if self.q is None:                      # start from the vertical given by the accelerometer
            half = math.acos(max(-1.0, min(1.0, a[2]))) / 2
            ax, ay = a[1], -a[0]
            n = math.hypot(ax, ay)
            self.q = (math.cos(half), math.sin(half) * ax / n, math.sin(half) * ay / n, 0.0) if n > 1e-6 else \
                ((1.0, 0.0, 0.0, 0.0) if a[2] > 0 else (0.0, 1.0, 0.0, 0.0))
            return
        w, x, y, z = self.q
        up = (2 * (x * z - w * y), 2 * (w * x + y * z), w * w - x * x - y * y + z * z)     # world up, in hand axes
        err = (a[1] * up[2] - a[2] * up[1], a[2] * up[0] - a[0] * up[2], a[0] * up[1] - a[1] * up[0])
        trust = self.KP if abs(norm - 1) < 0.15 else 0.0       # ignore the accelerometer while the hand accelerates
        g = [math.radians(gyro[k] - self.bias[k]) + trust * err[k] for k in range(3)]
        dq = q_mul(self.q, (0.0, g[0], g[1], g[2]))
        q = [self.q[k] + 0.5 * dt * dq[k] for k in range(4)]
        n = math.sqrt(sum(v * v for v in q))
        self.q = tuple(v / n for v in q)

    def zero_heading(self):
        if self.q is not None:
            w, x, y, z = self.q
            self.yaw0 = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))

    def quaternion(self):
        if self.q is None:
            return (1.0, 0.0, 0.0, 0.0)
        return q_mul((math.cos(-self.yaw0 / 2), 0.0, 0.0, math.sin(-self.yaw0 / 2)), self.q)


def parse_axes(text):
    """"x,y,z" or for instance "-y,x,z": the IMU axis (with its sign) that points along each hand axis."""
    out = []
    for item in text.split(","):
        item = item.strip().lower()
        sign = -1.0 if item.startswith("-") else 1.0
        out.append((sign, "xyz".index(item.lstrip("+-"))))
    if len(out) != 3 or sorted(k for _, k in out) != [0, 1, 2]:
        raise ValueError("expected the three axes once each, like x,y,z or -y,x,z")
    return out


# ------------------------------------------------------------------------------------------- glove
class Glove:
    def __init__(self, imu_axes="x,y,z"):
        self.lock = threading.Lock()
        self.axes = parse_axes(imu_axes)
        self.orientation = Orientation()
        self.connected = False
        self.message = "Looking for the Arduino..."
        self.devices = {"flex": False, "imu": False}
        self.raw = {f: 0 for f in FINGERS}
        self.accel = [0.0, 0.0, 1.0]
        self.gyro = [0.0, 0.0, 0.0]
        self.samples = 0
        self.new_reading = threading.Event()     # set at each reading of the glove, for the publisher
        self.last_ms = None
        self.stamps = deque(maxlen=100)
        self.history = deque(maxlen=25)          # one second of flex readings, averaged by a calibration
        self.flat, self.fist = dict(DEFAULT_FLAT), dict(DEFAULT_FIST)
        self.recorded = {"flat": False, "fist": False}
        self.load_calibration()

    # ---- calibration
    def load_calibration(self):
        try:
            with open(CALIBRATION_FILE) as f:
                c = json.load(f)
            self.flat = {k: float(c["flat"][k]) for k in FINGERS}
            self.fist = {k: float(c["fist"][k]) for k in FINGERS}
            self.recorded = {"flat": True, "fist": True}
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def save_calibration(self):
        with open(CALIBRATION_FILE, "w") as f:
            json.dump({"flat": self.flat, "fist": self.fist}, f, indent=1)

    def command(self, name):
        """Commands of the web page: flat, fist, zero, reset. Returns (ok, message)."""
        with self.lock:
            if name == "zero":
                self.orientation.zero_heading()
                return True, "Heading set to zero."
            if name == "reset":
                self.flat, self.fist = dict(DEFAULT_FLAT), dict(DEFAULT_FIST)
                self.recorded = {"flat": False, "fist": False}
                if os.path.exists(CALIBRATION_FILE):
                    os.remove(CALIBRATION_FILE)
                return True, "Calibration cleared."
            if name not in ("flat", "fist"):
                return False, "Unknown command."
            if len(self.history) < 10 or not self.connected:
                return False, "No readings to calibrate on."
            mean = {k: sum(h[k] for h in self.history) / len(self.history) for k in FINGERS}
            setattr(self, name, mean)
            self.recorded[name] = True
            self.save_calibration()
            weak = [k for k in FINGERS if abs(self.fist[k] - self.flat[k]) < MIN_SPAN]
            text = "Recorded the %s." % ("flat hand" if name == "flat" else "fist")
            if all(self.recorded.values()) and weak:
                text += " Flat and fist read almost the same on: %s." % ", ".join(weak)
            return True, text

    # ---- lines of the firmware
    def feed(self, line):
        line = line.strip()
        if not line:
            return
        with self.lock:
            try:
                if line[0] == "#":
                    for item in line.split():
                        key, _, value = item.partition("=")
                        if key in SCALE:
                            SCALE[key] = float(value)
                elif line[0] == "S":
                    f = line.split(",")
                    self.devices = {"flex": f[1] == "1", "imu": f[3] == "1"}
                elif line[0] == "D":
                    f = [int(v) for v in line.split(",")[1:]]
                    if len(f) == 12:
                        self.sample(f[0], f[1:5], f[6:9], f[9:12])      # f[5] is the thumb: not mounted
            except (ValueError, IndexError):
                pass                              # a line cut by a reset or by noise: skip it

    def sample(self, ms, flex, accel, gyro):
        dt = 0.04 if self.last_ms is None else min(max((ms - self.last_ms) / 1000.0, 0.001), 0.2)
        self.last_ms = ms
        self.samples += 1
        self.stamps.append(time.monotonic())
        self.raw = dict(zip(FINGERS, flex))
        self.history.append(self.raw)
        if self.devices["imu"]:
            a = [v * SCALE["accel_ug_per_lsb"] * 1e-6 for v in accel]
            g = [v * SCALE["gyro_udps_per_lsb"] * 1e-6 for v in gyro]
            self.accel = [s * a[k] for s, k in self.axes]
            self.gyro = [s * g[k] for s, k in self.axes]
            self.orientation.update(self.accel, self.gyro, dt)
        self.new_reading.set()

    def state(self):
        """The state of the glove, as published on ZeroMQ at each reading (see the README)."""
        with self.lock:
            now = time.monotonic()
            flex = {}
            for k in FINGERS:
                span = self.fist[k] - self.flat[k]
                flex[k] = round((self.raw[k] - self.flat[k]) / span, 4) if abs(span) >= MIN_SPAN else 0.0
            return {
                "time": round(time.time(), 3),
                "connected": self.connected,
                "message": self.message,
                "devices": dict(self.devices),
                "rate": len([t for t in self.stamps if now - t < 1.0]),
                "samples": self.samples,
                "flex": flex,
                "flex_raw": dict(self.raw),
                "calibrated": all(self.recorded.values()),
                "calibration": {"flat": dict(self.flat), "fist": dict(self.fist)},
                "accel": [round(v, 4) for v in self.accel],
                "gyro": [round(v, 2) for v in self.gyro],
                "quaternion": [round(v, 5) for v in self.orientation.quaternion()],
            }


# ------------------------------------------------------------------------------------------- sources
def find_port():
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    for p in ports:
        if p.vid in ARDUINO_IDS:
            return p.device
    for p in ports:
        if "ACM" in p.device or "USB" in p.device or "usbmodem" in p.device:
            return p.device
    return None


def serial_loop(glove, port=None, baud=115200):
    """Reads the Uno forever (run it in a thread). Reconnects when the cable is unplugged."""
    import serial
    while True:
        name = port or find_port()
        if not name:
            glove.message = "No Arduino found on a serial port. Plug it in, or give --port."
            time.sleep(1)
            continue
        try:
            with serial.Serial(name, baud, timeout=1) as s:
                glove.connected, glove.last_ms = True, None
                glove.message = "Connected to %s." % name
                silent = time.monotonic()
                while True:
                    line = s.readline()
                    if line:
                        silent = time.monotonic()
                        glove.feed(line.decode("ascii", "replace"))
                    elif time.monotonic() - silent > 3:
                        glove.message = "%s is open but sends nothing: is the smart_glove firmware loaded?" % name
        except (OSError, serial.SerialException) as e:
            glove.connected = False
            glove.message = "Serial port %s: %s" % (name, e)
            time.sleep(1)


def simulate_loop(glove):
    """Made-up hand, no hardware needed: fingers closing one after the other, the hand rolling slowly."""
    glove.connected, glove.message = True, "Simulated readings, no hardware."
    glove.feed("S,1,0,1")
    t0 = time.monotonic()
    n = 0
    while True:
        t = n * 0.04
        flex = []
        for k, name in enumerate(FINGERS):
            c = 0.5 - 0.5 * math.cos(1.6 * t - 0.5 * k)
            flex.append(int(DEFAULT_FLAT[name] + c * (DEFAULT_FIST[name] - DEFAULT_FLAT[name])))
        roll, rate = 0.7 * math.sin(0.9 * t), 0.7 * 0.9 * math.cos(0.9 * t)       # about the y axis (the fingers)
        accel = [-math.sin(roll) / 122e-6, 0, math.cos(roll) / 122e-6]
        gyro = [0, math.degrees(rate) / 0.07, 0]
        glove.feed("D,%d,%s" % (n * 40, ",".join(str(int(v)) for v in flex + [0] + accel + gyro)))
        n += 1
        time.sleep(max(0.0, t0 + n * 0.04 - time.monotonic()))
