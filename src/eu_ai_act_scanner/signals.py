"""Inventory AI signals in a project directory.

The scanner reads text files only and records, for every match, the
relative file path, the 1-based line number, and a truncated evidence
snippet. It detects four families of signals:

- ``provider``   -- model / provider usage in code and config
- ``dependency`` -- known AI libraries in dependency manifests
- ``data``       -- data-handling keywords (personal, biometric, ...)
- ``safeguard``  -- human oversight, logging, transparency, and similar

It also parses a small use-case config (``ai-system.yaml`` / ``.yml`` /
``.json``) when present. The YAML support is a deliberately small
``key: value`` subset; use JSON for nested structures.
"""

from __future__ import annotations

import fnmatch
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SKIP_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", "node_modules", ".venv", "venv",
    "dist", "build", ".tox", ".mypy_cache", ".pytest_cache",
}
TEXT_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".go", ".rb", ".php",
    ".cs", ".yaml", ".yml", ".toml", ".json", ".md", ".txt", ".cfg",
    ".ini", ".sh",
}
TEXT_NAMES = {"requirements.txt", "Pipfile", "Dockerfile", ".env.example"}
MAX_FILE_BYTES = 1_000_000
MAX_EVIDENCE_CHARS = 160

# (signal name, regex) per category. Patterns are case-insensitive.
PROVIDER_PATTERNS: list[tuple[str, str]] = [
    ("openai", r"\bopenai\b|\bgpt-[0-9]"),
    ("anthropic", r"\banthropic\b|\bclaude[- ]?(?:opus|sonnet|haiku|[0-9])"),
    ("google-generative-ai", r"google\.generativeai|generativeai|vertex[\s_-]?ai|\bgemini[- ][0-9]"),
    ("azure-openai", r"azure[\s_-]?openai|AzureOpenAI"),
    ("aws-bedrock", r"\bbedrock\b"),
    ("huggingface", r"hugging[\s_-]?face|from transformers import|import transformers"),
    ("langchain", r"\blangchain\b"),
    ("llama-index", r"llama[\s_-]?index|llama_index"),
    ("ollama", r"\bollama\b"),
    ("cohere", r"\bcohere\b"),
    ("mistral", r"\bmistral\b"),
    ("scikit-learn", r"scikit[\s_-]?learn|\bsklearn\b"),
    ("tensorflow", r"\btensorflow\b|import tensorflow"),
    ("pytorch", r"\bpytorch\b|import torch\b"),
    ("xgboost", r"\bxgboost\b"),
    ("spacy", r"\bspacy\b"),
    ("model-api-call", r"chat\.completions\.create|messages\.create|generate_content|invoke_model"),
]

DEPENDENCY_NAMES = [
    "openai", "anthropic", "langchain", "llama-index", "transformers",
    "torch", "tensorflow", "scikit-learn", "xgboost", "lightgbm", "spacy",
    "cohere", "mistralai", "ollama", "sentence-transformers", "chromadb",
    "pinecone", "weaviate", "faiss", "google-generativeai",
    "azure-ai-openai", "boto3",
]
DEPENDENCY_FILES = {
    "requirements.txt", "requirements-dev.txt", "pyproject.toml",
    "package.json", "Pipfile", "setup.py", "setup.cfg",
}

DATA_PATTERNS: list[tuple[str, str]] = [
    ("personal-data", r"personal[\s_-]?data|personally identifiable|\bpii\b"),
    ("email-address", r"email[\s_-]?address|\bemail\b"),
    ("biometric-data", r"biometric|face[\s_-]?recognition|facial[\s_-]?recognition|fingerprint|voiceprint"),
    ("health-data", r"health[\s_-]?data|medical[\s_-]?record|diagnosis|patient"),
    ("location-data", r"geolocation|gps[\s_-]?location|location[\s_-]?data"),
    ("financial-data", r"credit[\s_-]?score|bank[\s_-]?account|income|salary"),
    ("children-data", r"\bchildren\b|\bminors\b|under[\s_-]?1[368]"),
    ("employee-data", r"employee|candidate|applicant|\bcv\b|resume"),
    ("behavioural-data", r"behaviou?ral[\s_-]?data|browsing[\s_-]?history|keystroke"),
]

