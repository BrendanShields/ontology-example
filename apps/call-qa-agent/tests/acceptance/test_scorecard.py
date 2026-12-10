"""Acceptance tests for loading a Scorecard: REQ-0011."""

from __future__ import annotations

import itertools

import pytest
import yaml
from call_qa_agent.cli import Unreadable, load_call, load_scorecard

NAMES = ("c0", "c1", "c2")


def test_scorecard_is_loaded_exactly_when_every_criterion_id_is_its_own(tmp_path):
    """REQ-0011, for every Scorecard of one to three Criteria named from three names."""
    path = tmp_path / "scorecard.yaml"
    for count in range(1, len(NAMES) + 1):
        for names in itertools.product(NAMES, repeat=count):
            criteria = [
                {"criterion_id": name, "statement": "A thing.", "weight": 1} for name in names
            ]
            path.write_text(
                yaml.safe_dump(
                    {"scorecard_id": "example-v1", "pass_mark": 50, "criteria": criteria}
                ),
                encoding="utf-8",
            )
            try:
                loaded = [criterion.criterion_id for criterion in load_scorecard(path).criteria]
            except ValueError:
                loaded = None
            want = list(names) if len(set(names)) == len(names) else None
            assert loaded == want, f"criterion_ids {names}"


def test_call_with_duplicate_utterance_sequences_is_rejected_without_quoting_text(tmp_path):
    secret = "zqx-secret-utterance-9981"
    path = tmp_path / "call.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "call_id": "CALL-0001",
                "representative": "REP-0001",
                "utterances": [
                    {"sequence": 1, "speaker": "CUSTOMER", "text": secret},
                    {"sequence": 1, "speaker": "REPRESENTATIVE", "text": secret},
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(Unreadable) as raised:
        load_call(path)
    assert "sequence 1" in str(raised.value) and secret not in str(raised.value)
