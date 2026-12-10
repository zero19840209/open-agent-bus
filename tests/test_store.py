import pytest

from open_agent_bus.store import JsonlBusStore


def test_send_check_ack_cycle(tmp_path):
    store = JsonlBusStore(tmp_path)

    sent = store.send(sender="alice", recipient="bob", message="hello")
    pending = store.pending("bob")

    assert pending[0].message_id == sent.message_id
    assert pending[0].sender == "alice"
    assert pending[0].recipient == "bob"
    assert pending[0].message == "hello"

    assert store.ack("bob", sent.message_id) is True
    assert store.pending("bob") == []


def test_ack_requires_recipient_owner(tmp_path):
    store = JsonlBusStore(tmp_path)
    sent = store.send(sender="alice", recipient="bob", message="private")

    assert store.ack("charlie", sent.message_id) is False
    assert len(store.pending("bob")) == 1


def test_history_keeps_acknowledged_messages(tmp_path):
    store = JsonlBusStore(tmp_path)
    sent = store.send(sender="alice", recipient="bob", message="audit me")

    assert store.ack("bob", sent.message_id) is True

    history = store.history()
    assert len(history) == 1
    assert history[0].acknowledged is True



def test_send_is_idempotent_by_message_id(tmp_path):
    store = JsonlBusStore(tmp_path)

    first, created = store.send_message(
        sender="alice",
        recipient="bob",
        message="retry me",
        message_id="msg_retry",
    )
    second, created_again = store.send_message(
        sender="alice",
        recipient="bob",
        message="retry me",
        message_id="msg_retry",
    )

    assert created is True
    assert created_again is False
    assert first.message_id == second.message_id
    assert len(store.history()) == 1


def test_pending_peek_does_not_clear_unread(tmp_path):
    store = JsonlBusStore(tmp_path)
    store.send(sender="alice", recipient="bob", message="hello")

    peeked = store.pending("bob", peek=True)
    assert peeked[0].delivered is False

    read = store.pending("bob")
    assert read[0].delivered is True
    assert len(store.pending("bob", peek=True)) == 1


def test_torn_final_line_does_not_break_reads(tmp_path):
    store = JsonlBusStore(tmp_path)
    store.send(sender="alice", recipient="bob", message="complete")
    with store.history_path.open("a", encoding="utf-8") as fh:
        fh.write('{"message_id": "msg_torn", "sender": "al')

    assert [item.message for item in store.history()] == ["complete"]

    store.send(sender="alice", recipient="bob", message="after")
    assert [item.message for item in store.history()] == ["complete", "after"]


def test_unicode_line_separators_do_not_split_records(tmp_path):
    store = JsonlBusStore(tmp_path)
    text = "one\u2028two\u2029three\u0085four"
    store.send(sender="alice", recipient="bob", message=text)

    history = store.history()
    assert len(history) == 1
    assert history[0].message == text


def test_reads_preserve_torn_tail_bytes(tmp_path):
    store = JsonlBusStore(tmp_path)
    store.send(sender="alice", recipient="bob", message="complete")
    torn = b'{"message_id": "msg_torn", "sender": "\xe4\xb8'
    store.history_path.write_bytes(store.history_path.read_bytes() + torn)
    snapshot = store.history_path.read_bytes()

    peeked = store.pending("bob", peek=True)
    assert [item.message for item in peeked] == ["complete"]
    assert store.history_path.read_bytes() == snapshot

    assert [item.message for item in store.history()] == ["complete"]
    assert store.counts() == {"messages": 1, "pending": 1}
    assert store.history_path.read_bytes() == snapshot


def test_send_repairs_torn_utf8_tail_and_keeps_both_messages(tmp_path):
    store = JsonlBusStore(tmp_path)
    store.send(sender="alice", recipient="bob", message="\u7b2c\u4e00\u5247")
    torn = '{"message_id": "msg_torn", "sender": "\u4e2d'.encode("utf-8")[:-1]
    store.history_path.write_bytes(store.history_path.read_bytes() + torn)

    store.send(sender="alice", recipient="bob", message="\u7b2c\u4e8c\u5247")

    assert [item.message for item in store.history()] == [
        "\u7b2c\u4e00\u5247",
        "\u7b2c\u4e8c\u5247",
    ]
    assert store.history_path.read_bytes().endswith(b"\n")


def test_whitespace_only_message_is_rejected(tmp_path):
    store = JsonlBusStore(tmp_path)

    with pytest.raises(ValueError):
        store.send(sender="alice", recipient="bob", message="   ")

    assert store.history() == []
