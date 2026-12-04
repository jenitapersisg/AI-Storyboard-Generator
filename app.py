import io
import os
import threading
import uuid

from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename

from database.database import (
    delete_storyboard,
    get_all_storyboards,
    get_storyboard_by_id,
    init_db,
    save_storyboard,
    update_storyboard,
)
from services.export_service import export_storyboard
from services.ollama_service import (
    OllamaServiceError,
    check_ollama_status,
    generate_storyboard,
)
from services.pdf_service import SUPPORTED_EXTENSIONS, extract_text_from_files


_GENERATION_JOBS = {}
_GENERATION_JOBS_LOCK = threading.Lock()


class UploadedBytes:
    def __init__(self, filename, data):
        self.filename = filename
        self._stream = io.BytesIO(data)

    def read(self):
        return self._stream.read()


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path
    # 100 MB total request limit. Text is chunked for Ollama; it is not truncated.
    app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
    init_db(app.config["DB_PATH"])

    @app.errorhandler(413)
    def file_too_large(error):
        return jsonify({"error": "The uploaded files exceed the 100 MB total upload limit."}), 413

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/api/health")
    def health():
        return jsonify({"status": "ok", "ollama": check_ollama_status()})

    @app.route("/api/generate", methods=["POST"])
    def generate():
        files = request.files.getlist("files")
        if not files or not any(file.filename for file in files):
            return jsonify({"error": "Please upload at least one document."}), 400

        uploaded_data = []
        for file in files:
            if not file.filename:
                continue
            filename = file.filename
            extension = os.path.splitext(filename)[1].lower()
            if extension not in SUPPORTED_EXTENSIONS:
                allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
                return jsonify({"error": f"{filename} is not supported. Allowed formats: {allowed}."}), 400
            data = file.read()
            if not data:
                return jsonify({"error": f"{filename} is empty."}), 400
            uploaded_data.append((filename, data))

        job_id = uuid.uuid4().hex
        with _GENERATION_JOBS_LOCK:
            # Keep the in-memory job table bounded by dropping old completed jobs.
            if len(_GENERATION_JOBS) >= 25:
                for old_id in list(_GENERATION_JOBS):
                    if _GENERATION_JOBS[old_id].get("status") != "processing":
                        _GENERATION_JOBS.pop(old_id, None)
                    if len(_GENERATION_JOBS) < 20:
                        break
            _GENERATION_JOBS[job_id] = {
                "status": "processing",
                "progress": 0,
                "message": "Documents received. Preparing text extraction...",
                "storyboard": None,
                "error": None,
            }

        def update_job(**changes):
            with _GENERATION_JOBS_LOCK:
                if job_id in _GENERATION_JOBS:
                    _GENERATION_JOBS[job_id].update(changes)

        def run_generation():
            try:
                upload_objects = [UploadedBytes(name, data) for name, data in uploaded_data]
                source_text, source_names = extract_text_from_files(upload_objects)
                update_job(progress=3, message="Documents extracted. Analysing the material in sections...")

                def report_progress(completed, total):
                    percent = 3 + int((completed / max(total, 1)) * 92)
                    update_job(
                        progress=percent,
                        message=f"Analysing source segment {completed} of {total}...",
                    )

                storyboard = generate_storyboard(
                    source_text,
                    source_names,
                    progress_callback=report_progress,
                )
                storyboard["id"] = None
                storyboard["source_names"] = source_names
                update_job(
                    status="completed",
                    progress=100,
                    message="Storyboard generated successfully.",
                    storyboard=storyboard,
                )
            except ValueError as exc:
                update_job(status="failed", error=str(exc), message="Document processing failed.")
            except OllamaServiceError as exc:
                update_job(status="failed", error=exc.message, message="AI generation failed.")
            except Exception as exc:
                update_job(status="failed", error=f"Unexpected generation error: {exc}", message="Generation failed.")

        thread = threading.Thread(target=run_generation, daemon=True)
        thread.start()
        return jsonify({"job_id": job_id, "message": "Storyboard generation started."}), 202

    @app.route("/api/generation/<job_id>", methods=["GET"])
    def generation_status(job_id):
        with _GENERATION_JOBS_LOCK:
            job = _GENERATION_JOBS.get(job_id)
            if not job:
                return jsonify({"error": "Generation job not found. It may have expired or the server restarted."}), 404
            return jsonify(dict(job))

    @app.route("/api/storyboards", methods=["POST"])
    def create_storyboard():
        payload = request.get_json(silent=True) or {}
        title = str(payload.get("title", "")).strip()
        content = str(payload.get("content", "")).strip()
        if not title or not content:
            return jsonify({"error": "Storyboard title and content are required."}), 400
        storyboard_id = save_storyboard(
            title=title,
            description=payload.get("description", ""),
            domain=payload.get("domain", ""),
            requirements=payload.get("requirements", ""),
            content=content,
            source_text="",
            db_path=app.config["DB_PATH"],
        )
        return jsonify({"message": "Storyboard saved successfully.", "id": storyboard_id}), 201

    @app.route("/api/storyboards", methods=["GET"])
    def list_storyboards():
        return jsonify({"storyboards": get_all_storyboards(app.config["DB_PATH"])})

    @app.route("/api/storyboards/<int:storyboard_id>", methods=["GET"])
    def get_storyboard(storyboard_id):
        storyboard = get_storyboard_by_id(storyboard_id, app.config["DB_PATH"])
        if not storyboard:
            return jsonify({"error": "Storyboard not found."}), 404
        return jsonify({"storyboard": storyboard})

    @app.route("/api/storyboards/<int:storyboard_id>", methods=["PUT"])
    def edit_storyboard(storyboard_id):
        payload = request.get_json(silent=True) or {}
        title = str(payload.get("title", "")).strip()
        content = str(payload.get("content", "")).strip()
        if not title or not content:
            return jsonify({"error": "Storyboard title and content are required."}), 400
        updated = update_storyboard(
            storyboard_id,
            title=title,
            description=payload.get("description", ""),
            domain=payload.get("domain", ""),
            requirements=payload.get("requirements", ""),
            content=content,
            source_text="",
            db_path=app.config["DB_PATH"],
        )
        if not updated:
            return jsonify({"error": "Storyboard not found."}), 404
        return jsonify({"message": "Storyboard updated successfully.", "id": storyboard_id})

    @app.route("/api/storyboards/<int:storyboard_id>", methods=["DELETE"])
    def remove_storyboard(storyboard_id):
        deleted = delete_storyboard(storyboard_id, app.config["DB_PATH"])
        if not deleted:
            return jsonify({"error": "Storyboard not found."}), 404
        return jsonify({"message": "Storyboard deleted successfully."})

    @app.route("/api/download", methods=["POST"])
    def download():
        payload = request.get_json(silent=True) or {}
        title = str(payload.get("title", "Storyboard")).strip() or "Storyboard"
        content = str(payload.get("content", ""))
        file_format = str(payload.get("format", "")).lower().lstrip(".")
        if not content.strip():
            return jsonify({"error": "There is no storyboard content to download."}), 400
        try:
            output, mimetype, extension = export_storyboard(title, content, file_format)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        safe_title = secure_filename(title) or "storyboard"
        return send_file(
            output,
            mimetype=mimetype,
            as_attachment=True,
            download_name=f"{safe_title}.{extension}",
        )

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)
