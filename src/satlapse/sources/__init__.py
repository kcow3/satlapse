"""Imagery sources. Each one describes itself with SourceInfo; loading arrives with satellite support."""

from satlapse.sources.base import SourceInfo
from satlapse.sources.registry import SOURCES, get_source

__all__ = ["SOURCES", "SourceInfo", "get_source"]
