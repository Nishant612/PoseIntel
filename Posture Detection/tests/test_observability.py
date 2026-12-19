import os
import subprocess
import sys


def test_observed_queue_retries_and_trace_fields():
    code = """
from src import telemetry as t
from src.streams import Stream
from src.sources import Source
from unittest.mock import Mock
from threading import Lock
from prometheus_client import generate_latest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
import json
trace.set_tracer_provider(TracerProvider())
cap = Mock()
cap.isOpened.return_value = False
stream = Stream(Source('WEBCAM', 0, retries=1), Mock(), Lock(), opener=lambda: cap)
stream.start()
stream.join(3)
assert stream.state == 'failed'
assert t.registry.get_sample_value('pose_retries_total', {'component':'camera'}) == 1
stream.queue.append(object())
t.count('queue_depth')
with stream.cv:
    stream._flush()
assert t.registry.get_sample_value('pose_frame_drops_total', {'reason':'discarded'}) == 1
assert t.registry.get_sample_value('pose_queue_depth') == 0
with t.span('test'):
    headers = t.carrier()
    t.log('fixture')
    from src.events import Worker
    from uuid import uuid4
    Worker(workerId=uuid4(),orgId=uuid4(),state='online',**headers)
    print(headers['traceparent'])
"""
    result = subprocess.run([sys.executable, "-B", "-c", code], check=True,
                            capture_output=True, text=True, timeout=45,
                            env={**os.environ, "POSEINTEL_OBSERVE": "1"})
    import json
    record, parent = result.stdout.strip().splitlines()[-2:]
    assert json.loads(record)["traceId"] == parent.split("-")[1]
