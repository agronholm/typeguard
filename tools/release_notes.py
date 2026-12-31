"""Validate the release artifacts and extract the current Towncrier entry."""

from __future__ import annotations

import os
import re
from pathlib import Path

from packaging.utils import parse_sdist_filename, parse_wheel_filename
from packaging.version import Version


def release_notes(news: str, tag: str) -> str:
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc|\.post)[0-9]+)?", tag):
        raise ValueError(f"Unexpected release tag {tag!r}")

    _, marker, history = news.partition(".. towncrier release notes start")
    if not marker:
        raise ValueError("Missing Towncrier marker")

    # Only the newest entry may be released. Section headings within an
    # entry use dashes, while version headings use equals signs.
    headings = re.finditer(r"^([^\n]+)\n={3,}$", history, flags=re.MULTILINE)
    first = next(headings, None)
    if not first or first[1] != tag:
        raise ValueError(f"The latest changelog entry does not match {tag}")

    following = next(headings, None)
    body = history[first.end() : following.start() if following else None].strip()
    if not body:
        raise ValueError("Empty changelog entry")

    # Double backticks and underlined headings also work in Markdown.
    return re.sub(
        r":pep:`([0-9]+)`",
        lambda m: f"[PEP {m[1]}](https://peps.python.org/pep-{int(m[1]):04d}/)",
        body,
    )


def main() -> None:
    tag = os.environ["GITHUB_REF_NAME"]
    body = release_notes(Path("NEWS.rst").read_text(encoding="utf-8"), tag)
    version = Version(tag)
    dist = Path("dist")
    (wheel,) = dist.glob("*.whl")
    (sdist,) = dist.glob("*.tar.gz")
    expected = ("typeguard", version)
    if (
        parse_wheel_filename(wheel.name)[:2] != expected
        or parse_sdist_filename(sdist.name) != expected
        or set(dist.iterdir()) != {wheel, sdist}
    ):
        raise ValueError("Unexpected package name, version or files in dist")

    Path("release-notes.md").write_text(body + "\n", encoding="utf-8")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"prerelease={str(version.is_prerelease).lower()}", file=output)


if __name__ == "__main__":
    main()
