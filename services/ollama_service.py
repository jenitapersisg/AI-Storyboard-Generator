"""Chunked storyboard generation using the local Ollama API."""

import json
import re
from typing import Any

import requests


OLLAMA_BASE_URL = "http://localhost:11434"
OLLAMA_MODEL = "llama3.2"
CHUNK_CHAR_LIMIT = 7000
REQUEST_TIMEOUT_SECONDS = 600


class OllamaServiceError(Exception):
    def __init__(self, message, status_code=500):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def check_ollama_status():
    try:
        response = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        response.raise_for_status()
        models = response.json().get("models", [])
        model_available = any(
            model.get("name", "").startswith(OLLAMA_MODEL) for model in models
        )
        return {
            "connected": True,
            "model_available": model_available,
            "model": OLLAMA_MODEL,
        }
    except requests.RequestException:
        return {"connected": False, "model_available": False, "model": OLLAMA_MODEL}


def split_text_into_chunks(text: str, max_chars: int = CHUNK_CHAR_LIMIT) -> list[str]:
    """Split text into manageable chunks without dropping or reordering characters."""
    if not text:
        return []
    chunks = []
    start = 0
    text_length = len(text)
    while start < text_length:
        end = min(start + max_chars, text_length)
        if end < text_length:
            # Prefer a paragraph/line boundary, but never create a tiny chunk.
            boundary = text.rfind("\n", start + max_chars // 2, end)
            if boundary > start:
                end = boundary + 1
        chunks.append(text[start:end])
        start = end
    return chunks


def _call_ollama_json(prompt: str, system_prompt: str) -> dict[str, Any]:
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]
    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 3500},
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        message = response.json().get("message", {}).get("content", "")
        if not message:
            raise OllamaServiceError("Ollama returned an empty response.", 502)
        try:
            parsed = json.loads(message)
        except json.JSONDecodeError as exc:
            raise OllamaServiceError(
                "Ollama returned an invalid structured response. Please try generating again.", 502
            ) from exc
        if not isinstance(parsed, dict):
            raise OllamaServiceError("Ollama returned an unexpected response format.", 502)
        return parsed
    except requests.Timeout as exc:
        raise OllamaServiceError(
            "Ollama took too long to process one document section. Try again or use fewer/lower-size files.",
            504,
        ) from exc
    except requests.HTTPError as exc:
        detail = ""
        try:
            detail = exc.response.json().get("error", "")
        except Exception:
            detail = exc.response.text[:250] if exc.response is not None else ""
        raise OllamaServiceError(
            f"Ollama returned an HTTP error: {detail or str(exc)}", 502
        ) from exc
    except requests.RequestException as exc:
        raise OllamaServiceError(f"Could not communicate with Ollama: {exc}", 503) from exc


def _normalize_question(question: dict[str, Any]) -> dict[str, Any] | None:
    prompt = str(question.get("question", "")).strip()
    options = question.get("options", [])
    answer = str(question.get("correct_answer", "")).strip().upper()
    explanation = str(question.get("explanation", "")).strip()
    if not prompt or not isinstance(options, list) or len(options) != 4:
        return None
    if answer not in {"A", "B", "C", "D"}:
        return None
    normalized_options = [str(option).strip() for option in options]
    if any(not option for option in normalized_options) or not explanation:
        return None
    return {
        "question": prompt,
        "options": normalized_options,
        "correct_answer": answer,
        "explanation": explanation,
    }


def _process_chunk(chunk: str, chunk_number: int, total_chunks: int) -> dict[str, Any]:
    system_prompt = """You are an expert instructional designer. Convert source material into accurate, learner-friendly eLearning storyboard content. Use only facts supported by the supplied source chunk. Never invent missing facts. Preserve all important definitions, concepts, steps, examples, conditions, and distinctions. Do not repeat content from other chunks because you cannot see them."""
    prompt = f"""Process source segment {chunk_number} of {total_chunks}.

Return ONLY a valid JSON object with this exact structure:
{{
  "topic": "short overall topic name",
  "summary": "summary of the important information in this segment, maximum 80 words",
  "screens": [
    {{"title": "meaningful screen heading", "content": "Markdown content for this screen"}}
  ],
  "questions": [
    {{"question": "complete MCQ question", "options": ["A) ...", "B) ...", "C) ...", "D) ..."], "correct_answer": "A", "explanation": "brief explanation supported by the source"}}
  ]
}}

Rules:
- Create as many educational screens as this segment needs to cover its important information. Usually 1 to 4, but do not omit concepts to meet a screen limit.
- Each screen should focus on one main concept or a closely related group of concepts.
- Use subheadings, definitions, examples, numbered steps, and bullet points where useful.
- Keep the content detailed enough to preserve important information; do not over-compress it.
- Do NOT create Introduction, Objectives, Summary, or CYU screens here.
- Create 1 or 2 complete multiple-choice questions from this segment.
- Every question must have exactly four options, exactly one correct answer labelled A, B, C, or D, and an explanation.
- Questions must test actual material in the source, not general knowledge.
- Do not use placeholders or refer to missing source material.

SOURCE MATERIAL:
{chunk}
"""
    data = _call_ollama_json(prompt, system_prompt)
    screens = data.get("screens")
    if not isinstance(screens, list) or not screens:
        raise OllamaServiceError(
            f"Ollama did not create any educational screens for source segment {chunk_number}.", 502
        )
    clean_screens = []
    for screen in screens:
        if isinstance(screen, dict):
            title = str(screen.get("title", "")).strip()
            content = str(screen.get("content", "")).strip()
            if title and content:
                clean_screens.append({"title": title, "content": content})
    if not clean_screens:
        raise OllamaServiceError(
            f"Ollama returned empty screen content for source segment {chunk_number}.", 502
        )

    questions = []
    raw_questions = data.get("questions", [])
    if isinstance(raw_questions, list):
        for item in raw_questions:
            if isinstance(item, dict):
                normalized = _normalize_question(item)
                if normalized:
                    questions.append(normalized)
    if not questions:
        raise OllamaServiceError(
            f"Ollama did not return a complete CYU question for source segment {chunk_number}. Please retry.",
            502,
        )

    return {
        "topic": str(data.get("topic", "Learning Topic")).strip() or "Learning Topic",
        "summary": str(data.get("summary", "")).strip(),
        "screens": clean_screens,
        "questions": questions,
    }


