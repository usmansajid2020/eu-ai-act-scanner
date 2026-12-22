"""Transparent, rule-based EU AI Act risk classification.

Each rule names a tier, cites the part of Regulation (EU) 2024/1689 it is
modelled on, and lists the phrases that trigger it. A rule fires only when
one of its phrases appears in a scanned file, and every finding cites the
file, line, and matched phrase so a reviewer can check it. The overall
tier is the highest tier among fired rules; if no rule fires the tier is
``minimal``.

Keyword evidence is a first pass, not a legal determination: phrases can
appear in comments, documentation, or negations, and a system can be
high-risk without using any of these words. See the README limitations.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .signals import Inventory

TIERS = ("minimal", "limited", "high", "unacceptable")
TIER_RANK = {tier: rank for rank, tier in enumerate(TIERS)}


@dataclass(frozen=True)
class Rule:
    id: str
    tier: str
    title: str
    reference: str
    explanation: str
    phrases: tuple[str, ...]


@dataclass(frozen=True)
class Finding:
    rule_id: str
    tier: str
    title: str
    reference: str
    explanation: str
    matched_phrase: str
    file: str
    line: int
    evidence: str

    def to_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "tier": self.tier,
            "title": self.title,
            "reference": self.reference,
            "explanation": self.explanation,
            "matched_phrase": self.matched_phrase,
            "file": self.file,
            "line": self.line,
            "evidence": self.evidence,
        }


@dataclass
class Classification:
    tier: str
    findings: list[Finding] = field(default_factory=list)
    rationale: str = ""

    def to_dict(self) -> dict:
        return {
            "tier": self.tier,
            "rationale": self.rationale,
            "findings": [f.to_dict() for f in self.findings],
        }


RULES: tuple[Rule, ...] = (
    # --- Unacceptable risk: prohibited practices (Article 5) ---
    Rule(
        "prohibited-social-scoring", "unacceptable", "Social scoring",
        "Article 5(1)(c)",
        "Evaluating or classifying people based on social behaviour or "
        "personal characteristics, leading to detrimental treatment, is a "
        "prohibited practice.",
        ("social scoring", "social score", "citizen score"),
    ),
    Rule(
        "prohibited-manipulation", "unacceptable",
        "Subliminal or manipulative techniques",
        "Article 5(1)(a)-(b)",
        "Subliminal techniques or exploitation of vulnerabilities (age, "
        "disability, socio-economic situation) that distort behaviour are "
        "prohibited.",
        ("subliminal", "manipulative technique", "exploit vulnerabilities",
         "exploiting vulnerabilities"),
    ),
    Rule(
        "prohibited-emotion-inference-work-education", "unacceptable",
        "Emotion inference in workplace or education",
        "Article 5(1)(f)",
        "Inferring emotions of workers or students is prohibited, subject "
        "to narrow medical/safety exceptions.",
        ("emotion inference in the workplace", "emotion recognition at work",
         "employee emotion", "worker emotion", "student emotion",
         "emotion detection for employees"),
    ),
    Rule(
        "prohibited-remote-biometric-public", "unacceptable",
        "Real-time remote biometric identification in public",
        "Article 5(1)(h)",
        "Real-time remote biometric identification in publicly accessible "
        "spaces for law enforcement is prohibited, subject to narrow "
        "exceptions.",
        ("real-time remote biometric", "realtime remote biometric",
         "live facial recognition in public",
         "remote biometric identification in public"),
    ),
    Rule(
        "prohibited-predictive-policing-profiling", "unacceptable",
        "Predictive policing based solely on profiling",
        "Article 5(1)(d)",
        "Assessing the risk of a person committing a criminal offence "
        "based solely on profiling or personality traits is prohibited.",
        ("predictive policing", "crime prediction per person",
         "offending risk score"),
    ),
    Rule(
        "prohibited-facial-scraping", "unacceptable",
        "Untargeted scraping of facial images",
        "Article 5(1)(e)",
        "Creating facial-recognition databases by untargeted scraping of "
        "facial images is prohibited.",
        ("scraping facial images", "scrape faces", "facial image scraping"),
    ),
    # --- High risk: Annex III use cases ---
    Rule(
        "high-employment", "high", "Employment and worker management",
        "Annex III, point 4",
        "Systems used for recruitment, candidate screening, task "
        "allocation, or monitoring/evaluating workers are high-risk.",
        ("candidate screening", "cv screening", "resume screening",
         "hiring", "recruitment", "applicant ranking", "rank candidates",
         "worker monitoring", "employee monitoring",
         "performance evaluation of employees"),
    ),
    Rule(
        "high-credit-insurance", "high",
        "Creditworthiness and insurance risk pricing",
        "Annex III, point 5(b)-(c)",
        "Evaluating creditworthiness / credit scoring and risk assessment "
        "and pricing in life and health insurance are high-risk.",
        ("credit scoring", "creditworthiness", "credit score",
         "loan approval", "insurance pricing", "insurance risk assessment"),
    ),
    Rule(
        "high-essential-services", "high",
        "Access to essential services and benefits",
        "Annex III, point 5(a)",
        "Evaluating eligibility for public assistance benefits or "
        "essential services is high-risk.",
        ("benefits eligibility", "eligibility for public assistance",
         "essential services eligibility", "welfare eligibility"),
    ),
    Rule(
        "high-education", "high", "Education and vocational training",
        "Annex III, point 3",
        "Determining admission, assigning students, evaluating learning "
        "outcomes, or monitoring exams is high-risk.",
        ("admissions decision", "student admission", "exam proctoring",
         "proctoring", "grading students", "evaluate learning outcomes"),
    ),
    Rule(
        "high-biometrics", "high", "Biometric identification/categorisation",
        "Annex III, point 1",
        "Remote biometric identification and biometric categorisation "
        "systems are high-risk (and some uses are prohibited).",
        ("biometric identification", "face recognition",
         "facial recognition", "biometric categorisation",
         "biometric categorization", "voice identification"),
    ),
    Rule(
        "high-law-enforcement", "high", "Law enforcement",
        "Annex III, point 6",
        "Systems used by or for law enforcement, e.g. risk assessment of "
        "victims/offenders or evidence evaluation, are high-risk.",
        ("law enforcement", "police risk assessment",
         "evidence evaluation", "suspect identification"),
    ),
    Rule(
        "high-migration-border", "high", "Migration, asylum, and border control",
        "Annex III, point 7",
        "Systems used in migration, asylum, visa, or border-control "
        "decisions are high-risk.",
        ("visa application assessment", "asylum application",
         "border control", "migration risk assessment"),
    ),
    Rule(
        "high-justice-democracy", "high", "Justice and democratic processes",
        "Annex III, point 8",
        "Systems assisting judicial authorities or influencing elections "
        "are high-risk.",
        ("judicial decision", "court sentencing", "election influence",
         "voter targeting"),
    ),
    Rule(
        "high-critical-infrastructure", "high",
        "Critical infrastructure safety component",
        "Annex III, point 2",
        "Safety components in the management/operation of critical "
        "infrastructure (transport, water, gas, electricity) are "
        "high-risk.",
        ("critical infrastructure", "power grid control",
         "water supply control", "traffic management safety"),
    ),
    Rule(
        "high-medical-device", "high", "Medical / safety-regulated product",
        "Article 6(1) and Annex I",
        "AI that is a product, or safety component of a product, covered "
        "by EU harmonisation legislation such as medical devices is "
        "high-risk.",
        ("medical device", "diagnostic device", "patient diagnosis",
         "clinical decision support"),
    ),
    # --- Limited risk: transparency obligations (Article 50) ---
    Rule(
        "limited-chatbot", "limited", "Conversational system (chatbot)",
        "Article 50(1)",
        "Systems intended to interact directly with people must disclose "
        "that the person is interacting with an AI system, unless obvious.",
        ("chatbot", "conversational agent", "virtual assistant",
         "customer support bot"),
    ),
    Rule(
        "limited-synthetic-content", "limited",
        "Synthetic / generated content",
        "Article 50(2) and 50(4)",
        "Generated or manipulated audio, image, video, or text content "
        "(including deepfakes) carries marking/disclosure obligations.",
        ("deepfake", "synthetic content", "generated images",
         "text generation", "content generation", "image generation"),
    ),
    Rule(
        "limited-emotion-recognition", "limited", "Emotion recognition",
        "Article 50(3)",
        "Emotion-recognition systems must inform the people exposed to "
        "them (workplace/education use is prohibited; see Article 5).",
        ("emotion recognition", "emotion detection", "sentiment of callers"),
    ),
)


def _phrase_pattern(phrase: str) -> re.Pattern:
    escaped = re.escape(phrase).replace(r"\ ", r"[\s_-]+")
    return re.compile(r"(?<![\w-])" + escaped + r"(?![\w-])", re.IGNORECASE)


_COMPILED: tuple[tuple[Rule, tuple[tuple[str, re.Pattern], ...]], ...] = tuple(
    (rule, tuple((p, _phrase_pattern(p)) for p in rule.phrases))
    for rule in RULES
)


def classify(inventory: Inventory) -> Classification:
    """Apply every rule to the scanned documents; highest tier wins.

    One finding is recorded per rule per file (first matching line), so
    repeated mentions do not flood the report.
    """
    findings: list[Finding] = []
    for rule, phrases in _COMPILED:
        for document in inventory.documents:
            match: Finding | None = None
            for number, line in enumerate(document.lines, start=1):
                for phrase, pattern in phrases:
                    if pattern.search(line):
                        evidence = " ".join(line.strip().split())
                        if len(evidence) > 160:
                            evidence = evidence[:159].rstrip() + "…"
                        match = Finding(
                            rule_id=rule.id, tier=rule.tier,
                            title=rule.title, reference=rule.reference,
                            explanation=rule.explanation,
                            matched_phrase=phrase, file=document.file,
                            line=number, evidence=evidence,
                        )
                        break
                if match:
                    break
            if match:
                findings.append(match)

    findings.sort(key=lambda f: (-TIER_RANK[f.tier], f.rule_id, f.file))
    if not findings:
        has_ai = bool(
            inventory.signals_in("provider")
            or inventory.signals_in("dependency")
        )
        rationale = (
            "No rule matched. AI provider/dependency signals were found, "
            "but no prohibited, Annex III, or Article 50 use-case phrase "
            "appears in the scanned files, so the tier is minimal. "
            "Confirm the actual use case before relying on this."
            if has_ai else
            "No rule matched and no AI provider or dependency signal was "
            "found in the scanned files, so the tier is minimal. This "
            "may mean there is no AI system here, or that it is described "
            "in terms the rules do not cover."
        )
        return Classification(tier="minimal", findings=[], rationale=rationale)

    tier = max((f.tier for f in findings), key=lambda t: TIER_RANK[t])
    top = [f for f in findings if f.tier == tier]
    titles = ", ".join(sorted({f.title for f in top}))
    rationale = (
        f"Highest matching tier is {tier}: {titles}. "
        f"{len(findings)} rule match(es) in total; each finding below "
        "cites the file, line, and phrase that triggered it."
    )
    return Classification(tier=tier, findings=findings, rationale=rationale)
