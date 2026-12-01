import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import qrcode
from flask import Flask, Response, abort, jsonify, render_template, request, send_file, url_for

from .camera import Webcam
from .controller import Booth
from .person import PersonMonitor
from .photos import COLORS, FILTERS, LAYOUTS, SHOT_COUNT, layout, with_share_code


PHOTO_ID = re.compile(r"[a-f0-9]{32}")


def create_app(
    booth: Booth,
    camera: Webcam,
    photo_directory: Path,
    *,
    web_controls: bool = False,
    public_url: str | None = None,
    gallery: bool = False,
    diagnostics: PersonMonitor | None = None,
    test_source: str = "라즈베리파이 웹캠",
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

    def make_qr(payload: str):
        buffer = BytesIO()
        qrcode.make(payload, box_size=8).save(buffer)
        buffer.seek(0)
        return send_file(buffer, mimetype="image/png")

    def serve_photo(photo_id: str, *, download: bool = False):
        path = photo_path(photo_id)
        origin = share_origin()
        stamped = with_share_code(path, origin + url_for("result", photo_id=photo_id)) if origin else None
        return send_file(stamped if stamped is not None else path, mimetype="image/jpeg",
                         as_attachment=download, download_name=f"four-frame-{photo_id}.jpg")

    @app.after_request
    def headers(response):
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/")
    def kiosk():
        layouts = {frame: layout(frame) for frame in LAYOUTS}
        return render_template(
            "kiosk.html", count=SHOT_COUNT, has_share_origin=share_origin() is not None,
            gallery_enabled=gallery, wake_on_person=booth.wake_on_person,
            kiosk_config={"layouts": layouts, "filters": FILTERS, "colors": COLORS,
                          "wakeOnPerson": booth.wake_on_person},
        )

    @app.get("/booth-qr.png")
    def booth_qr():
        origin = share_origin()
        if origin is None:
            abort(404)
        return make_qr(origin + url_for("kiosk"))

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

    @app.get("/api/session/<session>/shot/<int:index>.jpg")
    def thumbnail(session: str, index: int):
        data = booth.thumbnail(session, index)
        if data is None:
            abort(404)
        return Response(data, mimetype="image/jpeg")

    @app.get("/test")
    def test_page():
        if diagnostics is None:
            abort(404)
        return render_template("test.html", source=test_source)

    @app.get("/api/test")
    def test_status():
        if diagnostics is None:
            abort(404)
        status = booth.status()
        return jsonify(
            sample=diagnostics.snapshot(request.args.get("after", type=float)),
            phase=status["phase"],
            person_present=status["person_present"],
        )

    @app.post("/api/action/<name>")
    def action(name):
        if not web_controls:
            abort(404)
        if not request.is_json:
            abort(415)
        actions = {"left": lambda: booth.navigate(-1), "right": lambda: booth.navigate(1),
                   "confirm": booth.confirm}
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
        return serve_photo(photo_id)

    @app.get("/photo/<photo_id>/download")
    def download(photo_id):
        return serve_photo(photo_id, download=True)

    @app.get("/photo/<photo_id>/qr.png")
    def qr(photo_id):
        photo_path(photo_id)
        origin = share_origin()
        if origin is None:
            abort(404)
        return make_qr(origin + url_for("result", photo_id=photo_id))

    return app
