import json
import pathlib
import sys
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "contracts"))
import covenant_watch as cw


def test_normalize_ws():
    assert cw._normalize_ws("  Reserve   Ratio\n 105% ") == "reserve ratio 105%"


def test_extract_relevant_slice_short():
    text = "Quarterly Reserve Attestation: Reserve ratio is 108.4% above floor."
    sliced, digest = cw._extract_relevant_slice(text, ["reserve"])
    assert sliced == text
    assert len(digest) == 64


def test_extract_relevant_slice_long_matches_keyword():
    header = "A" * 1600 + "\n"
    filler = ("Irrelevant filler line.\n") * 200
    target = "COVENANT COV-01 BREACH: Reserve ratio dropped to 82.0% below 100% floor.\n"
    body = header + filler + target + filler
    sliced, digest = cw._extract_relevant_slice(body, ["COV-01", "reserve"])
    assert "COV-01 BREACH" in sliced
    assert len(sliced) <= cw.MAX_SLICE_CHARS
    assert len(digest) == 64


def test_parse_llm_json_fenced():
    raw = '```json\n{"verdict": "TECHNICAL_BREACH", "quote": "Reserve ratio dropped"}\n```'
    parsed = cw._parse_llm_json(raw)
    assert parsed["verdict"] == "TECHNICAL_BREACH"
    assert parsed["quote"] == "Reserve ratio dropped"


def test_validate_url_rules():
    assert cw._validate_url("https://example.com/filing.txt") == "https://example.com/filing.txt"
    with pytest.raises(Exception):
        cw._validate_url("ftp://example.com/bad")
    with pytest.raises(Exception):
        cw._validate_url("https://example.com/" + "a" * 520)


def test_constants_consistency():
    assert cw.TECHNICAL_PENALTY_BPS == 500
    assert cw.MATERIAL_RECOVERY_BPS == 10000
    assert set(cw.VALID_VERDICTS) == {
        "COMPLIANT",
        "TECHNICAL_BREACH",
        "MATERIAL_DEFAULT",
        "UNVERIFIABLE_SOURCE",
    }
