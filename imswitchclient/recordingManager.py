
import requests
import json
import numpy as np
import PIL
import io
import threading
import time
import enum
import base64
import PIL.Image

from .api import endpoints_by_controller

class SaveFormat(enum.Enum):
    TIFF = 1
    HDF5 = 2
    ZARR = 3
    MP4 = 4
    PNG = 5
    JPG = 6
    OME_TIFF = 7
    OME_ZARR = 8
    STITCHED_TIFF = 9

def _formatValue(save_format):
    return save_format.value if isinstance(save_format, SaveFormat) else int(save_format)


def _decode_jpeg_bgr(jpg_data):
    """A JPEG as a BGR uint8 array (OpenCV's channel order), with OpenCV if it is
    installed, else with Pillow."""
    try:
        import cv2
    except ImportError:
        cv2 = None
    if cv2 is not None:
        return cv2.imdecode(np.frombuffer(jpg_data, np.uint8), cv2.IMREAD_COLOR)
    try:
        rgb = np.array(PIL.Image.open(io.BytesIO(jpg_data)).convert("RGB"))
    except Exception:
        return None
    return np.ascontiguousarray(rgb[..., ::-1])


class MJPEGStreamReceiver:
    """Reads an MJPEG stream in a background thread and keeps the newest frame."""

    def __init__(self, stream_url, read_timeout=10):
        self.stream_url = stream_url
        self.read_timeout = read_timeout
        self.frame = None
        self.streaming = False
        self.thread = None
        self._response = None
        self.lock = threading.Lock()

    def startStream(self):
        if self.streaming:
            return
        response = requests.get(self.stream_url, stream=True, verify=False,
                                timeout=(5, self.read_timeout))
        ctype = response.headers.get("content-type", "")
        if response.status_code != 200 or not ctype.startswith("multipart/"):
            answer = response.text[:200] if not ctype.startswith("multipart/") else ""
            response.close()
            raise RuntimeError(
                f"The server sends no MJPEG stream at {self.stream_url} (HTTP "
                f"{response.status_code}: {answer}). It cannot while the camera streams to the "
                f"browser in another format; client.socketClient.latest_frame() gives that "
                f"stream's newest frame.")
        self._response = response
        self.streaming = True
        self.thread = threading.Thread(target=self._pull_frames, daemon=True)
        self.thread.start()

    def _pull_frames(self):
        buffer = b""
        try:
            for chunk in self._response.iter_content(chunk_size=4096):
                if not self.streaming:
                    break
                buffer += chunk
                newest = None
                while True:     # every complete JPEG in the buffer; only the newest is decoded
                    a = buffer.find(b"\xff\xd8")                 # start of JPEG
                    if a == -1:
                        buffer = buffer[-1:]                       # a marker may be split
                        break
                    b = buffer.find(b"\xff\xd9", a + 2)          # end of JPEG
                    if b == -1:
                        buffer = buffer[a:]
                        break
                    newest, buffer = buffer[a:b + 2], buffer[b + 2:]
                if newest is not None:
                    image = _decode_jpeg_bgr(newest)
                    if image is not None:
                        with self.lock:
                            self.frame = image
        except Exception:
            pass        # closed by stopStream, or the server ended the stream
        finally:
            self.streaming = False
            self._response.close()

    def stopStream(self):
        if self.thread is None:
            return
        self.streaming = False
        try:
            self._response.close()      # unblocks the read in the thread
        except Exception:
            pass
        self.thread.join(timeout=self.read_timeout + 1)
        self.thread = None

    def getFrame(self) -> np.ndarray:
        """The newest frame (BGR), or None before the first one."""
        with self.lock:
            return None if self.frame is None else self.frame.copy()


