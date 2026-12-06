"""
Interview service — three structured LLM calls for Phase 2.

Uses AsyncAnthropic (same pattern as claude_service.py).
Temperature=0 for deterministic, structured output.

Functions:
    generate_behavioral_questions  — generate 5 STAR-format questions tailored to JD + gaps
    score_behavioral_answer        — score a STAR answer across 5 dimensions + feedback
    generate_session_summary       — produce executive summary over all Q&A pairs
"""

import json
import logging
import re
from typing import Any

import anthropic

from app.config import settings
from app.services.claude_service import ClaudeAPIError, ClaudeParseError

logger = logging.getLogger(__name__)

_MODEL = "claude-sonnet-4-6"
_TEMPERATURE = 0


def _strip_code_fences(text: str) -> str:
    """Remove markdown code fences Claude sometimes adds despite instructions."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*\n?", "", text)
    text = re.sub(r"\n?```\s*$", "", text)
    return text.strip()


def _get_client() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


# =============================================================================
# PERSONA DESCRIPTIONS
# =============================================================================

_PERSONA_DESCRIPTIONS = {
    "alex": (
        "Alex (The Coach): warm and encouraging tone. Lead with the candidate's strengths. "
        "Phrase questions to build confidence. Frame feedback positively before identifying gaps."
    ),
    "jordan": (
        "Jordan (The Professional): balanced and realistic tone. Ask clear, direct questions "
        "a senior hiring manager would ask. Give honest, constructive feedback."
    ),
    "morgan": (
        "Morgan (The Bar Raiser): demanding and high-bar tone. Probe for depth, specificity, "
        "and measurable impact. Expect strong STAR structure and concrete numbers."
    ),
}

# =============================================================================
# SYSTEM PROMPTS
# =============================================================================

_QUESTION_GEN_SYSTEM = """\
You are an expert behavioral interview coach acting as interviewer persona: {persona_desc}

Generate exactly {n} behavioral interview questions tailored to the job and candidate context provided.
Return ONLY a valid JSON array — no markdown, no explanation, no code fences:
[
  {{
    "question_text": "string — the full interview question",
    "category": "string — one of: behavioral_universal, behavioral_company_lp",
    "subcategory": "string — e.g. ambiguity, ownership, impact, collaboration, conflict, failure, leadership",
    "difficulty": integer between 1 and 5,
    "expected_format": "STAR",
    "sample_answer": "string — 2-3 sentence outline of what a strong answer covers"
  }}
]
Rules:
- Questions must be specific to the role and company (if provided), not generic.
- Vary subcategories — no two questions should cover the same competency.
- For partial/gap skills, write questions that let the candidate bridge adjacent experience.
- difficulty 3 = standard, 4 = senior-level depth required, 5 = bar-raiser follow-up quality.
- Return JSON array only. No markdown. No explanation. No code fences."""

_SCORING_SYSTEM = """\
You are an expert behavioral interview evaluator acting as interviewer persona: {persona_desc}

