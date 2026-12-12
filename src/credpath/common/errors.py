"""Typed exceptions shared across CredPath. Errors carry clear, key-free developer messages."""

from __future__ import annotations


class CredPathError(Exception):
    """Base class for every error CredPath raises on purpose."""


class ContributionsNotSupportedError(CredPathError):
    """Raised when ``Predictor.contributions`` is called on a model that does not provide it."""


class PredictorOutputError(CredPathError):
    """Raised when a Predictor returns something that violates the Predictor contract."""


class ConfigError(CredPathError):
    """A configuration or schema file could not be read, parsed or validated."""


class SchemaError(ConfigError):
    """A feature schema is invalid. ``problems`` lists every problem found, not just the first."""

    def __init__(self, problems: list[str]) -> None:
        self.problems: tuple[str, ...] = tuple(problems)
        super().__init__("invalid feature schema:\n" + "\n".join(f"  - {p}" for p in problems))


class FormulaError(CredPathError):
    """A derived-feature formula was rejected before it could run (unsafe or malformed)."""


class FormulaEvaluationError(CredPathError):
    """A valid formula failed on concrete data (missing input, division by zero, overflow)."""


class RecourseInputError(CredPathError):
    """The applicant, background data or schema given to recourse is unusable."""


class ApplicantNotRejectedError(CredPathError):
    """Recourse was requested for an applicant the model already approves."""


class BaselineDependencyError(CredPathError):
    """An optional benchmark dependency (the ``bench`` extra, for example dice-ml) is missing."""
