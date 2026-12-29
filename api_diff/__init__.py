"""Offline compatibility checks for OpenAPI 3 JSON contracts."""

from .compare import compare
from .spec import Document, SpecError, load

__all__ = ["Document", "SpecError", "compare", "load"]
