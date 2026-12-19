import json
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisFailure

from src.events import Binding, Camera, Outbox, Publisher, Worker, start_publisher


def binding():
    return Binding(orgId=uuid4(), workerId=uuid4(), sessionId=uuid4())


def test_outbox_replay_uses_same_id_after_lost_reply(tmp_path):
    file = tmp_path / "pending.db"
    redis = Mock()
    redis.xadd.side_effect = RedisFailure("reply lost")
    store = Outbox(file, redis, "events")
    publisher = Publisher({"north": binding()}, store)
    publisher.observe("north", {"sequence": 8, "estimates": [
        {"slot": 1, "label": 2, "confidence": .96, "box": [1, 2, 3, 4]}]})
    with pytest.raises(RedisFailure):
        store.send_one()
    assert store.pending() == 2
    store.close()
    redis.xadd.side_effect = None
    restored = Outbox(file, redis, "events")
    assert restored.send_one() and restored.send_one() and not restored.send_one()
    first, replay, alert = [json.loads(call.args[1]["body"]) for call in redis.xadd.call_args_list]
    assert first == replay and alert["behaviorId"] == first["id"]
    assert "box" not in first and "frame" not in first
    restored.close()


def test_status_does_not_accept_unexpected_fields():
    b = binding()
    with pytest.raises(ValidationError):
        Camera(**b.model_dump(), alias="north", state="other")
    with pytest.raises(ValidationError):
        Worker(orgId=b.orgId, workerId=b.workerId, state="online", image="raw")


def test_validate_aliases_before_connecting(tmp_path, monkeypatch):
    path = tmp_path / "bindings.json"
    path.write_text(json.dumps({"north": binding().model_dump(mode="json")}))
    monkeypatch.setenv("POSEINTEL_BINDINGS", str(path))
    with pytest.raises(ValueError):
        start_publisher({"south": None})



def test_background_recovery_after_redis_error(tmp_path):
    import time
    redis = Mock()
    redis.xadd.side_effect = [RedisFailure("offline"), "1-0"]
    store = Outbox(tmp_path / "buffer.db", redis, "events")
    publisher = Publisher({"north": binding()}, store)
    publisher.camera("north", "running")
    store.thread.start()
    try:
        end = time.monotonic() + 4
        while store.pending() and time.monotonic() < end:
            time.sleep(.01)
        assert store.pending() == 0 and redis.xadd.call_count == 2
        assert redis.xadd.call_args_list[0] == redis.xadd.call_args_list[1]
    finally:
        store.close()
    assert not store.thread.is_alive()
