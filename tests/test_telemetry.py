"""The gRPC client against a fake telemetry server with frames from recording 4."""
import threading
import time
from concurrent import futures

import pytest
from google.protobuf import json_format

from bridge.telemetry import SERVICE, TelemetryClient

from conftest import load_capture

grpc = pytest.importorskip("grpc")


def clamp(value):
    """JSON rounds FLT_MAX slightly too high; put it back to the largest float32 for ParseDict."""
    if isinstance(value, dict):
        return {k: clamp(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clamp(v) for v in value]
    if isinstance(value, float) and value > 3.4028234e38:
        return 3.4028234e38
    return value


def fake_server(schema, frames):
    def stream(request, context):
        for f in frames:
            f = clamp({k: v for k, v in f.items() if k != "_t"})
            yield json_format.ParseDict(f, schema.response_cls())
            time.sleep(0.01)

    handler = grpc.method_handlers_generic_handler(SERVICE, {
        "TelemetryStream": grpc.unary_stream_rpc_method_handler(
            stream,
            request_deserializer=schema.request_cls.FromString,
            response_serializer=lambda m: m.SerializeToString(),
        ),
    })
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    server.add_generic_rpc_handlers((handler,))
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    return server, port


def test_client_reads_frames_and_reconnects(live_schema):
    frames = load_capture("recording_hyun.jsonl.gz")[:20]
    server, port = fake_server(live_schema, frames)
    got, links = [], []
    done = threading.Event()

    def on_frame(frame, now):
        got.append(frame)
        if len(got) >= 20:
            done.set()

    client = TelemetryClient(live_schema, f"127.0.0.1:{port}", on_frame, links.append, reconnect_s=0.5)
    client.start()
    assert done.wait(10)
    assert got[0]["vehicle"]["state"]["class_name"] == "GAMA_Hyun"
    assert got[0]["weapons"]["countermeasures"][0]["amount"] == 48
    assert links[0] is True
    # stream done or server gone: the link goes off and the client keeps retrying
    server.stop(0)
    time.sleep(1.2)
    assert False in links and client.is_alive()
    client.stop()
    client.join(timeout=3)