Score the candidate's answer to a behavioral interview question.
Return ONLY a valid JSON object — no markdown, no explanation, no code fences:
{{
  "score_ambiguity": integer 1-5,
  "score_scope_influence": integer 1-5,
  "score_execution": integer 1-5,
  "score_communication": integer 1-5,
  "score_impact": integer 1-5,
  "star_detected": boolean,
  "star_quality": {{
    "situation": boolean,
    "task": boolean,
    "action": boolean,
    "result": boolean
  }},
  "feedback_text": "string — 2-3 sentences summarising answer quality",
  "improvement_suggestion": "string — 1-2 specific, actionable improvements",
  "rewrite_example": "string — 1-2 sentences showing how to open the answer more strongly"
}}
Scoring rubric (1-5 for each dimension):
- score_ambiguity: handled unclear requirements or competing priorities (1=ignored, 5=clarified proactively)
- score_scope_influence: showed impact beyond direct responsibility (1=individual only, 5=cross-org)
- score_execution: described concrete actions taken (1=vague, 5=specific steps with ownership)
- score_communication: answer was clear, structured, concise (1=rambling, 5=crisp STAR narrative)
- score_impact: quantified outcomes or business value (1=no result, 5=clear measurable impact)
- star_detected: true if answer follows Situation-Task-Action-Result structure overall
- star_quality: true for each STAR component that was present and substantive
Return JSON only. No markdown. No explanation. No code fences."""

_SUMMARY_SYSTEM = """\
You are an expert interview coach. Given a completed behavioral mock interview session,
produce an executive summary of the candidate's performance.
Return ONLY a valid JSON object — no markdown, no explanation, no code fences:
{{
  "strengths": ["string", ...],
  "improvements": ["string", ...],
  "predicted_readiness_msg": "string — e.g. '~2 sessions away from interview-ready'"
}}
Rules:
- strengths: 2-4 specific observed patterns where the candidate performed well. Be concrete.
- improvements: 2-4 specific, prioritised action items. Be honest and direct.
- predicted_readiness_msg: based on the scores, give a candid 1-sentence readiness estimate.
Return JSON only. No markdown. No explanation. No code fences."""


# =============================================================================
# PUBLIC FUNCTIONS
# =============================================================================


async def generate_behavioral_questions(
    jd_data: dict[str, Any],
    skill_gaps: list[dict[str, Any]],
    persona: str,
    n: int = 5,
    story_context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Generate n behavioral interview questions tailored to the JD and candidate gaps.

    Args:
        jd_data: Parsed JD dict with company_name, role_title, required_skills, tech_stack.
        skill_gaps: List of gap dicts from gap analysis (skill_name, match_type, bridge_suggestion).
        persona: One of "alex", "jordan", "morgan".
        n: Number of questions to generate (default 5).
        story_context: Optional story dict (title, competencies, full_version) the
            questions should draw out — used by the five-minute daily mode.

    Returns:
        List of question dicts with: question_text, category, subcategory,
        difficulty, expected_format, sample_answer.
    """
    persona_desc = _PERSONA_DESCRIPTIONS.get(persona, _PERSONA_DESCRIPTIONS["jordan"])
    system = _QUESTION_GEN_SYSTEM.format(persona_desc=persona_desc, n=n)

    partial_gaps = [g for g in skill_gaps if g.get("match_type") in ("partial", "gap")]
    user_message = (
        f"Job context:\n{json.dumps(jd_data, indent=2)}\n\n"
        f"Candidate skill gaps (partial/gap matches to address):\n"
        f"{json.dumps(partial_gaps, indent=2)}"
    )
    if story_context:
        user_message += (
            f"\n\nCandidate story to draw out (ask questions this story could answer):\n"
            f"{json.dumps(story_context, indent=2)}"
        )

    client = _get_client()
    try:
        message = await client.messages.create(
            model=_MODEL,
            max_tokens=3000,
            temperature=_TEMPERATURE,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
        raw = message.content[0].text
    except anthropic.APIError as exc:
        raise ClaudeAPIError(f"Anthropic API error during question generation: {exc}") from exc

    stripped = _strip_code_fences(raw)
    try:
        result = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ClaudeParseError(f"Claude returned non-JSON for question generation: {stripped[:300]}") from exc

    if not isinstance(result, list):
        raise ClaudeParseError(f"Claude returned non-list for question generation: {stripped[:300]}")

    return result


async def score_behavioral_answer(
    question_text: str,
    answer_text: str,
    persona: str,
) -> dict[str, Any]:
    """
    Score a behavioral answer across 5 dimensions with STAR detection and feedback.

    Args:
        question_text: The interview question that was asked.
        answer_text: The candidate's answer.
        persona: One of "alex", "jordan", "morgan" — affects tone of feedback.

    Returns:
        Dict with: score_ambiguity, score_scope_influence, score_execution,
        score_communication, score_impact, total_score (computed here),
        star_detected, star_quality, feedback_text, improvement_suggestion,
        rewrite_example.
    """
    persona_desc = _PERSONA_DESCRIPTIONS.get(persona, _PERSONA_DESCRIPTIONS["jordan"])
    system = _SCORING_SYSTEM.format(persona_desc=persona_desc)

    user_message = f"Interview question:\n{question_text}\n\nCandidate's answer:\n{answer_text}"

    client = _get_client()
    try:
        message = await client.messages.create(
            model=_MODEL,
            max_tokens=1500,
            temperature=_TEMPERATURE,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
        raw = message.content[0].text
    except anthropic.APIError as exc:
        raise ClaudeAPIError(f"Anthropic API error during answer scoring: {exc}") from exc

    stripped = _strip_code_fences(raw)
    try:
        result = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ClaudeParseError(f"Claude returned non-JSON for answer scoring: {stripped[:300]}") from exc

    required_keys = {
        "score_ambiguity",
        "score_scope_influence",
        "score_execution",
        "score_communication",
        "score_impact",
        "star_detected",
    }
    if not required_keys.issubset(result.keys()):
        raise ClaudeParseError(f"Missing required keys in scoring response: {stripped[:300]}")

    # Clamp scores to [1, 5] range and compute total_score (0-100)
    dims = ["score_ambiguity", "score_scope_influence", "score_execution", "score_communication", "score_impact"]
    for dim in dims:
        if result.get(dim) is not None:
            result[dim] = max(1, min(5, int(result[dim])))

    valid_dims = [result[d] for d in dims if result.get(d) is not None]
    result["total_score"] = round(sum(valid_dims) / len(valid_dims) / 5 * 100, 1) if valid_dims else None

    return result


async def generate_session_summary(
    persona: str,
    questions_with_answers: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Generate an executive summary for a completed session.

    Args:
        persona: One of "alex", "jordan", "morgan".
        questions_with_answers: List of dicts each containing:
            {question_text, answer_text, scores (dict), feedback_text}.

    Returns:
        Dict with: strengths (list), improvements (list), predicted_readiness_msg.
    """
    persona_desc = _PERSONA_DESCRIPTIONS.get(persona, _PERSONA_DESCRIPTIONS["jordan"])
    system = _SUMMARY_SYSTEM

    user_message = (
        f"Interviewer persona: {persona_desc}\n\n"
        f"Session Q&A with scores:\n{json.dumps(questions_with_answers, indent=2)}"
    )

    client = _get_client()
    try:
        message = await client.messages.create(
            model=_MODEL,
            max_tokens=1000,
            temperature=_TEMPERATURE,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
        raw = message.content[0].text
    except anthropic.APIError as exc:
        raise ClaudeAPIError(f"Anthropic API error during session summary: {exc}") from exc

    stripped = _strip_code_fences(raw)
    try:
        result = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ClaudeParseError(f"Claude returned non-JSON for session summary: {stripped[:300]}") from exc

    required_keys = {"strengths", "improvements", "predicted_readiness_msg"}
    if not required_keys.issubset(result.keys()):
        raise ClaudeParseError(f"Missing required keys in summary response: {stripped[:300]}")

    return result
