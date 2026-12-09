import collections
import logging

# Image messages kept in `socketClient.images`: the newest ones, so a notebook that
# leaves live view running does not fill its memory.
MAX_IMAGES = 100


class socketClient(object):
    """Socket.IO connection to ImSwitch for image updates.

    Current servers send live view frames as `frame` events (MessagePack with
    `metadata` and a base64 JPEG `image`), and send the next one once a frame is
    acknowledged; older ones sent `sigUpdateImage` / `sigExperimentImageUpdate`.
    `images` keeps the last `max_images` messages, `latest_frame()` decodes the newest
    JPEG frame, and `set_image_callback(fn)` calls `fn(message)` for each new one.
    """

    def __init__(self, host="localhost", port=80, isHttps=False, max_images=MAX_IMAGES):
        import socketio     # only needed once image updates are asked for

        self.host = host
        self.port = port
        self.isHttps = isHttps
        self.images = collections.deque(maxlen=max_images)
        self.image_callback = None  # optional callback for image updates
        self.sio = socketio.Client(ssl_verify=False)
        self.sio.on("sigUpdateImage", self._on_sig_update_image)
        self.sio.on("sigExperimentImageUpdate", self._on_sig_experiment_image_update)
        self.sio.on("frame", self._on_frame)
        self.connect()

    def connect(self):
        socketio_path = "/imswitch/socket.io"
        transports = ["websocket"]
        scheme = "https" if self.isHttps else "http"
        url = f"{scheme}://{self.host}:{self.port}"
        logging.info(f"Connecting Socket.IO to {url}{socketio_path}")
        self.sio.connect(url, socketio_path=socketio_path, transports=transports)

    def disconnect(self):
        if self.sio.connected:
            self.sio.disconnect()

    def _on_sig_update_image(self, data):
        self.images.append(data)
        if self.image_callback:
            self.image_callback(data)

    def _on_sig_experiment_image_update(self, data):
        self.images.append(data)
        if self.image_callback:
            self.image_callback(data)

    def _on_frame(self, payload, *args):
        try:
            import msgpack
            message = (msgpack.unpackb(payload, raw=False)
                       if isinstance(payload, (bytes, bytearray)) else payload)
        except Exception as e:
            logging.debug(f"Unreadable frame message: {e}")
            return
        metadata = message.get("metadata", {}) if isinstance(message, dict) else {}
        self.images.append(message)
        if self.image_callback:
            self.image_callback(message)
        try:        # the server sends the next frame once this one is acknowledged
            self.sio.emit("frame_ack", {"frame_id": metadata.get("frame_id")})
        except Exception:
            pass

    def latest_frame(self):
        """The newest live view frame (JPEG) as a numpy array, or None."""
        for message in reversed(self.images):
            if isinstance(message, dict) and isinstance(message.get("image"), str):
                import base64
                import io

                import numpy as np
                import PIL.Image
                return np.array(PIL.Image.open(io.BytesIO(base64.b64decode(message["image"]))))
        return None

    def get_images(self):
        return list(self.images)

    def set_image_callback(self, callback):
        self.image_callback = callback
