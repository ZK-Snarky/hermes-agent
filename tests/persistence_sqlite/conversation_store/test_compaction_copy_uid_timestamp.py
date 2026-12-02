"""A compaction copy keeps its own message's time, matched by ``message_uid`` before content.

The gateway's replay history keeps each row's ``message_uid`` but drops the timestamp of every
non-user row, so the store's timestamp carry has to find the original. It matched by content alone:
a copy whose text changed (a pruned tool result, a repaired turn) matched nothing and was stamped with
the compaction time, and a copy whose text an earlier message shares took that message's time.
"""

from __future__ import annotations

import pytest

from persistence.sqlite.conversation._store.compression import publish_compression_child
from persistence.sqlite.conversation._store.messages import (
    append_message,
    archive_and_compact,
    get_messages_as_conversation,
)
from persistence.sqlite.conversation._store.sessions import create_session

ROWS = (("user", "run it", 1000.0), ("assistant", "on it", 1010.0),
        ("user", "and again", 1020.0), ("assistant", "on it", 1030.0))


@pytest.fixture
def db(backend, scope_a):
    holder = backend.open(scope_a).holder()
    create_session(holder, "s", source="test")
    for role, text, ts in ROWS:
        append_message(holder, "s", role=role, content=text, timestamp=ts)
    return holder


def _replayed(db):
    """The transcript in the gateway replay's shape: every row keeps its uid, non-user rows lose their time."""
    copies = get_messages_as_conversation(db, "s")
    for copy in copies:
        if copy["role"] != "user":
            copy.pop("timestamp")
    return copies


def _publish_child(db, messages):
    publish_compression_child(db, parent_session_id="s", child_session_id="child", source="test",
                              messages=messages, require_compression_lease=False)


def test_a_rewritten_copy_keeps_its_original_time(db):
    copies = _replayed(db)
    copies[3]["content"] = "on it [trimmed]"
    _publish_child(db, [{"role": "assistant", "content": "SUMMARY"}, *copies[2:]])
    assert copies[3]["timestamp"] == 1030.0


def test_a_copy_sharing_an_earlier_message_text_keeps_its_own_time(db):
    copies = _replayed(db)
    _publish_child(db, [{"role": "assistant", "content": "SUMMARY"}, *copies[2:]])
    assert copies[3]["timestamp"] == 1030.0


def test_in_place_compaction_copy_keeps_its_time(db):
    copies = _replayed(db)
    copies[3]["content"] = "on it [trimmed]"
    archive_and_compact(db, "s", [{"role": "assistant", "content": "SUMMARY"}, *copies[2:]], tail_count=2)
    assert copies[3]["timestamp"] == 1030.0
