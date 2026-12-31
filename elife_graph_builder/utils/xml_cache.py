"""Look up eLife XML files shared by the graph and analysis workflows."""

from pathlib import Path


def cached_xml(directory: Path, article_id: str) -> Path | None:
    """Prefer a supplied unversioned file, otherwise use the latest numeric version."""
    if not article_id.isascii() or not article_id.isdigit():
        return None
    direct = directory / f"elife-{article_id}.xml"
    if direct.is_file():
        return direct
    versions = (
        file
        for file in directory.glob(f"elife-{article_id}-v*.xml")
        if file.is_file() and file.stem.rsplit("-v", 1)[-1].isdecimal()
    )
    return max(versions, key=lambda file: int(file.stem.rsplit("-v", 1)[-1]), default=None)
