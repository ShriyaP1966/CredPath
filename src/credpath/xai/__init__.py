"""CredPath XAI & evaluation pipeline (Member 3): SHAP, LIME, reliability, fairness, E1-E5."""

from credpath.xai.explain import ExplanationInputError, explain_applicant
from credpath.xai.lime_explain import SurrogateError, local_surrogate_weights
from credpath.xai.reliability import (
    ReliabilityBreakdown,
    assess_reliability,
    average_attributions,
    top_k_overlap,
)
from credpath.xai.shap_explain import occlusion_attributions, shap_attributions

__all__ = [
    "ExplanationInputError",
    "ReliabilityBreakdown",
    "SurrogateError",
    "assess_reliability",
    "average_attributions",
    "explain_applicant",
    "local_surrogate_weights",
    "occlusion_attributions",
    "shap_attributions",
    "top_k_overlap",
]
