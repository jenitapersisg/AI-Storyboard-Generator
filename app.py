"""
Main Flask Backend Application for the AI Storyboard Generator.

Serves the frontend dashboard and provides REST API endpoints for:
- Checking local Ollama connection & Llama 3.2 availability
- Generating full structured storyboards via Ollama
- Regenerating individual storyboard sections
- Saving, retrieving, updating, deleting, and exporting storyboards in SQLite
"""

import json
import os
import re
from typing import Any, Dict, Tuple

from flask import Flask, Response, jsonify, render_template, request

from database.database import (
    delete_storyboard,
    get_all_storyboards,
    get_storyboard_by_id,
    init_db,
    save_storyboard,
)
from services.ollama_service import (
    SECTION_LABELS,
    STORYBOARD_SECTIONS,
    OllamaServiceError,
    check_ollama_status,
    generate_storyboard,
    regenerate_section,
)


def create_app(db_path: str | None = None) -> Flask:
    """Application factory that configures Flask and initializes SQLite."""
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path

    # Ensure the SQLite database table exists when the app starts
    init_db(app.config["DB_PATH"])

    def _validate_project_inputs(payload: Dict[str, Any]) -> Tuple[Dict[str, str], str | None]:
        """Validate required project fields submitted from the frontend."""
        title = str(payload.get("title", "")).strip()
        description = str(payload.get("description", "")).strip()
        domain = str(payload.get("domain", "")).strip()
        requirements = str(payload.get("requirements", "")).strip()

        if not title:
            return {}, "Please enter a project title."
        if not domain:
            return {}, "Please specify the project domain."
        if not description:
            return {}, "Please enter a detailed project description."
        if not requirements:
            return {}, "Please specify your project requirements."

        return {
            "title": title,
            "description": description,
            "domain": domain,
            "requirements": requirements,
        }, None

    def _sanitize_sections(raw_sections: Any) -> Dict[str, str]:
        """Ensure sections is a clean dictionary keyed by the 8 canonical section keys."""
        if not isinstance(raw_sections, dict):
            return {}
        return {
            key: str(raw_sections.get(key, "")).strip()
            for key, _, _ in STORYBOARD_SECTIONS
        }

    def _slugify(text: str) -> str:
        """Create a safe filename slug from a project title."""
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip().lower()).strip("_")
        return slug or "storyboard"

    def _format_markdown(storyboard: Dict[str, Any]) -> str:
        """Format a storyboard dictionary into a clean Markdown document."""
        lines = [
            f"# {storyboard['title']}",
            "",
            f"**Domain:** {storyboard['domain']}",
            "",
            "## Input Summary",
            f"**Description:** {storyboard['description']}",
            "",
            f"**Requirements:** {storyboard['requirements']}",
            "",
            "---",
            "",
        ]
        sections = storyboard.get("sections", {})
        for key, label, _ in STORYBOARD_SECTIONS:
            content = sections.get(key, "").strip() or "_No content provided._"
            lines.append(f"## {label}")
            lines.append("")
            lines.append(content)
            lines.append("")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Frontend Page Route
    # ------------------------------------------------------------------
    @app.route("/")
    def index():
        """Render the main AI Storyboard Generator dashboard."""
        sections_meta = [
            {"key": key, "label": label, "guidance": guidance}
            for key, label, guidance in STORYBOARD_SECTIONS
        ]
        return render_template("index.html", sections_meta=sections_meta)

    # ------------------------------------------------------------------
    # Health & Ollama Status Route
    # ------------------------------------------------------------------
    @app.route("/api/health", methods=["GET"])
    def health_check():
        """Return Flask status and local Ollama/Llama 3.2 readiness."""
        ollama_status = check_ollama_status()
        return jsonify({"status": "ok", "ollama": ollama_status}), 200

    # ------------------------------------------------------------------
    # AI Generation Routes (Ollama / Llama 3.2)
    # ------------------------------------------------------------------
    @app.route("/api/generate", methods=["POST"])
    def api_generate_storyboard():
        """Generate a complete 8-section storyboard using local Ollama."""
        payload = request.get_json(silent=True) or {}
        cleaned, error = _validate_project_inputs(payload)
        if error:
            return jsonify({"error": error}), 400

        try:
            sections = generate_storyboard(
                title=cleaned["title"],
                description=cleaned["description"],
                domain=cleaned["domain"],
                requirements=cleaned["requirements"],
            )
        except OllamaServiceError as exc:
            return jsonify({"error": exc.message}), exc.status_code

        return jsonify(
            {
                "storyboard": {
                    "id": None,
                    "title": cleaned["title"],
                    "description": cleaned["description"],
                    "domain": cleaned["domain"],
                    "requirements": cleaned["requirements"],
                    "sections": sections,
                }
            }
        ), 200

    @app.route("/api/regenerate-section", methods=["POST"])
    def api_regenerate_section():
        """Regenerate one specific section of the current storyboard via Ollama."""
        payload = request.get_json(silent=True) or {}
        cleaned, error = _validate_project_inputs(payload)
        if error:
            return jsonify({"error": error}), 400

        section_key = str(payload.get("section_key", "")).strip()
        if section_key not in SECTION_LABELS:
            return jsonify({"error": "Invalid storyboard section requested."}), 400

        current_sections = _sanitize_sections(payload.get("current_sections", {}))
        instruction = str(payload.get("instruction", "")).strip()

        try:
            updated_content = regenerate_section(
                title=cleaned["title"],
                description=cleaned["description"],
                domain=cleaned["domain"],
                requirements=cleaned["requirements"],
                section_key=section_key,
                current_sections=current_sections,
                instruction=instruction,
            )
        except OllamaServiceError as exc:
            return jsonify({"error": exc.message}), exc.status_code

        return jsonify(
            {
                "section_key": section_key,
                "label": SECTION_LABELS[section_key],
                "content": updated_content,
            }
        ), 200

    # ------------------------------------------------------------------
    # SQLite Persistence Routes
    # ------------------------------------------------------------------
    @app.route("/api/storyboards", methods=["GET"])
    def api_list_storyboards():
        """Retrieve all saved storyboards from SQLite."""
        storyboards = get_all_storyboards(app.config["DB_PATH"])
        return jsonify({"storyboards": storyboards}), 200

    @app.route("/api/storyboards", methods=["POST"])
    def api_create_storyboard():
        """Save a generated storyboard into SQLite."""
        payload = request.get_json(silent=True) or {}
        cleaned, error = _validate_project_inputs(payload)
        if error:
            return jsonify({"error": error}), 400

        sections = _sanitize_sections(payload.get("sections", {}))
        if not any(sections.values()):
            return jsonify({"error": "Cannot save an empty storyboard."}), 400

        saved = save_storyboard(
            title=cleaned["title"],
            description=cleaned["description"],
            domain=cleaned["domain"],
            requirements=cleaned["requirements"],
            sections=sections,
            db_path=app.config["DB_PATH"],
        )
        return jsonify({"storyboard": saved}), 201

    @app.route("/api/storyboards/<int:storyboard_id>", methods=["GET"])
    def api_get_storyboard(storyboard_id: int):
        """Fetch a single saved storyboard by its ID."""
        storyboard = get_storyboard_by_id(storyboard_id, app.config["DB_PATH"])
        if not storyboard:
            return jsonify({"error": "Storyboard not found."}), 404
        return jsonify({"storyboard": storyboard}), 200

    @app.route("/api/storyboards/<int:storyboard_id>", methods=["PUT"])
    def api_update_storyboard(storyboard_id: int):
        """Update an existing storyboard after edits or section regenerations."""
        payload = request.get_json(silent=True) or {}
        cleaned, error = _validate_project_inputs(payload)
        if error:
            return jsonify({"error": error}), 400

        sections = _sanitize_sections(payload.get("sections", {}))
        if not any(sections.values()):
            return jsonify({"error": "Storyboard sections cannot be empty."}), 400

        updated = save_storyboard(
            title=cleaned["title"],
            description=cleaned["description"],
            domain=cleaned["domain"],
            requirements=cleaned["requirements"],
            sections=sections,
            storyboard_id=storyboard_id,
            db_path=app.config["DB_PATH"],
        )
        if not updated:
            return jsonify({"error": "Storyboard not found."}), 404
        return jsonify({"storyboard": updated}), 200

    @app.route("/api/storyboards/<int:storyboard_id>", methods=["DELETE"])
    def api_delete_storyboard(storyboard_id: int):
        """Delete a saved storyboard from SQLite."""
        deleted = delete_storyboard(storyboard_id, app.config["DB_PATH"])
        if not deleted:
            return jsonify({"error": "Storyboard not found."}), 404
        return jsonify({"message": "Storyboard deleted."}), 200

    @app.route("/api/storyboards/<int:storyboard_id>/download", methods=["GET"])
    def api_download_storyboard(storyboard_id: int):
        """Download a saved storyboard as a Markdown (.md) or JSON (.json) file."""
        storyboard = get_storyboard_by_id(storyboard_id, app.config["DB_PATH"])
        if not storyboard:
            return jsonify({"error": "Storyboard not found."}), 404

        export_format = request.args.get("format", "md").lower()
        filename_base = _slugify(storyboard["title"])

        if export_format == "json":
            content = json.dumps(storyboard, indent=2, ensure_ascii=False)
            return Response(
                content,
                mimetype="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="{filename_base}_storyboard.json"'
                },
            )

        markdown_content = _format_markdown(storyboard)
        return Response(
            markdown_content,
            mimetype="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_base}_storyboard.md"'
            },
        )

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "true").lower() == "true"
    app.run(host="127.0.0.1", port=port, debug=debug_mode)
