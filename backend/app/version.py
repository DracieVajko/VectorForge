"""The one place that states the application version in the Python code.

``backend/tests/test_versions.py`` checks that every other manifest
(``pyproject.toml``, ``package.json``, ``tauri.conf.json``, ``Cargo.toml``)
says the same.
"""

__version__ = "0.2.0"
