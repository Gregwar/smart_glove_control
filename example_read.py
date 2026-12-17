# Prints the glove data. Start monitor.py first (in another terminal).
from smart_glove import GloveClient, euler_angles

glove = GloveClient()

while True:
    state = glove.read()          # waits for the next reading: 25 per second

    flex = state["flex"]          # 0 = flat hand, 1 = fist
    roll, pitch, yaw = euler_angles(state["quaternion"])

    print("index %5.2f  middle %5.2f  ring %5.2f  little %5.2f  |  roll %6.1f  pitch %6.1f  yaw %6.1f"
          % (flex["index"], flex["middle"], flex["ring"], flex["little"], roll, pitch, yaw))
