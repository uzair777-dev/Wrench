"""Regression tests for RefName hashability (audit F-01) and package version (F-02)."""

import tomllib
from pathlib import Path

import wrench
from wrench.core.models import RefName


def test_refname_is_hashable():
    name = RefName("local:main")
    assert isinstance(hash(name), int)


def test_refname_usable_in_set_and_dict():
    a = RefName("local:main")
    b = RefName("local:main")
    assert len({a, b}) == 1
    assert {a: 1}[b] == 1


def test_refname_hash_matches_plain_str_for_exact_match():
    assert hash(RefName("tag:v1.0")) == hash("tag:v1.0")
    assert {RefName("tag:v1.0")} == {"tag:v1.0"}


def test_refname_prefixed_equality_still_works():
    assert RefName("local:main") == "main"
    assert RefName("main") == "local:main"
    assert RefName("local:main") != "dev"


def test_package_version_matches_pyproject():
    pyproject = Path(__file__).resolve().parents[3] / "pyproject.toml"
    expected = tomllib.loads(pyproject.read_text())["project"]["version"]
    assert wrench.__version__ == expected
