# Reads a recording made by example_record.py and plays it back at its real speed.
#   python example_replay.py                    (reads recording.jsonl)
#   python example_replay.py my_file.jsonl
import sys
import time

from smart_glove import load_recording, euler_angles

filename = sys.argv[1] if len(sys.argv) > 1 else "recording.jsonl"
states = load_recording(filename)
print("%d messages, %.1f seconds" % (len(states), states[-1]["time"] - states[0]["time"]))

start = states[0]["time"]
previous = start
for state in states:
    time.sleep(state["time"] - previous)       # wait as long as between the two readings (1/25 s)
    previous = state["time"]

    roll, pitch, yaw = euler_angles(state["quaternion"])
    print("t = %5.2f s   index %5.2f   roll %6.1f" % (state["time"] - start, state["flex"]["index"], roll))
