# Models (shared by the web app and the Pi / Linux version)

| File | Used for | Source | Licence |
|---|---|---|---|
| `yolox_tiny.onnx` (10 MB) | people, animals, vehicles, items: accurate | [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX) 0.1.1rc0, COCO | Apache-2.0 |
| `yolox_nano.onnx` (1.9 MB) | same, for slow phones | YOLOX 0.1.1rc0, COCO | Apache-2.0 |
| `movenet_lightning.onnx` (4.8 MB) | body pose (sitting, lying, working) | Google MoveNet SinglePose Lightning, ONNX by [Xenova](https://huggingface.co/Xenova/movenet-singlepose-lightning) | Apache-2.0 |
| `plate_det_384.onnx` (4 MB) | finds the number plate | [open-image-models](https://github.com/ankandrew/open-image-models) YOLOv9-t | MIT |
| `plate_ocr_xs.onnx` (1.8 MB) | reads the number plate | [fast-plate-ocr](https://github.com/ankandrew/fast-plate-ocr) CCT-XS v2 global | MIT |

Weights are stored as float16 and expanded to float32 at load (`tools/shrink_onnx.py`): half the download, same results.
