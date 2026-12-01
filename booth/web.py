import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import qrcode
from flask import Flask, Response, abort, jsonify, render_template, request, send_file, url_for

from .camera import Webcam
from .controller import Booth
from .distance_log import DistanceLog
from .photos import SHOT_COUNT


PHOTO_ID = re.compile(r"[a-f0-9]{32}")


def create_app(
    booth: Booth,
    camera: Webcam,
    photo_directory: Path,
    *,
    web_controls: bool = False,
    public_url: str | None = None,
    distance_log: DistanceLog | None = None,
    gallery: bool = False,
) -> Flask:
    app = Flask(__name__)

    def photo_path(photo_id: str) -> Path:
        if not PHOTO_ID.fullmatch(photo_id):
            abort(404)
        path = photo_directory / f"{photo_id}.jpg"
        if not path.is_file():
            abort(404)
        return path

    def share_origin() -> str | None:
        if public_url:
            return public_url
        address = urlsplit(request.url_root)
        if address.hostname in (None, "localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return None
        return request.url_root.rstrip("/")

    @app.after_request
    def headers(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/")
    def kiosk():
        return render_template("kiosk.html", controls=web_controls, count=SHOT_COUNT,
                               gallery_enabled=gallery, distance_enabled=distance_log is not None)

    @app.get("/gallery")
    def gallery_page():
        if not gallery:
            abort(404)
        photos = []
        for path in photo_directory.glob("*.jpg"):
            if PHOTO_ID.fullmatch(path.stem):
                try:
                    photos.append((path.stat().st_mtime, path.stem))
                except FileNotFoundError:
                    continue
        photos.sort(reverse=True)
        return render_template("gallery.html", photos=[name for _, name in photos[:24]])

    @app.get("/distance")
    def distance_page():
        if distance_log is None:
            abort(404)
        samples = distance_log.recent()
        distances = [value for _, value in samples if value is not None]
        scale = max(100, max(distances, default=0))
        return render_template("distance.html", samples=samples, scale=scale)

    @app.get("/api/status")
    def status():
        state = booth.status()
        if photo_id := state["photo_id"]:
            state["result_url"] = url_for("result", photo_id=photo_id)
            state["image_url"] = url_for("image", photo_id=photo_id)
            state["download_url"] = url_for("download", photo_id=photo_id)
            state["qr_url"] = url_for("qr", photo_id=photo_id) if share_origin() else None
        return jsonify(state)

    @app.get("/preview.jpg")
    def preview():
        data = camera.preview()
        if data is None:
            return Response(status=503)
        return Response(data, mimetype="image/jpeg")

    @app.post("/api/action/<name>")
    def action(name):
        if not web_controls:
            abort(404)
        if not request.is_json:
            abort(415)
        actions = {"wake": booth.wake, "theme": booth.cycle_theme,
                   "start": booth.start, "finish": booth.finish}
        if name not in actions:
            abort(404)
        accepted = actions[name]()
        return jsonify(accepted=accepted), 200 if accepted else 409

    @app.get("/photo/<photo_id>")
    def result(photo_id):
        photo_path(photo_id)
        return render_template("result.html", photo_id=photo_id)

    @app.get("/photo/<photo_id>/image.jpg")
    def image(photo_id):
        return send_file(photo_path(photo_id), mimetype="image/jpeg")

    @app.get("/photo/<photo_id>/download")
    def download(photo_id):
        return send_file(photo_path(photo_id), mimetype="image/jpeg", as_attachment=True,
                         download_name=f"four-frame-{photo_id[:8]}.jpg")

    @app.get("/photo/<photo_id>/qr.png")
    def qr(photo_id):
        photo_path(photo_id)
        origin = share_origin()
        if origin is None:
            abort(404)
        payload = origin + url_for("result", photo_id=photo_id)
        qr_image = qrcode.make(payload, box_size=6)
        buffer = BytesIO()
        qr_image.save(buffer)
        buffer.seek(0)
        return send_file(buffer, mimetype="image/png")

    return app
