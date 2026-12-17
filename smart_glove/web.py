"""Web server of the 3D view, shared by the monitor (live glove) and the replay viewer (recorded file)."""
import json
import logging
import os
import time

from flask import Flask, Response, jsonify, request, send_from_directory

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def create_app(get_state, command, info):
    """get_state(): the state to show; command(name, args): (ok, message); info: dictionary given to the page."""
    app = Flask(__name__, static_folder=None)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)      # no line per request in the terminal

    @app.route("/")
    def index():
        return send_from_directory(WEB, "viewer.html")

    @app.route("/web/<path:name>")
    def files(name):
        return send_from_directory(WEB, name)

    @app.route("/api/info")
    def api_info():
        return jsonify(info)

    @app.route("/api/state")
    def api_state():
        return jsonify(get_state())

    @app.route("/api/command/<name>", methods=["POST"])
    def api_command(name):
        ok, message = command(name, request.args)
        return jsonify({"ok": ok, "message": message}), (200 if ok else 409)

    @app.route("/stream")
    def stream():
        def events():
            while True:
                yield "data: %s\n\n" % json.dumps(get_state())
                time.sleep(1 / 30)
        return Response(events(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})

    return app
