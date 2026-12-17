# Starts the glove monitor: 3D view on http://127.0.0.1:5050 and the data on ZeroMQ (port 5556), 50 times a second.
#   python monitor.py              (glove plugged in)
#   python monitor.py --simulate   (no glove: made-up data)
from smart_glove.monitor import main

main()
