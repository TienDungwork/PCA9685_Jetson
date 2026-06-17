from __future__ import annotations

import argparse
from pathlib import Path

from ultralytics import YOLO


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export YOLO model to ONNX via Ultralytics")
    parser.add_argument("--model", default="yolo11s.pt", help="Source model path or Ultralytics model name")
    parser.add_argument("--out", default="models/yolo11s.onnx", help="Destination ONNX path")
    parser.add_argument("--imgsz", type=int, default=640, help="Export image size")
    parser.add_argument("--opset", type=int, default=13, help="ONNX opset")
    parser.add_argument("--dynamic", action="store_true", help="Enable dynamic axes")
    parser.add_argument("--half", action="store_true", help="Export with FP16 where supported")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    model = YOLO(args.model)
    exported_path = model.export(
        format="onnx",
        imgsz=args.imgsz,
        opset=args.opset,
        dynamic=args.dynamic,
        half=args.half,
    )
    exported = Path(str(exported_path))
    if exported.resolve() != out_path.resolve():
        out_path.write_bytes(exported.read_bytes())
    print(f"ONNX exported: {out_path}")


if __name__ == "__main__":
    main()
