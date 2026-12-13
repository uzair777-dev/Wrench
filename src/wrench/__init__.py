"""Wrench — a native Linux desktop Git client."""

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _pkg_version

try:
    __version__ = _pkg_version("wrench")
except PackageNotFoundError:  # source tree without an installed distribution
    __version__ = "0.0.0+unknown"
