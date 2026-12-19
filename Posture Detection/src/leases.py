"""Redis ownership protocol shared with backend/src/scheduler.ts."""
import json
from uuid import UUID, uuid4


# Redis server time controls liveness. Never recreate an expired lease on renewal.
BEAT = """
redis.call('SET',KEYS[1],ARGV[1],'PX',ARGV[2])
redis.call('SADD',KEYS[2],ARGV[3])
local slots=redis.call('HGETALL',KEYS[3])
local result={}
for i=1,#slots,2 do
 local key=ARGV[4]..slots[i]
 local raw=slots[i+1]
 local job=cjson.decode(raw)
 if redis.call('GET',key)==raw and job.workerId==ARGV[3] and
    job.orgId==ARGV[5] and job.cameraId==slots[i] then
  redis.call('PEXPIRE',key,job.ttl)
  redis.call('PEXPIRE',KEYS[3],job.ttl*3)
  table.insert(result,raw)
 else
  redis.call('HDEL',KEYS[3],slots[i])
 end
end
return result
"""

RELEASE = """
if redis.call('GET',KEYS[1])~=ARGV[1] then return 0 end
local job=cjson.decode(ARGV[1])
if ARGV[2]=='ended' then redis.call('SET',KEYS[3],job.sessionId) end
if ARGV[2]=='failed' then redis.call('SET',KEYS[4],'1','PX',job.ttl*2) end
redis.call('HDEL',KEYS[2],job.cameraId)
return redis.call('DEL',KEYS[1])
"""

PUBLISH = """
local raw=redis.call('GET',KEYS[1])
if not raw or redis.call('EXISTS',KEYS[2])==0 then return false end
local job=cjson.decode(raw)
local m=cjson.decode(ARGV[1])
if job.workerId~=m.workerId or job.orgId~=m.orgId or job.fence~=m.fence or
 job.sessionId~=m.sessionId or job.cameraId~=m.cameraId or job.alias~=m.alias then
 return false
end
return redis.call('XADD',KEYS[3],'*','body',ARGV[1])
"""


class LeaseClient:
    def __init__(self, redis, org_id, capacity, sources):
        if not 1 <= capacity <= 8:
            raise ValueError("WORKER_CAPACITY must be 1–8")
        self.redis = redis
        self.org = str(UUID(org_id))
        self.id = str(uuid4())
        self.prefix = "poseintel:pool:" + self.org + ":"
        self.slots = self.prefix + "slots:" + self.id
        self.beat = self.prefix + "beat:" + self.id
        self.capacity = capacity
        self.registration = json.dumps(dict(capacity=capacity, sources=sources))
        self.rejected = 0

    def heartbeat(self):
        return self.redis.eval(BEAT, 3, self.beat, self.prefix+"workers", self.slots,
                               self.registration, 4000, self.id, self.prefix+"lease:", self.org)

    def release(self, raw, state):
        camera = json.loads(raw)["cameraId"]
        return self.redis.eval(RELEASE, 4, self.prefix+"lease:"+camera, self.slots,
                               self.prefix+"done:"+camera, self.prefix+"backoff:"+camera+":"+self.id,
                               raw, state)

    def xadd(self, key, fields):
        # Outbox transport. Obsolete work is terminal and cannot block newer sessions.
        body = fields["body"]
        message = json.loads(body)
        if message.get("orgId") != self.org or message.get("workerId") != self.id:
            self.rejected += 1
            return None
        if message["type"] == "worker":
            return self.redis.xadd(key, fields)
        result = self.redis.eval(PUBLISH, 3, self.prefix+"lease:"+message["cameraId"],
                                 self.beat, key, body)
        if result is None:
            self.rejected += 1
            print(json.dumps(dict(event="fenced", id=message.get("id"))), flush=True)
        return result

    def unregister(self):
        self.redis.delete(self.beat)
        self.redis.srem(self.prefix+"workers", self.id)

    def close(self):
        self.redis.close()