SAFEGUARD_PATTERNS: list[tuple[str, str]] = [
    ("human-oversight", r"human[\s_-]?(?:review|oversight|in[\s_-]?the[\s_-]?loop)|manual[\s_-]?review|reviewer"),
    ("override-appeal", r"\boverride\b|\bappeal\b|contest[\s_-]?the[\s_-]?decision"),
    ("logging", r"audit[\s_-]?log|import logging|logging\.|log[\s_-]?retention|event[\s_-]?log"),
    ("transparency-disclosure", r"you are (?:chatting|talking|interacting) with an? ai|ai[\s_-]?assistant|disclos(?:e|ure)|transparency[\s_-]?notice"),
    ("consent", r"\bconsent\b"),
    ("data-retention", r"retention[\s_-]?(?:policy|period)|delete[\s_-]?after|data[\s_-]?retention"),
    ("data-minimisation", r"data[\s_-]?minimi[sz]ation|only collect|anonymi[sz]"),
    ("access-control", r"access[\s_-]?control|role[\s_-]?based|encrypt"),
    ("evaluation-testing", r"accuracy|evaluation|test[\s_-]?set|bias[\s_-]?test|fairness"),
    ("risk-management", r"risk[\s_-]?management|risk[\s_-]?assessment"),
    ("technical-documentation", r"technical[\s_-]?documentation|model[\s_-]?card|system[\s_-]?card"),
    ("incident-reporting", r"incident[\s_-]?(?:reporting|response)|serious[\s_-]?incident"),
]

CONFIG_NAMES = ("ai-system.yaml", "ai-system.yml", "ai-system.json")


