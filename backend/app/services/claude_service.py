"""
Claude API service — three structured LLM calls for Phase 1.

Uses AsyncAnthropic for true async I/O (no asyncio.to_thread needed).
All three functions instruct Claude to return ONLY valid JSON via a strict
system prompt. Temperature=0 ensures deterministic, structured output.

Functions:
    extract_resume_skills   — parse resume text → skills + experience_years
    parse_job_description   — parse JD text → company, role, skills, tech stack, weights
    analyze_skill_gaps      — compare candidate skills vs JD requirements → gap list
"""

import json
import logging
import re
from typing import Any

import anthropic

from app.config import settings

logger = logging.getLogger(__name__)

_MODEL = "claude-sonnet-4-6"
_TEMPERATURE = 0  # Deterministic JSON output


def _strip_code_fences(text: str) -> str:
    """
    Remove markdown code fences that Claude sometimes adds despite instructions.
    Handles ```json ... ``` and ``` ... ``` wrappers robustly.
    """
    text = text.strip()
    # Strip opening ```json or ```
    text = re.sub(r"^```(?:json)?\s*\n?", "", text)
    # Strip closing ```
    text = re.sub(r"\n?```\s*$", "", text)
    return text.strip()


def _get_client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


# =============================================================================
# SYSTEM PROMPTS
# =============================================================================

_RESUME_SYSTEM = """\
You are a resume parser. Extract structured information from the resume text provided.
Return ONLY a valid JSON object with this exact schema — no markdown, no explanation, no code fences:
{
  "extracted_skills": [
    {
      "name": "string (skill name)",
      "proficiency": "string — one of: beginner, intermediate, advanced, expert",
      "years_exp": number or null,
      "evidence": "string — direct quote or paraphrase from the resume"
    }
  ],
  "experience_years": integer
}
Rules:
- Include both technical and non-technical skills visible in the resume.
- proficiency must be exactly one of: beginner, intermediate, advanced, expert.
- years_exp is years using that specific skill; null if not determinable.
- experience_years is total career length in years (0 if not determinable).
- Return JSON only. No markdown. No explanation. No code fences."""

_JD_SYSTEM = """\
You are a job description parser. Extract structured information from the job description provided.
Return ONLY a valid JSON object with this exact schema — no markdown, no explanation, no code fences:
{
  "company_name": "string or null",
  "role_title": "string or null",
  "seniority_level": "string — one of: junior, mid, senior, staff, principal, director — or null",
  "required_skills": ["string", ...],
  "tech_stack": ["string", ...],
  "interview_focus_weights": {
    "behavioral": 0.0,
    "sql": 0.0,
    "python_dsa": 0.0,
    "ml_concepts": 0.0,
    "statistics": 0.0,
    "system_design": 0.0,
    "case_study": 0.0,
    "data_modeling": 0.0
  }
}
Rules:
- required_skills: all skills explicitly required or strongly implied. Each entry is a plain skill name.
- tech_stack: specific tools, frameworks, languages, cloud platforms (Python, Spark, AWS, dbt, etc.).
- interview_focus_weights: your best estimate of interview emphasis. Values must sum to 1.0. Omit 0.0 entries.
- seniority_level must be exactly one of: junior, mid, senior, staff, principal, director (or null).
- Return JSON only. No markdown. No explanation. No code fences."""

_GAP_ANALYSIS_SYSTEM = """\
You are a skills gap analyst. Given a candidate's extracted skills and a job's required skills,
produce a detailed gap analysis for every required skill.
Return ONLY a valid JSON array — no markdown, no explanation, no code fences:
[
  {
    "skill_name": "string — exact skill name from required_skills",
    "match_type": "string — one of: strong, partial, gap",
    "confidence_score": number between 0.0 and 1.0,
    "bridge_suggestion": "string or null",
    "evidence": "string or null"
  }
]
Definitions:
- strong: candidate has clear evidence of this skill with meaningful experience.
- partial: candidate has adjacent or transferable experience but not a direct match (e.g., pandas but not Spark).
- gap: no evidence of this skill in the candidate profile.
- confidence_score: your confidence in the classification (0.0 = not confident, 1.0 = certain).
- bridge_suggestion: for 'partial' or 'gap' skills ONLY — 1-2 sentence actionable suggestion on how to
  address or frame this in an interview. Set to null for 'strong' matches.
- evidence: for 'strong' or 'partial' — quote or paraphrase from the resume that supports the match.
  Set to null for 'gap'.
Rules:
- Analyze EVERY skill in required_skills. Do not skip any.
- Do not add skills that are not in required_skills.
- Return JSON array only. No markdown. No explanation. No code fences."""


