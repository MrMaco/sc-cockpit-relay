"""gRPC client for the Star Citizen telemetry.

The schema is loaded dynamically from sc.desc (phase 1), so no code generation is needed:
after a patch you only replace sc.desc. Every message becomes a plain dict with
snake_case names, exactly as capture.py writes them to capture.jsonl.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from google.protobuf import descriptor_pb2, descriptor_pool, json_format, message_factory
from google.protobuf.descriptor import FieldDescriptor

PACKAGE = "sc.game.telemetry.v1"
SERVICE = f"{PACKAGE}.GameTelemetryService"
METHOD = f"/{SERVICE}/TelemetryStream"

log = logging.getLogger("bridge.telemetry")


class Schema:
    """The telemetry schema from a FileDescriptorSet (sc.desc)."""

    def __init__(self, desc_path: str | Path):
        data = Path(desc_path).read_bytes()
        fds = descriptor_pb2.FileDescriptorSet.FromString(data)
        self.pool = descriptor_pool.DescriptorPool()
        for f in fds.file:
            self.pool.Add(f)
        self.request_desc = self.pool.FindMessageTypeByName(f"{PACKAGE}.TelemetryStreamRequest")
        self.response_desc = self.pool.FindMessageTypeByName(f"{PACKAGE}.TelemetryStreamResponse")
        self.request_cls = message_factory.GetMessageClass(self.request_desc)
        self.response_cls = message_factory.GetMessageClass(self.response_desc)
        self.path = str(desc_path)

    def has_path(self, path: str) -> bool:
        """Does this field path (e.g. 'vehicle.state.shields.level') exist in the schema?"""
        desc = self.response_desc
        parts = path.split(".")
        for i, name in enumerate(parts):
            field = desc.fields_by_name.get(name)
            if field is None:
                return False
            if i == len(parts) - 1:
                return True
            if field.type != FieldDescriptor.TYPE_MESSAGE:
                return False
            desc = field.message_type
        return True

    def field_type(self, path: str) -> str | None:
        """'bool', 'float', 'enum', 'message', 'repeated message', ... of a field path; None if it is not there."""
        from .schema import _type_label

        desc, field = self.response_desc, None
        for name in path.split("."):
            if desc is None:
                return None
            field = desc.fields_by_name.get(name)
            if field is None:
                return None
            desc = field.message_type
        return _type_label(field) if field is not None else None

    def to_dict(self, msg) -> dict:
        return json_format.MessageToDict(msg, preserving_proto_field_name=True)

    def parse(self, raw: bytes) -> dict:
        return self.to_dict(self.response_cls.FromString(raw))


class TelemetryClient(threading.Thread):
    """Reads the stream and calls on_frame(dict, time); reconnects by itself.
    passphrase (bridge/passphrase.py): from 5.0 sent with the call as 'authorization: Bearer …'."""

    def __init__(
        self,
        schema: Schema,
        address: str,
        on_frame: Callable[[dict, float], None],
        on_link: Callable[[bool], None],
        reconnect_s: float = 2.0,
        passphrase=None,
    ):
        super().__init__(name="telemetry", daemon=True)
        self.schema = schema
        self.address = address
        self.on_frame = on_frame
        self.on_link = on_link
        self.reconnect_s = reconnect_s
        self.passphrase = passphrase
        self._halt = threading.Event()
        self._call = None
        self._waiting_logged = False

    def stop(self) -> None:
        self._halt.set()
        call = self._call
        if call is not None:
            call.cancel()

    def run(self) -> None:
        import grpc  # only load here: --replay and --demo do not need grpcio

        while not self._halt.is_set():
            channel = grpc.insecure_channel(self.address)
            try:
                grpc.channel_ready_future(channel).result(timeout=self.reconnect_s)
                stream = channel.unary_stream(
                    METHOD,
                    request_serializer=lambda m: m.SerializeToString(),
                    response_deserializer=self.schema.response_cls.FromString,
                )
                metadata = self.passphrase.metadata() if self.passphrase is not None else None
                self._call = stream(self.schema.request_cls(), metadata=metadata)
                log.info("Connected to the telemetry on %s%s", self.address,
                         f" (passphrase from {self.passphrase.source})" if metadata else "")
                self._waiting_logged = False
                self.on_link(True)
                for msg in self._call:
                    if self._halt.is_set():
                        break
                    self.on_frame(self.schema.to_dict(msg), time.time())
                log.info("Telemetry stream ended")
            except grpc.FutureTimeoutError:
                if not self._waiting_logged:
                    log.info("Waiting for Star Citizen on %s …", self.address)
                    self._waiting_logged = True
            except grpc.RpcError as e:
                if self._halt.is_set():
                    pass
                elif e.code() == grpc.StatusCode.UNAUTHENTICATED and self.passphrase is not None:
                    self.passphrase.refused()          # 5.0: no or an old passphrase; it says what to do
                else:
                    log.warning("Telemetry lost: %s %s", e.code().name, e.details())
            except Exception:  # never let the thread die
                log.exception("Unexpected error in the telemetry client")
            finally:
                self._call = None
                self.on_link(False)
                channel.close()
            self._halt.wait(self.reconnect_s)