def _unique_titles(screens: list[dict[str, str]]) -> list[str]:
    seen = set()
    titles = []
    for screen in screens:
        title = re.sub(r"\s+", " ", screen["title"]).strip()
        if title.lower() not in seen:
            seen.add(title.lower())
            titles.append(title)
    return titles


def generate_storyboard(source_text: str, source_names: list[str] | None = None, progress_callback=None) -> dict[str, str]:
    """Generate a variable-length storyboard from every chunk of source text."""
    if not source_text or not source_text.strip():
        raise ValueError("No readable document content was provided.")

    chunks = split_text_into_chunks(source_text)
    if not chunks:
        raise ValueError("No readable document content was provided.")

    generated_segments = []
    for index, chunk in enumerate(chunks, start=1):
        generated_segments.append(_process_chunk(chunk, index, len(chunks)))
        if progress_callback:
            progress_callback(index, len(chunks))

    topic = generated_segments[0]["topic"]
    content_screens = [screen for segment in generated_segments for screen in segment["screens"]]
    questions = [question for segment in generated_segments for question in segment["questions"]]
    summaries = [segment["summary"] for segment in generated_segments if segment["summary"]]

    source_count = len(source_names or [])
    source_label = f"{source_count} uploaded document(s)" if source_count else "the uploaded learning material"
    all_titles = _unique_titles(content_screens)

    lines = [
        f"# {topic} — eLearning Storyboard",
        "",
        "## Screen 1: Introduction",
        "",
        "**Type:** INTRODUCTION",
        "",
        f"This storyboard introduces **{topic}**, using information extracted from {source_label}. It follows the supplied learning material and expands the number of educational screens according to the amount of source content so that key concepts can be covered in detail.",
        "",
        "## Screen 2: Learning Objectives",
        "",
        "**Type:** OBJECTIVES",
        "",
        "By the end of this lesson, learners should be able to:",
        "",
    ]
    objective_titles = all_titles[:12]
    for title in objective_titles:
        lines.append(f"- Explain and apply the key ideas related to **{title}**.")
    if not objective_titles:
        lines.append("- Explain the main concepts presented in the learning material.")

    screen_number = 3
    for screen in content_screens:
        lines.extend([
            "",
            f"## Screen {screen_number}: {screen['title']}",
            "",
            "**Type:** SCREEN",
            "",
            screen["content"],
        ])
        screen_number += 1

    # Summary is placed before the CYU screens so that all CYUs are at the very end.
    lines.extend(["", f"## Screen {screen_number}: Summary", "", "**Type:** SUMMARY", ""])
    lines.append("Key points covered in the uploaded material:")
    lines.append("")
    for summary in summaries:
        lines.append(f"- {summary}")
    screen_number += 1

    for index, question in enumerate(questions, start=1):
        lines.extend([
            "",
            f"## Screen {screen_number}: Check Your Understanding {index}",
            "",
            "**Type:** CYU",
            "",
            f"**Question:** {question['question']}",
            "",
        ])
        lines.extend(question["options"])
        lines.extend([
            "",
            f"**Correct Answer:** {question['correct_answer']}",
            "",
            f"**Explanation:** {question['explanation']}",
        ])
        screen_number += 1

    content = "\n".join(lines).strip() + "\n"
    return {
        "title": f"{topic} — eLearning Storyboard",
        "description": f"Generated from {source_count or 1} uploaded source document(s), processed in {len(chunks)} content segment(s).",
        "domain": topic,
        "requirements": "Variable-length storyboard; all extracted source text is processed in chunks. CYU questions are grouped at the end.",
        "content": content,
    }
