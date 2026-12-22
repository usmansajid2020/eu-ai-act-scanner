"""Sample system: FAQ chatbot over product documentation.

Scan target for eu-ai-act-scanner demos; not a runnable service.
"""

import logging

from openai import OpenAI

logger = logging.getLogger(__name__)
client = OpenAI()

GREETING = (
    "Hi! You are chatting with an AI assistant. "
    "Ask me anything about our products."
)


def answer(question: str, docs: str) -> str:
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": f"Answer using only:\n{docs}"},
            {"role": "user", "content": question},
        ],
    )
    logger.info("answered question (%d chars)", len(question))
    return response.choices[0].message.content
