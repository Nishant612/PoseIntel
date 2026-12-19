"""A local RTSP/TCP server for a generated 64x48 JPEG (RTP payload 26)."""
import socket
import struct
import threading
import time

import cv2
import numpy as np

from src.sources import Source


def serve(listener):
    try:
        peer, _ = listener.accept()
        with peer:
            peer.settimeout(5)
            stream = peer.makefile("rb")
            with stream:
                while line := stream.readline():
                    method = line.split()[0]
                    headers = {}
                    while (line := stream.readline()) not in (b"\r\n", b""):
                        k, v = line.decode().split(":", 1)
                        headers[k.lower()] = v.strip()
                    body = ""
                    extra = ""
                    if method == b"OPTIONS":
                        extra = "Public: OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN\r\n"
                    elif method == b"DESCRIBE":
                        extra = "Content-Type: application/sdp\r\n"
                        body = ("v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=Local\r\n"
                                "c=IN IP4 127.0.0.1\r\nt=0 0\r\nm=video 0 RTP/AVP 26\r\n"
                                "a=rtpmap:26 JPEG/90000\r\na=control:track1\r\n")
                    elif method == b"SETUP":
                        extra = "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n"
                    response = (f"RTSP/1.0 200 OK\r\nCSeq: {headers['cseq']}\r\n"
                                f"Session: 12345\r\n{extra}Content-Length: {len(body)}\r\n\r\n{body}")
                    peer.sendall(response.encode())
                    if method == b"PLAY":
                        break
                frame = np.full((48, 64, 3), 120, dtype=np.uint8)
                jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
                sos = jpg.index(b"\xff\xda")
                scan = jpg[sos+2+int.from_bytes(jpg[sos+2:sos+4], "big"):-2]
                for seq in range(120):
                    rtp = struct.pack("!BBHII", 128, 154, seq, seq*3000, 1)
                    payload = rtp + bytes([0,0,0,0,1,80,8,6]) + scan
                    peer.sendall(struct.pack("!BBH", 36, 0, len(payload)) + payload)
                    time.sleep(.01)
    except OSError:
        pass  # The decoder closes after its first frame.


def test_rtsp_loopback(monkeypatch):
    monkeypatch.setenv("POSEINTEL_RTSP_HOSTS", "127.0.0.1")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        listener.settimeout(5)
        server = threading.Thread(target=serve, args=(listener,), daemon=True)
        server.start()
        capture = Source("RTSP", f"rtsp://127.0.0.1:{listener.getsockname()[1]}/fixture").open()
        try:
            assert capture.isOpened()
            assert capture.getBackendName() == "FFMPEG"
            ok, image = capture.read()
            assert ok and image.shape == (48, 64, 3)
            assert abs(image.mean()-120) < 5
        finally:
            capture.release()
            server.join(6)
        assert not server.is_alive()
