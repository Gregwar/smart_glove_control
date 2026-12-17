"""Smart glove: read the flex sensors and the IMU of the glove from Python.

Run monitor.py first, then:

    from smart_glove import GloveClient
    glove = GloveClient()
    state = glove.read()
"""
from .client import GloveClient, load_recording, PORT, RATE
from .glove import FINGERS, euler_angles
