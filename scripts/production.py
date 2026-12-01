"""Shared runtime policy for all video-production entry points.

Keep environment parsing and irreversible-side-effect gates in one place so
Daily, Mini Story, Evergreen and the YouTube publisher cannot drift apart.
"""

import os


_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})


def env_flag(name, default=False, environ=None):
    """Read a boolean environment flag consistently across all pipelines."""
    source = os.environ if environ is None else environ
    value = source.get(name)
    if value is None:
        return bool(default)
    return str(value).strip().lower() in _TRUE_VALUES


def is_test_mode(environ=None):
    """Return whether this process is running in non-publishing test mode."""
    return env_flag("TEST_MODE", default=False, environ=environ)


def youtube_upload_enabled(default=True, test_mode=None, environ=None):
    """Resolve upload permission; TEST_MODE always overrides every other flag."""
    testing = is_test_mode(environ=environ) if test_mode is None else bool(test_mode)
    if testing:
        return False
    return env_flag("ENABLE_YOUTUBE_UPLOAD", default=default, environ=environ)


def production_side_effects_allowed(test_mode=None, environ=None):
    """Whether persistent production state may be updated by this run."""
    testing = is_test_mode(environ=environ) if test_mode is None else bool(test_mode)
    return not testing
