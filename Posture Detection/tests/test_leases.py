import json
import os
from uuid import uuid4

import pytest
from redis import Redis

from src.leases import LeaseClient


def test_capacity_configuration():
    for invalid in (0, 9):
        with pytest.raises(ValueError):
            LeaseClient(None, str(uuid4()), invalid, {})


@pytest.mark.skipif(os.getenv("POSEINTEL_TEST_REDIS") != "1", reason="requires local Redis")
def test_renewal_release_and_fenced_publication():
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    org, camera = str(uuid4()), str(uuid4())
    first, second = [LeaseClient(redis, org, 1, {"north": "FILE"}) for _ in range(2)]
    prefix = first.prefix
    lease, stream = prefix + "lease:" + camera, prefix + "test"
    try:
        first.heartbeat()
        second.heartbeat()
        old = dict(cameraId=camera, alias="north", workerId=first.id, sessionId=str(uuid4()),
                   orgId=org, ttl=6000, fence=1)
        foreign = json.dumps(dict(old, orgId=str(uuid4())))
        redis.set(lease, foreign, px=1500)
        redis.hset(first.slots, camera, foreign)
        assert first.heartbeat() == []
        assert not second.xadd(stream, {"body": foreign})
        raw = json.dumps(old)
        redis.set(lease, raw, px=1500)
        redis.hset(first.slots, camera, raw)
        assert first.heartbeat() == [raw]
        assert redis.pttl(lease) > 1500
        assert first.xadd(stream, {"body": json.dumps(dict(old, type="behavior", id=str(uuid4())))})
        replacement = dict(old, fence=2, sessionId=str(uuid4()), workerId=second.id)
        new = json.dumps(replacement)
        redis.set(lease, new, px=6000)
        redis.hset(second.slots, camera, new)
        assert first.heartbeat() == []
        assert not first.release(raw, "ended")
        assert not first.xadd(stream, {"body": json.dumps(dict(old, type="behavior", id=str(uuid4())))})
        assert first.rejected == 1
        assert redis.xlen(stream) == 1 and redis.get(lease) == new
        assert second.release(new, "ended")
        assert redis.get(prefix+"done:"+camera) == replacement["sessionId"]
        assert second.heartbeat() == []
    finally:
        for key in redis.scan_iter(prefix+"*"):
            redis.delete(key)
        redis.close()