@dataclass(frozen=True)
class Signal:
    category: str
    name: str
    file: str
    line: int
    evidence: str

    def to_dict(self) -> dict:
        return {
            "category": self.category,
            "name": self.name,
            "file": self.file,
            "line": self.line,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class Document:
    """One scanned text file, retained so rules can cite lines."""

    file: str
    lines: tuple[str, ...]


@dataclass
class Inventory:
    root: str
    files_scanned: int
    excluded_patterns: tuple[str, ...] = ()
    files_excluded: int = 0
    signals: list[Signal] = field(default_factory=list)
    config: dict = field(default_factory=dict)
    documents: list[Document] = field(default_factory=list)

    def signals_in(self, category: str) -> list[Signal]:
        return [s for s in self.signals if s.category == category]

    def has_safeguard(self, name: str) -> bool:
        return any(
            s.category == "safeguard" and s.name == name for s in self.signals
        )

    def counts_by_category(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for signal in self.signals:
            counts[signal.category] = counts.get(signal.category, 0) + 1
        return counts

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "files_scanned": self.files_scanned,
            "excluded_patterns": list(self.excluded_patterns),
            "files_excluded": self.files_excluded,
            "config": self.config,
            "signal_counts": self.counts_by_category(),
            "signals": [s.to_dict() for s in self.signals],
        }


def _evidence(line: str) -> str:
    text = " ".join(line.strip().split())
    if len(text) > MAX_EVIDENCE_CHARS:
        text = text[: MAX_EVIDENCE_CHARS - 1].rstrip() + "…"
    return text


def _iter_text_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() in TEXT_SUFFIXES or path.name in TEXT_NAMES:
            yield path


def normalise_exclude_patterns(patterns) -> tuple[str, ...]:
    """Validate and normalise user-supplied exclude patterns.

    Patterns are matched against the POSIX-style path relative to the
    scanned root (see :func:`is_excluded`). A leading ``./`` and a
    trailing ``/`` are stripped, so ``docs/`` and ``./docs`` both mean
    the ``docs`` directory. Empty patterns are rejected rather than
    silently ignored, since a typo there would widen the scan.
    """
    normalised = []
    for pattern in patterns or ():
        cleaned = pattern.strip()
        if cleaned.startswith("./"):
            cleaned = cleaned[2:]
        cleaned = cleaned.rstrip("/")
        if not cleaned:
            raise ValueError(
                f"invalid exclude pattern: {pattern!r} "
                "(pattern must not be empty)"
            )
        if cleaned not in normalised:
            normalised.append(cleaned)
    return tuple(normalised)


def is_excluded(relative_path: str, patterns: tuple[str, ...]) -> bool:
    """Return True if *relative_path* matches any exclude pattern.

    Matching uses :mod:`fnmatch` against the relative path, each of its
    parent directories, and the file name, so ``docs``, ``docs/*``,
    ``*.md``, and ``test_*.py`` all behave as users expect. Note that
    ``*`` also matches ``/``, so ``docs/*`` covers nested files too.
    """
    parts = relative_path.split("/")
    candidates = [relative_path, parts[-1]]
    candidates += ["/".join(parts[:i]) for i in range(1, len(parts))]
    return any(
        fnmatch.fnmatchcase(candidate, pattern)
        for pattern in patterns
        for candidate in candidates
    )


def parse_config(root: Path, exclude: tuple[str, ...] = ()) -> dict:
    """Parse ai-system.json, or a flat ``key: value`` ai-system.yaml.

    A config file matched by an exclude pattern is skipped, so an
    excluded ``ai-system.yaml`` cannot still drive the classification.
    """
    for name in CONFIG_NAMES:
        if is_excluded(name, exclude):
            continue
        path = root / name
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        if name.endswith(".json"):
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                return {}
            return data if isinstance(data, dict) else {}
        config: dict[str, str] = {}
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            key, _, value = line.partition(":")
            config[key.strip()] = value.strip().strip("\"'")
        return config
    return {}


def scan_directory(
    root: str | Path, exclude=()
) -> Inventory:
    """Walk *root* and inventory AI signals with file/line evidence.

    *exclude* is an iterable of glob patterns (see
    :func:`is_excluded`); matching files are not scanned, and the
    patterns plus the number of files they removed are recorded on
    the inventory so reports can state what was left out.
    """
    root_path = Path(root)
    if not root_path.is_dir():
        raise NotADirectoryError(f"not a directory: {root}")
    patterns = normalise_exclude_patterns(exclude)

    compiled = [
        (category, name, re.compile(pattern, re.IGNORECASE))
        for category, patterns in (
            ("provider", PROVIDER_PATTERNS),
            ("data", DATA_PATTERNS),
            ("safeguard", SAFEGUARD_PATTERNS),
        )
        for name, pattern in patterns
    ]
    dependency_res = [
        (name, re.compile(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])",
                          re.IGNORECASE))
        for name in DEPENDENCY_NAMES
    ]

    inventory = Inventory(
        root=str(root_path),
        files_scanned=0,
        excluded_patterns=patterns,
        config=parse_config(root_path, patterns),
    )
    for path in _iter_text_files(root_path):
        if patterns and is_excluded(
            path.relative_to(root_path).as_posix(), patterns
        ):
            inventory.files_excluded += 1
            continue
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = str(path.relative_to(root_path))
        lines = tuple(text.splitlines())
        inventory.files_scanned += 1
        inventory.documents.append(Document(file=rel, lines=lines))
        is_dependency_file = path.name in DEPENDENCY_FILES
        for number, line in enumerate(lines, start=1):
            for category, name, pattern in compiled:
                if pattern.search(line):
                    inventory.signals.append(
                        Signal(category, name, rel, number, _evidence(line))
                    )
            if is_dependency_file:
                for name, pattern in dependency_res:
                    if pattern.search(line):
                        inventory.signals.append(
                            Signal("dependency", name, rel, number,
                                   _evidence(line))
                        )
    return inventory
