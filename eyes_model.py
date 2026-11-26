"""ONNX eye detector and camera source for the Pi. No MQTT, no timing rules: see eye_monitor.py.

Yolo     runs an Ultralytics-exported YOLO .onnx and returns boxes with class names read from the model file.
Camera   yields (BGR frame, seconds) from the Pi camera ("picamera"), a webcam ("0") or a video file.
"""
import ast
import time

import cv2
import numpy as np

CONF = 0.35     # ignore detections less sure than this


class Yolo:
    """Runs an Ultralytics-exported YOLO .onnx. Handles the classic (1, 4+classes, N) output
    and the end-to-end (1, K, 6) output. Class names are read from the model file itself."""

    def __init__(self, path, iou=0.5, threads=3):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        inp = self.sess.get_inputs()[0]
        self.input_name = inp.name
        self.h, self.w = inp.shape[2], inp.shape[3]
        meta = self.sess.get_modelmeta().custom_metadata_map
        self.names = {int(k): v for k, v in ast.literal_eval(meta["names"]).items()}
        self.iou = iou

    def detect(self, bgr, conf=CONF):
        """-> list of (box, confidence, class_name); box = (x1, y1, x2, y2) in frame pixels."""
        x, scale, (dx, dy) = self._letterbox(bgr)
        raw = self.sess.run(None, {self.input_name: x})[0][0]
        H, W = bgr.shape[:2]
        out = []
        for (x1, y1, x2, y2), c, cls in self._decode(raw, conf):
            box = (int(np.clip((x1 - dx) / scale, 0, W - 1)), int(np.clip((y1 - dy) / scale, 0, H - 1)),
                   int(np.clip((x2 - dx) / scale, 0, W - 1)), int(np.clip((y2 - dy) / scale, 0, H - 1)))
            out.append((box, float(c), self.names.get(int(cls), str(int(cls)))))
        return out

    def _letterbox(self, bgr):
        """Resize keeping the aspect ratio, pad with grey to the model's square input."""
        H, W = bgr.shape[:2]
        scale = min(self.w / W, self.h / H)
        nw, nh = round(W * scale), round(H * scale)
        canvas = np.full((self.h, self.w, 3), 114, np.uint8)
        dx, dy = (self.w - nw) // 2, (self.h - nh) // 2
        canvas[dy:dy + nh, dx:dx + nw] = cv2.resize(bgr, (nw, nh))
        x = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0   # BGR -> RGB, CHW
        return np.ascontiguousarray(x), scale, (dx, dy)

    def _decode(self, raw, conf):
        if raw.shape[1] == 6 and raw.shape[0] != 4 + len(self.names):     # end-to-end: x1 y1 x2 y2 conf cls
            return [((r[0], r[1], r[2], r[3]), r[4], r[5]) for r in raw if r[4] >= conf]
        pred = raw.T                                                      # N x (4 + classes)
        cls = pred[:, 4:].argmax(1)
        score = pred[np.arange(len(pred)), 4 + cls]
        keep = score >= conf
        pred, cls, score = pred[keep], cls[keep], score[keep]
        if not len(pred):
            return []
        cx, cy, w, h = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
        boxes = np.stack([cx - w / 2, cy - h / 2, w, h], 1)
        idx = np.array(cv2.dnn.NMSBoxes(boxes.tolist(), score.tolist(), conf, self.iou)).reshape(-1)
        return [((cx[i] - w[i] / 2, cy[i] - h[i] / 2, cx[i] + w[i] / 2, cy[i] + h[i] / 2), score[i], cls[i])
                for i in idx]


class Camera:
    """Yields (BGR frame, seconds). Video files use their own clock so a clip is judged by its timeline."""

    def __init__(self, source):
        self.pi = source == "picamera"
        self.live = self.pi or source.isdigit()
        self.n, self.t0 = 0, time.monotonic()
        if self.pi:
            from picamera2 import Picamera2

            self.cam = Picamera2()
            self.cam.configure(self.cam.create_video_configuration(main={"format": "RGB888", "size": (640, 480)}))
            self.cam.start()
            self.fps = 30.0
        else:
            self.cap = cv2.VideoCapture(int(source) if source.isdigit() else source)
            if not self.cap.isOpened():
                raise SystemExit(f"cannot open video source: {source}")
            self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0

    def read(self):
        if self.pi:
            frame = self.cam.capture_array()
        else:
            ok, frame = self.cap.read()
            if not ok:
                return None
        t = time.monotonic() - self.t0 if self.live else self.n / self.fps
        self.n += 1
        return frame, t

    def close(self):
        self.cam.stop() if self.pi else self.cap.release()
