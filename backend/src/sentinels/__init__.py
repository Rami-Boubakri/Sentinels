"""Sentinels - multi-agent NPL risk orchestration platform."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("sentinels")
except PackageNotFoundError:  # pragma: no cover - editable / uninstalled source tree
    __version__ = "1.0.0"
