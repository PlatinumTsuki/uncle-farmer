"""Version metadata shared by the app and its standalone recovery path."""

from . import __version__


def versions(agent: int | None = None) -> dict[str, str]:
    return {"Uncle Farmer": __version__ or "unknown", "Agent": str(agent) if agent else "unknown"}


def header(values: dict[str, str]) -> str:
    return "Versions: " + " | ".join(f"{name}={version}" for name, version in values.items()) + "\n"
