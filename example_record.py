# Records the glove data to a file, one message per line. Start monitor.py first.
#   python example_record.py                    (10 seconds into recording.jsonl)
#   python example_record.py my_file.jsonl 30   (30 seconds into my_file.jsonl)
import json
import sys
import time

from smart_glove import GloveClient

filename = sys.argv[1] if len(sys.argv) > 1 else "recording.jsonl"
duration = float(sys.argv[2]) if len(sys.argv) > 2 else 10

glove = GloveClient()
print("Recording %g seconds into %s..." % (duration, filename))

with open(filename, "w") as f:
    start = time.time()
    count = 0
    while time.time() - start < duration:
        state = glove.read()
        f.write(json.dumps(state) + "\n")
        count += 1

print("Done: %d messages." % count)
print("Watch it with:  python replay_viewer.py %s" % filename)
