"""The launch-naming rules loader (``config/launch_naming.yaml``)."""

from gtm_studio.adapters.launches.config import LaunchNamingError, load_launch_naming

__all__ = ["LaunchNamingError", "load_launch_naming"]
