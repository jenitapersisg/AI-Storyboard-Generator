"""
Ollama Service Module for AI Storyboard Generator.

Connects to the locally running Ollama REST API (default: http://localhost:11434)
to generate structured project storyboards and regenerate individual sections
using the Llama 3.2 model.
"""

import json
import os
import re
from typing import Any, Dict, List, Tuple

import httpx

# Configuration defaults (can be overridden via environment variables if desired)
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2")

# Canonical list of storyboard sections in display order:
# (json_key, human_readable_title, guidance_for_model)
STORYBOARD_SECTIONS: List[Tuple[str, str, str]] = [
    (
        "project_overview",
        "Project Overview",
        "A clear, engaging summary of what the project is, the problem it solves, and its core value proposition.",
    ),
    (
        "objective",
        "Objective",
        "Specific, measurable goals and primary objectives the project aims to achieve.",
    ),
    (
        "features",
        "Features",
        "Key user-facing and system features presented as clear bullet points.",
    ),
    (
        "target_users",
        "Target Users",
        "Primary user personas, stakeholders, and who benefits from this project.",
    ),
    (
        "functional_requirements",
        "Functional Requirements",
        "Concrete system capabilities, behaviors, and rules required for the application to work.",
    ),
    (
        "modules",
        "Modules",
        "Logical software components/modules and each module's responsibility.",
    ),
    (
        "workflow",
        "Workflow",
        "Step-by-step end-to-end user and system journey from input to final output.",
    ),
    (
        "expected_outcome",
        "Expected Outcome",
        "Tangible deliverables, impact, and success criteria once the project is completed.",
    ),
]

SECTION_LABELS: Dict[str, str] = {key: label for key, label, _ in STORYBOARD_SECTIONS}


class OllamaServiceError(Exception):
    """Custom exception raised when Ollama cannot be reached or fails to generate valid output."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _normalize_section_value(value: Any) -> str:
    """
    Convert any JSON value (string, list, or dictionary) returned by the LLM
    into clean, human-readable text so it renders and edits neatly in the UI.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        lines: List[str] = []
        for item in value:
            if isinstance(item, dict):
                parts = [f"{k}: {v}" for k, v in item.items() if v is not None]
                lines.append(f"- {' | '.join(parts)}")
            else:
                text = str(item).strip()
                if text:
                    # Avoid double bullets if the model already prefixed with '-' or '*'
                    if text.startswith(("-", "*", "•")):
                        lines.append(text)
                    else:
                        lines.append(f"- {text}")
        return "\n".join(lines)
    if isinstance(value, dict):
        lines = []
        for k, v in value.items():
            formatted_val = _normalize_section_value(v)
            lines.append(f"- {k}: {formatted_val}")
        return "\n".join(lines)
    return str(value).strip()


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    """
    Parse a JSON object from Ollama's response text.
    Handles optional markdown code fences if the model wraps JSON in ```json ... ```.
    """
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # Fallback: locate the outermost JSON object boundaries if extra prose leaked in
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    raise OllamaServiceError(
        "Llama 3.2 returned a response that could not be parsed as a structured storyboard JSON. Please try generating again.",
        status_code=502,
    )


def _call_ollama_chat(
    messages: List[Dict[str, str]],
    expect_json: bool = False,
    base_url: str = OLLAMA_BASE_URL,
    model: str = OLLAMA_MODEL,
    timeout_seconds: float = 120.0,
) -> str:
    """
    Send a chat completion request to Ollama's local REST API (/api/chat)
    and return the assistant message content.
    """
    endpoint = f"{base_url}/api/chat"
    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.4,
        },
    }
    if expect_json:
        payload["format"] = "json"

    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            response = client.post(endpoint, json=payload)
            response.raise_for_status()
            data = response.json()
    except httpx.ConnectError as exc:
        raise OllamaServiceError(
            f"Could not connect to local Ollama at {base_url}. Make sure Ollama is running (e.g., run 'ollama serve' in your terminal).",
            status_code=503,
        ) from exc
    except httpx.TimeoutException as exc:
        raise OllamaServiceError(
            "Ollama took too long to respond while generating content. Please try again or shorten the prompt.",
            status_code=504,
        ) from exc
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        detail = ""
        try:
            detail = exc.response.json().get("error", "")
        except ValueError:
            detail = exc.response.text[:200]

        if status == 404 or "not found" in detail.lower():
            raise OllamaServiceError(
                f"Model '{model}' was not found in Ollama. Run 'ollama pull {model}' in your terminal first.",
                status_code=503,
            ) from exc
        raise OllamaServiceError(
            f"Ollama returned an HTTP {status} error: {detail or 'Unknown error'}.",
            status_code=502,
        ) from exc
    except httpx.HTTPError as exc:
        raise OllamaServiceError(
            f"Unexpected network error communicating with Ollama: {exc}",
            status_code=502,
        ) from exc
    except ValueError as exc:
        raise OllamaServiceError(
            "Received invalid JSON payload from Ollama API.",
            status_code=502,
        ) from exc

    content = data.get("message", {}).get("content", "")
    if not content or not isinstance(content, str):
        raise OllamaServiceError(
            "Ollama returned an empty response. Please try again.",
            status_code=502,
        )
    return content


