"""
Automated Tests for AI Storyboard Generator.

Tests cover:
1. SQLite database initialization and CRUD operations
2. Ollama service JSON parsing, normalization, and error handling
3. Flask backend routes (HTML page, health check, generate, regenerate, save/load/delete/download)
"""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import httpx

from app import create_app
from database.database import (
    delete_storyboard,
    get_all_storyboards,
    get_storyboard_by_id,
    init_db,
    save_storyboard,
)
from services.ollama_service import (
    STORYBOARD_SECTIONS,
    OllamaServiceError,
    check_ollama_status,
    generate_storyboard,
    regenerate_section,
)


def _sample_sections() -> dict[str, str]:
    """Build a valid 8-section dictionary for testing."""
    return {
        key: f"Sample content for {label}."
        for key, label, _ in STORYBOARD_SECTIONS
    }


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test.db")
        init_db(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_save_retrieve_update_delete(self) -> None:
        sections = _sample_sections()
        saved = save_storyboard(
            title="Study Buddy",
            description="A collaborative planner for students.",
            domain="EdTech",
            requirements="User accounts, calendar sync, reminders",
            sections=sections,
            db_path=self.db_path,
        )
        self.assertIsNotNone(saved)
        self.assertEqual(saved["title"], "Study Buddy")
        self.assertEqual(saved["sections"]["project_overview"], "Sample content for Project Overview.")

        all_items = get_all_storyboards(self.db_path)
        self.assertEqual(len(all_items), 1)

        fetched = get_storyboard_by_id(saved["id"], self.db_path)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["domain"], "EdTech")

        # Update existing record
        updated_sections = dict(sections)
        updated_sections["objective"] = "Updated objective text."
        updated = save_storyboard(
            title="Study Buddy Pro",
            description="Updated description.",
            domain="EdTech",
            requirements="Updated requirements",
            sections=updated_sections,
            storyboard_id=saved["id"],
            db_path=self.db_path,
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated["title"], "Study Buddy Pro")
        self.assertEqual(updated["sections"]["objective"], "Updated objective text.")

        # Delete record
        self.assertTrue(delete_storyboard(saved["id"], self.db_path))
        self.assertIsNone(get_storyboard_by_id(saved["id"], self.db_path))
        self.assertFalse(delete_storyboard(saved["id"], self.db_path))


