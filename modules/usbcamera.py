"""USB camera (config.yaml camera.source: 0, or /dev/video0) with the same interface as Picamera2."""
import cv2
import numpy as np


class UsbCamera:
    def __init__(self, source, cfg):
        self.cap = cv2.VideoCapture(int(source) if str(source).isdigit() else source)
        if not self.cap.isOpened():
            raise SystemExit(f"Camera {source} cannot be opened. Set camera.source in config.yaml (0, /dev/video0, an rtsp:// address, or picamera).")

    def create_video_configuration(self, main, lores, controls=None):
        return {"main": main, "lores": lores, "controls": controls or {}}

    def configure(self, conf):
        self.lores, (w, h) = conf["lores"]["size"], conf["main"]["size"]
        for k, v in ((cv2.CAP_PROP_FRAME_WIDTH, w), (cv2.CAP_PROP_FRAME_HEIGHT, h), (cv2.CAP_PROP_FPS, conf["controls"].get("FrameRate", 10)), (cv2.CAP_PROP_BUFFERSIZE, 1)):
            self.cap.set(k, v)

    def start(self):
        pass

    def stop(self):
        self.cap.release()

    def capture_array(self, stream="main"):
        if stream == "lores":             # the pipeline asks for this first: take the next picture
            ok, self.img = self.cap.read()
            if not ok:
                raise RuntimeError("the camera stopped sending pictures")
            g = cv2.cvtColor(cv2.resize(self.img, self.lores, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            return np.vstack([g, np.full((self.lores[1] // 2, self.lores[0]), 128, np.uint8)])
        return self.img.copy()
