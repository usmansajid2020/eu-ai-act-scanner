"""Sample system: spam filter for a shared inbox.

Scan target for eu-ai-act-scanner demos; not a runnable service.
"""

import logging

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import make_pipeline

logger = logging.getLogger(__name__)


def train(messages: list[str], labels: list[int]):
    model = make_pipeline(TfidfVectorizer(), MultinomialNB())
    model.fit(messages, labels)
    # Held-out accuracy is checked before each model update ships.
    logger.info("trained spam model on %d messages", len(messages))
    return model