class recordingManager(object):
    
    def __init__(self, parent):
        self.parent = parent
        self.videoStream = None
        
    def snapNumpyToFastAPI(self, resizeFactor=1):        
        url = f"{self.parent.base_uri}/RecordingController/snapNumpyToFastAPI"
        headers = {'accept': 'application/json'}
        payload ={'resizeFactor':resizeFactor}
        # an image, not JSON: the parent's session, but not its JSON decoding
        response = self.parent.request("GET", url, params=payload, headers=headers)
        content_type = response.headers.get('content-type')
        if content_type == 'image/png':
            image_data = response.content
            image = PIL.Image.open(io.BytesIO(image_data))
            return np.array(image)
        else:
            raise ValueError("Unexpected response content-type. Expected 'image/png'.")
        
    def _videoUrl(self, detector_name=None):
        """LiveViewController/mjpeg_stream on current servers; RecordingController/
        video_feeder, which it replaced, on old ones."""
        old = "video_feeder" in endpoints_by_controller(
            getattr(self.parent, "_openapi", None)).get("RecordingController", ())
        if old:
            return f"{self.parent.base_uri}/RecordingController/video_feeder"
        url = f"{self.parent.base_uri}/LiveViewController/mjpeg_stream?startStream=true"
        return url + (f"&detectorName={detector_name}" if detector_name else "")

    def startVideoStream(self, detector_name=None):
        """Start reading the camera's MJPEG stream in the background; `getVideoFrame()`
        returns the newest frame. Fails while the camera streams to the browser in
        another format (use `client.socketClient.latest_frame()` then)."""
        if self.videoStream is not None and self.videoStream.streaming:
            return
        self.videoStream = MJPEGStreamReceiver(self._videoUrl(detector_name))
        self.videoStream.startStream()

    def stopVideoStream(self):
        """Stop reading the MJPEG stream."""
        if self.videoStream is not None:
            self.videoStream.stopStream()

    def getVideoFrame(self):
        """The newest frame of the MJPEG stream (BGR uint8 array), or None."""
        return None if self.videoStream is None else self.videoStream.getFrame()
    
    def startRecording(self, save_format=None, file_name=None):
        """Start recording the camera stream until `stopRecording()`.

        `save_format` is a `SaveFormat` (or its number); `file_name` is appended to
        the generated file name. The file goes to the server's recordings folder.
        """
        url = f"{self.parent.base_uri}/RecordingController/startRecording"
        payload = {}
        if save_format is not None:
            payload['mSaveFormat'] = _formatValue(save_format)
        if file_name is not None:
            payload['fileName'] = file_name
        return self.parent.get_json(url, payload=payload)
    
    def stopRecording(self):
        """Stop current recording"""
        url = f"{self.parent.base_uri}/RecordingController/stopRecording"
        headers = {'accept': 'application/json'}
        response = self.parent.get_json(url, headers=headers)
        return response
    
    def snapImageToPath(self, file_name, save_format=SaveFormat.TIFF, return_preview=False,
                        preview_max_size=1024, timeout=30):
        """Snap image and save to specified path.

        Blocks for the whole exposure - use `snapAndWait` for exposures longer
        than `timeout` seconds.
        """
        url = f"{self.parent.base_uri}/RecordingController/snapImageToPath"
        headers = {'accept': 'application/json'}
        payload = {'fileName': file_name, 'saveFormat': _formatValue(save_format),
                   'returnPreview': return_preview, 'previewMaxSize': preview_max_size}
        response = self.parent.get_json(url, payload=payload, headers=headers, timeout=timeout)
        return response

    # --- background snaps (long exposures) ---------------------------------
    def startSnap(self, file_name=None, save_format=SaveFormat.TIFF, return_preview=True,
                  preview_max_size=1024):
        """Start a snap on the server and return at once with its `jobId`.

        The server arms the camera, waits one full fresh exposure, writes the
        file under `<dataRoot>/recordings/<date>/` and keeps the result for
        `getSnapStatus`.
        """
        url = f"{self.parent.base_uri}/RecordingController/startSnap"
        payload = {'saveFormat': _formatValue(save_format), 'returnPreview': return_preview,
                   'previewMaxSize': preview_max_size}
        if file_name is not None:
            payload['fileName'] = file_name
        return self.parent.get_json(url, payload=payload)

    def getSnapStatus(self, job_id=None):
        """status (pending/running/done/error/cancelled), progress 0-100, result once done"""
        url = f"{self.parent.base_uri}/RecordingController/getSnapStatus"
        payload = {} if job_id is None else {'jobId': job_id}
        return self.parent.get_json(url, payload=payload)

    def cancelSnap(self, job_id=None):
        """Abort a running snap; stops the exposure in the camera driver"""
        url = f"{self.parent.base_uri}/RecordingController/cancelSnap"
        payload = {} if job_id is None else {'jobId': job_id}
        return self.parent.get_json(url, payload=payload)

    def snapAndWait(self, file_name=None, save_format=SaveFormat.TIFF, return_preview=True,
                    preview_max_size=1024, poll=5.0, timeout=None, on_progress=None,
                    stop_event=None):
        """`startSnap` + poll until the job finishes; returns the snap result dict.

        The result has `fullPath`, `relativeFilePath` (use with `downloadImage`)
        and, with `return_preview`, a `previewImage` PNG data URL (decode with
        `previewToNumpy`). `timeout` in seconds, None waits forever. Interrupting
        the cell (KeyboardInterrupt), setting the `threading.Event` `stop_event`
        or hitting the timeout cancels the exposure on the server instead of
        leaving it running.
        """
        job = self.startSnap(file_name, save_format, return_preview, preview_max_size)
        job_id = job.get('jobId')
        t0 = time.time()
        try:
            while True:
                status = self.getSnapStatus(job_id)
                if on_progress:
                    on_progress(status)
                state = status.get('status')
                if state == 'done':
                    return status.get('result') or {}
                if state in ('error', 'cancelled', 'unknown'):
                    raise RuntimeError(f"Snap {job_id} {state}: {status.get('error', '')}")
                if timeout is not None and time.time() - t0 > timeout:
                    raise TimeoutError(f"Snap {job_id} exceeded {timeout} s")
                if stop_event is not None:
                    if stop_event.wait(poll):
                        raise InterruptedError(f"Snap {job_id} stopped")
                else:
                    time.sleep(poll)
        except (KeyboardInterrupt, TimeoutError, InterruptedError):
            self.cancelSnap(job_id)
            raise

    @staticmethod
    def previewToNumpy(result):
        """Decode the `previewImage` data URL of a snap result into an 8-bit array"""
        data_url = (result or {}).get('previewImage')
        if not data_url:
            return None
        return np.array(PIL.Image.open(io.BytesIO(base64.b64decode(data_url.split(',', 1)[-1]))))

    def dataUrl(self, relative_file_path):
        """URL of a file below the server's data folder (as `relativeFilePath` reports it)"""
        return f"{self.parent.base_root_uri}/data/{relative_file_path.lstrip('/')}"

    def downloadFile(self, relative_file_path, target_path=None, timeout=300):
        """Download a file from the server's data folder; returns the bytes,
        or `target_path` after writing them there."""
        response = self.parent.request("GET", self.dataUrl(relative_file_path), timeout=timeout)
        if target_path is None:
            return response.content
        with open(target_path, 'wb') as f:
            f.write(response.content)
        return target_path

    def downloadImage(self, relative_file_path, timeout=300):
        """Download a snapped image at full bit depth as a numpy array.

        Uses `tifffile` when installed (keeps 16-bit and multi-page TIFFs),
        Pillow otherwise.
        """
        content = self.downloadFile(relative_file_path, timeout=timeout)
        try:
            import tifffile
            if relative_file_path.lower().endswith(('.tif', '.tiff')):
                return tifffile.imread(io.BytesIO(content))
        except ImportError:
            pass
        return np.array(PIL.Image.open(io.BytesIO(content)))
