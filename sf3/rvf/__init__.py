"""sf3.rvf — Residual Valid Fragment extractor (plan §6 Sprint 5)."""

from sf3.rvf.contrastive import scan_contrastive
from sf3.rvf.extractor import extract_rvf, extract_rvf_async
from sf3.rvf.metaphor import scan_metaphor
from sf3.rvf.structural import scan_structural

__all__ = [
    "extract_rvf",
    "extract_rvf_async",
    "scan_structural",
    "scan_contrastive",
    "scan_metaphor",
]
