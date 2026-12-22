"""Description about module/entry point init"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("convert")
except PackageNotFoundError:  # running from a source checkout that is not installed
    __version__ = "0.0.0"

__all__ = ["__version__"]