# =============================================================================
# PUBLIC FUNCTIONS
# =============================================================================


async def extract_resume_skills(resume_text: str) -> dict[str, Any]:
    """
    Call Claude to extract structured skills from raw resume text.

    Args:
        resume_text: Plain text content of the resume.

    Returns:
        dict with keys:
            extracted_skills: list of skill objects
            experience_years: int

    Raises:
        ClaudeAPIError: if the Anthropic API call fails.
        ClaudeParseError: if Claude returns non-JSON or a schema mismatch.
    """
    client = _get_client()
    try:
        message = await client.messages.create(
            model=_MODEL,
            max_tokens=4096,
            temperature=_TEMPERATURE,
            system=_RESUME_SYSTEM,
            messages=[{"role": "user", "content": f"Resume text:\n\n{resume_text}"}],
        )
        raw = message.content[0].text
    except anthropic.APIError as exc:
        raise ClaudeAPIError(f"Anthropic API error during resume extraction: {exc}") from exc

    stripped = _strip_code_fences(raw)
    try:
        result = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ClaudeParseError(f"Claude returned non-JSON for resume extraction: {stripped[:300]}") from exc

    if "extracted_skills" not in result or "experience_years" not in result:
        raise ClaudeParseError(f"Missing required keys in resume extraction response: {raw[:300]}")

    return result


async def parse_job_description(jd_text: str) -> dict[str, Any]:
    """
    Call Claude to extract structured data from a job description.

    Args:
        jd_text: Raw job description text.

    Returns:
        dict with keys:
            company_name, role_title, seniority_level,
            required_skills, tech_stack, interview_focus_weights

    Raises:
        ClaudeAPIError: if the Anthropic API call fails.
        ClaudeParseError: if Claude returns non-JSON or a schema mismatch.
    """
    client = _get_client()
    try:
        message = await client.messages.create(
            model=_MODEL,
            max_tokens=1024,
            temperature=_TEMPERATURE,
            system=_JD_SYSTEM,
            messages=[{"role": "user", "content": f"Job description:\n\n{jd_text}"}],
        )
        raw = message.content[0].text
    except anthropic.APIError as exc:
        raise ClaudeAPIError(f"Anthropic API error during JD parsing: {exc}") from exc

    try:
        result = json.loads(_strip_code_fences(raw))
    except json.JSONDecodeError as exc:
        raise ClaudeParseError(f"Claude returned non-JSON for JD parsing: {raw[:300]}") from exc

    required_keys = {"required_skills", "tech_stack", "interview_focus_weights"}
    if not required_keys.issubset(result.keys()):
        raise ClaudeParseError(f"Missing required keys in JD parse response: {raw[:300]}")

    return result


async def analyze_skill_gaps(
    extracted_skills: list[dict[str, Any]],
    required_skills: list[str],
) -> list[dict[str, Any]]:
    """
    Call Claude to compare candidate skills against JD requirements.

    Args:
        extracted_skills: List of skill objects from extract_resume_skills().
        required_skills: List of skill name strings from parse_job_description().

    Returns:
        List of gap dicts, each with:
            skill_name, match_type, confidence_score, bridge_suggestion, evidence

    Raises:
        ClaudeAPIError: if the Anthropic API call fails.
        ClaudeParseError: if Claude returns non-JSON or non-list.
    """
    user_message = (
        f"Candidate extracted skills:\n{json.dumps(extracted_skills, indent=2)}\n\n"
        f"Job required skills:\n{json.dumps(required_skills, indent=2)}"
    )
    client = _get_client()
    try:
        message = await client.messages.create(
            model=_MODEL,
            max_tokens=3000,
            temperature=_TEMPERATURE,
            system=_GAP_ANALYSIS_SYSTEM,
            messages=[{"role": "user", "content": user_message}],
        )
        raw = message.content[0].text
    except anthropic.APIError as exc:
        raise ClaudeAPIError(f"Anthropic API error during gap analysis: {exc}") from exc

    try:
        result = json.loads(_strip_code_fences(raw))
    except json.JSONDecodeError as exc:
        raise ClaudeParseError(f"Claude returned non-JSON for gap analysis: {raw[:300]}") from exc

    if not isinstance(result, list):
        raise ClaudeParseError(f"Claude returned non-list for gap analysis: {raw[:300]}")

    return result


# =============================================================================
# CUSTOM EXCEPTIONS
# =============================================================================


class ClaudeAPIError(Exception):
    """Raised when the Anthropic API call itself fails (network, auth, rate limit)."""


class ClaudeParseError(Exception):
    """Raised when Claude's response cannot be parsed as expected JSON."""
