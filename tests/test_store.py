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