def check_ollama_status(
    base_url: str = OLLAMA_BASE_URL,
    model: str = OLLAMA_MODEL,
) -> Dict[str, Any]:
    """
    Check whether the local Ollama server is reachable and whether the configured
    Llama 3.2 model is pulled locally.
    """
    endpoint = f"{base_url}/api/tags"
    try:
        with httpx.Client(timeout=1.5) as client:
            response = client.get(endpoint)
            response.raise_for_status()
            payload = response.json()
    except httpx.ConnectError:
        return {
            "connected": False,
            "model": model,
            "model_available": False,
            "models": [],
            "message": f"Ollama is not reachable at {base_url}. Start Ollama with 'ollama serve'.",
        }
    except httpx.HTTPError as exc:
        return {
            "connected": False,
            "model": model,
            "model_available": False,
            "models": [],
            "message": f"Unable to reach Ollama: {exc}",
        }
    except ValueError:
        return {
            "connected": False,
            "model": model,
            "model_available": False,
            "models": [],
            "message": "Ollama responded with unexpected data.",
        }

    available_models = [
        item.get("name", "")
        for item in payload.get("models", [])
        if item.get("name")
    ]
    model_available = any(
        name == model or name.startswith(f"{model}:")
        for name in available_models
    )

    if model_available:
        message = f"Connected to Ollama · {model} ready"
    else:
        message = f"Ollama is running, but '{model}' is not pulled yet. Run 'ollama pull {model}'."

    return {
        "connected": True,
        "model": model,
        "model_available": model_available,
        "models": available_models,
        "message": message,
    }


def generate_storyboard(
    title: str,
    description: str,
    domain: str,
    requirements: str,
    base_url: str = OLLAMA_BASE_URL,
    model: str = OLLAMA_MODEL,
) -> Dict[str, str]:
    """
    Generate a complete 8-section structured project storyboard using Ollama (Llama 3.2).

    Returns a dictionary keyed by the 8 canonical section keys.
    """
    section_instructions = "\n".join(
        f'- "{key}" ({label}): {guidance}'
        for key, label, guidance in STORYBOARD_SECTIONS
    )

    system_prompt = (
        "You are an expert software architect and product strategist. "
        "Your job is to produce clear, practical, well-structured project storyboards. "
        "Always respond with a single valid JSON object containing exactly the requested keys. "
        "For list-oriented sections (features, target_users, functional_requirements, modules, workflow), "
        "you may use concise bullet points or numbered steps separated by newlines inside each string value."
    )

    user_prompt = (
        "Create a comprehensive, structured project storyboard for the following project:\n\n"
        f"Project Title: {title}\n"
        f"Project Domain: {domain}\n"
        f"Project Description: {description}\n"
        f"Requirements & Constraints: {requirements}\n\n"
        "Return a JSON object with these exact 8 keys:\n"
        f"{section_instructions}\n\n"
        "Ensure every section is specific to this project (never generic placeholder text) "
        "and clearly written for developers and stakeholders."
    )

    raw_response = _call_ollama_chat(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        expect_json=True,
        base_url=base_url,
        model=model,
    )

    parsed = _extract_json_object(raw_response)

    # Normalize all 8 expected sections and ensure no expected key is missing
    structured_sections: Dict[str, str] = {}
    for key, label, _ in STORYBOARD_SECTIONS:
        # Support exact key or occasional title-cased key returned by smaller models
        raw_val = parsed.get(key)
        if raw_val is None:
            raw_val = parsed.get(label)
        if raw_val is None:
            raw_val = parsed.get(label.lower())

        normalized = _normalize_section_value(raw_val)
        if not normalized:
            raise OllamaServiceError(
                f"Llama 3.2 omitted the '{label}' section. Please try generating again.",
                status_code=502,
            )
        structured_sections[key] = normalized

    return structured_sections


def regenerate_section(
    title: str,
    description: str,
    domain: str,
    requirements: str,
    section_key: str,
    current_sections: Dict[str, str],
    instruction: str = "",
    base_url: str = OLLAMA_BASE_URL,
    model: str = OLLAMA_MODEL,
) -> str:
    """
    Regenerate a single section of an existing storyboard while keeping it consistent
    with the project details and the remaining storyboard sections.
    """
    if section_key not in SECTION_LABELS:
        raise OllamaServiceError(f"Invalid section key: '{section_key}'.", status_code=400)

    target_label = SECTION_LABELS[section_key]
    target_guidance = next(
        guidance for key, _, guidance in STORYBOARD_SECTIONS if key == section_key
    )

    context_lines = []
    for key, label, _ in STORYBOARD_SECTIONS:
        if key != section_key and current_sections.get(key):
            context_lines.append(f"### {label}\n{current_sections[key]}")
    existing_context = "\n\n".join(context_lines)

    refinement_note = (
        f"\nUser's specific refinement request for this section: {instruction}\n"
        if instruction.strip()
        else "\nProvide a fresh, improved, and more detailed version of this section.\n"
    )

    system_prompt = (
        "You are an expert software architect refining one section of a project storyboard. "
        "Return ONLY the updated content for the requested section as clean plain text or markdown bullets. "
        "Do NOT wrap your answer in JSON or repeat the section title header."
    )

    user_prompt = (
        f"Project Title: {title}\n"
        f"Project Domain: {domain}\n"
        f"Project Description: {description}\n"
        f"Requirements & Constraints: {requirements}\n\n"
        f"Other Storyboard Sections for Context:\n{existing_context}\n\n"
        f"Target Section to Regenerate: {target_label}\n"
        f"Section Purpose: {target_guidance}\n"
        f"Current Content:\n{current_sections.get(section_key, '')}\n"
        f"{refinement_note}"
        "Write the new content for this section only:"
    )

    regenerated = _call_ollama_chat(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        expect_json=False,
        base_url=base_url,
        model=model,
    )

    return regenerated.strip()
