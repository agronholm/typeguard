import runpy
from pathlib import Path

import pytest
from tools.release_notes import main, release_notes

NEWS = """.. towncrier release notes start

v1.2.3
======

Features
--------

- Fixed ``check_type`` (PR by @contributor) (#17)
- Support for :pep:`646`

v1.2.2
======

- Older note (#12)
"""


def test_notes():
    body = release_notes(NEWS, "v1.2.3")
    assert "Features" in body
    assert "``check_type`` (PR by @contributor) (#17)" in body
    assert "[PEP 646](https://peps.python.org/pep-0646/)" in body
    assert "#12" not in body


@pytest.mark.parametrize("tag", ["1.2.3", "v1.2.2", "v2.0.0", "latest", "v1.2.3\n"])
def test_reject_other_releases(tag):
    with pytest.raises(ValueError):
        release_notes(NEWS, tag)


@pytest.mark.parametrize(
    "invalid",
    ["", "v1.2.3\n======", ".. towncrier release notes start\n\nv1.2.3\n======"],
)
def test_missing_or_empty_notes(invalid):
    with pytest.raises(ValueError):
        release_notes(invalid, "v1.2.3")


@pytest.mark.parametrize("suffix", ["", "a1", "b2", "rc1", ".post1"])
def test_validate_artifacts(tmp_path, monkeypatch, suffix):
    monkeypatch.chdir(tmp_path)
    version = f"1.2.3{suffix}"
    monkeypatch.setenv("GITHUB_REF_NAME", f"v{version}")
    monkeypatch.setenv("GITHUB_OUTPUT", "output")
    Path("NEWS.rst").write_text(NEWS.replace("v1.2.3", f"v{version}"), encoding="utf-8")
    dist = Path("dist")
    dist.mkdir()
    (dist / f"typeguard-{version}.tar.gz").touch()
    wheel = dist / "typeguard-0.1.0-py3-none-any.whl"
    wheel.touch()
    with pytest.raises(ValueError, match="Unexpected package"):
        main()
    assert not Path("release-notes.md").exists()
    assert not Path("output").exists()
    wheel.rename(dist / f"typeguard-{version}-py3-none-any.whl")
    script = Path(__file__).resolve().parents[1] / "tools" / "release_notes.py"
    runpy.run_path(str(script), run_name="__main__")
    assert "@contributor" in Path("release-notes.md").read_text(encoding="utf-8")
    prerelease = "true" if suffix in ("a1", "b2", "rc1") else "false"
    assert (
        Path("output").read_text(encoding="utf-8").strip() == f"prerelease={prerelease}"
    )


@pytest.mark.parametrize(
    "unexpected",
    [
        "different-name",
        "different-version",
        "extra-file",
        "duplicate-wheel",
        "missing-sdist",
    ],
)
def test_inconsistent_distribution(tmp_path, monkeypatch, unexpected):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_REF_NAME", "v1.2.3")
    monkeypatch.setenv("GITHUB_OUTPUT", "output")
    Path("NEWS.rst").write_text(NEWS, encoding="utf-8")
    dist = Path("dist")
    dist.mkdir()
    (dist / "typeguard-1.2.3-py3-none-any.whl").touch()
    if unexpected != "missing-sdist":
        name = "other" if unexpected == "different-name" else "typeguard"
        version = "1.2.4" if unexpected == "different-version" else "1.2.3"
        (dist / f"{name}-{version}.tar.gz").touch()
    if unexpected == "extra-file":
        (dist / "extra.txt").touch()
    if unexpected == "duplicate-wheel":
        (dist / "other-1.2.3-py3-none-any.whl").touch()

    with pytest.raises(ValueError):
        main()
    assert not Path("release-notes.md").exists()
    assert not Path("output").exists()


def test_reject_unprefixed_heading():
    with pytest.raises(ValueError, match="latest changelog entry"):
        release_notes(NEWS.replace("v1.2.3", "1.2.3"), "v1.2.3")


def test_reject_unprefixed_tag_before_publication(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_REF_NAME", "1.2.3")
    monkeypatch.setenv("GITHUB_OUTPUT", "output")
    Path("NEWS.rst").write_text(NEWS, encoding="utf-8")
    with pytest.raises(ValueError, match="Unexpected release tag"):
        main()
    assert not Path("output").exists()
    assert not Path("release-notes.md").exists()