class OllamaServiceTests(unittest.TestCase):
    @patch("services.ollama_service.httpx.Client")
    def test_generate_storyboard_normalizes_lists_and_strings(self, mock_client_cls: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = {
            "message": {
                "content": json.dumps(
                    {
                        "project_overview": "An AI tutoring portal.",
                        "objective": "Improve exam readiness.",
                        "features": ["Flashcards", "Adaptive quizzes"],
                        "target_users": ["High school students", "Teachers"],
                        "functional_requirements": ["Auth", "Progress tracking"],
                        "modules": {"AuthModule": "Handles login", "QuizModule": "Generates tests"},
                        "workflow": ["1. Sign in", "2. Take quiz"],
                        "expected_outcome": "Higher student engagement.",
                    }
                )
            }
        }

        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.return_value = mock_response

        result = generate_storyboard(
            title="TutorAI",
            description="AI study portal",
            domain="EdTech",
            requirements="Quizzes and flashcards",
        )

        self.assertEqual(set(result.keys()), {k for k, _, _ in STORYBOARD_SECTIONS})
        self.assertIn("- Flashcards", result["features"])
        self.assertIn("AuthModule: Handles login", result["modules"])

    @patch("services.ollama_service.httpx.Client")
    def test_generate_storyboard_connection_error(self, mock_client_cls: MagicMock) -> None:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.side_effect = httpx.ConnectError("Connection refused")

        with self.assertRaises(OllamaServiceError) as ctx:
            generate_storyboard("Title", "Desc", "Domain", "Reqs")

        self.assertEqual(ctx.exception.status_code, 503)
        self.assertIn("Could not connect to local Ollama", ctx.exception.message)

    @patch("services.ollama_service.httpx.Client")
    def test_regenerate_section_success(self, mock_client_cls: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = {
            "message": {"content": "- Updated feature A\n- Updated feature B"}
        }

        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.return_value = mock_response

        content = regenerate_section(
            title="TutorAI",
            description="AI study portal",
            domain="EdTech",
            requirements="Quizzes",
            section_key="features",
            current_sections=_sample_sections(),
            instruction="Focus on accessibility",
        )
        self.assertIn("Updated feature A", content)

    @patch("services.ollama_service.httpx.Client")
    def test_check_ollama_status_detects_llama32(self, mock_client_cls: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.raise_for_status.return_value = None
        mock_response.json.return_value = {
            "models": [{"name": "llama3.2:latest"}]
        }
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.get.return_value = mock_response

        status = check_ollama_status()
        self.assertTrue(status["connected"])
        self.assertTrue(status["model_available"])


class FlaskApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "flask_test.db")
        self.app = create_app(db_path=self.db_path)
        self.app.testing = True
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_index_page_renders(self) -> None:
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"StoryboardAI", res.data)
        self.assertIn(b"Generate Storyboard", res.data)

    def test_generate_validation_error(self) -> None:
        res = self.client.post("/api/generate", json={"title": ""})
        self.assertEqual(res.status_code, 400)
        self.assertIn("error", res.get_json())

    @patch("app.generate_storyboard")
    def test_generate_and_save_and_download_flow(self, mock_gen: MagicMock) -> None:
        mock_gen.return_value = _sample_sections()

        # 1. Generate storyboard
        gen_res = self.client.post(
            "/api/generate",
            json={
                "title": "ClinicFlow",
                "domain": "Healthcare",
                "description": "Patient appointment & triage portal",
                "requirements": "Booking, reminders, doctor dashboard",
            },
        )
        self.assertEqual(gen_res.status_code, 200)
        generated = gen_res.get_json()["storyboard"]
        self.assertEqual(len(generated["sections"]), 8)

        # 2. Save to SQLite
        save_res = self.client.post("/api/storyboards", json=generated)
        self.assertEqual(save_res.status_code, 201)
        saved_sb = save_res.get_json()["storyboard"]
        sb_id = saved_sb["id"]
        self.assertIsNotNone(sb_id)

        # 3. List storyboards
        list_res = self.client.get("/api/storyboards")
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(len(list_res.get_json()["storyboards"]), 1)

        # 4. Update storyboard after editing a section
        saved_sb["sections"]["objective"] = "Reduce clinic wait times by 30%."
        put_res = self.client.put(f"/api/storyboards/{sb_id}", json=saved_sb)
        self.assertEqual(put_res.status_code, 200)
        self.assertEqual(
            put_res.get_json()["storyboard"]["sections"]["objective"],
            "Reduce clinic wait times by 30%.",
        )

        # 5. Download as Markdown and JSON
        md_res = self.client.get(f"/api/storyboards/{sb_id}/download?format=md")
        self.assertEqual(md_res.status_code, 200)
        self.assertIn(b"# ClinicFlow", md_res.data)

        json_res = self.client.get(f"/api/storyboards/{sb_id}/download?format=json")
        self.assertEqual(json_res.status_code, 200)
        self.assertEqual(json.loads(json_res.data)["title"], "ClinicFlow")

        # 6. Delete storyboard
        del_res = self.client.delete(f"/api/storyboards/{sb_id}")
        self.assertEqual(del_res.status_code, 200)

        missing_res = self.client.get(f"/api/storyboards/{sb_id}")
        self.assertEqual(missing_res.status_code, 404)

    @patch("app.generate_storyboard")
    def test_generate_handles_ollama_offline_gracefully(self, mock_gen: MagicMock) -> None:
        mock_gen.side_effect = OllamaServiceError("Ollama is offline.", status_code=503)

        res = self.client.post(
            "/api/generate",
            json={
                "title": "Test",
                "domain": "Web",
                "description": "Desc",
                "requirements": "Reqs",
            },
        )
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.get_json()["error"], "Ollama is offline.")

    @patch("app.regenerate_section")
    def test_regenerate_section_endpoint(self, mock_regen: MagicMock) -> None:
        mock_regen.return_value = "Refined workflow steps."

        res = self.client.post(
            "/api/regenerate-section",
            json={
                "title": "ClinicFlow",
                "domain": "Healthcare",
                "description": "Patient portal",
                "requirements": "Booking",
                "section_key": "workflow",
                "current_sections": _sample_sections(),
                "instruction": "Make steps clearer",
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(body["section_key"], "workflow")
        self.assertEqual(body["content"], "Refined workflow steps.")


if __name__ == "__main__":
    unittest.main()
