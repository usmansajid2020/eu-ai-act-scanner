"""Sample system: ranks job candidates from their CVs.

Scan target for eu-ai-act-scanner demos; not a runnable service.
"""

import logging

from openai import OpenAI

logger = logging.getLogger(__name__)
client = OpenAI()


def score_candidate(candidate: dict, job_description: str) -> dict:
    """Score one candidate against a job description."""
    prompt = (
        f"Job:\n{job_description}\n\n"
        f"Candidate CV:\n{candidate['cv_text']}\n\n"
        "Rate the fit from 0 to 100 and explain briefly."
    )
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
    )
    result = {
        "candidate_email": candidate["email"],
        "assessment": response.choices[0].message.content,
    }
    # Every assessment goes to a recruiter for human review before any
    # candidate is rejected.
    queue_for_human_review(result)
    logger.info("scored candidate %s", candidate["email"])
    return result


def queue_for_human_review(result: dict) -> None:
    """Placeholder for the recruiter review queue."""
    raise NotImplementedError
