from __future__ import annotations

import argparse
import time
from typing import Dict

from src.config import ObjectRecipe, load_object_recipes, load_settings
from src.detector import YoloDetector
from src.jetson_client import EmergencyStopActiveError, JetsonApiError, JetsonClient
from src.liveview import run_liveview
from src.picker import PickOrchestrator


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="YOLO11s AI service for Jetson pick flow")
    parser.add_argument("--object", help="Object name to pick once, then exit")
    parser.add_argument("--list", action="store_true", help="List configured objects then exit")
    parser.add_argument("--release-on-exit", action="store_true", help="Call /joints/release-all on exit")
    parser.add_argument("--liveview", action="store_true", help="Run web liveview stream server")
    parser.add_argument("--liveview-host", default="0.0.0.0", help="Liveview bind host")
    parser.add_argument("--liveview-port", type=int, default=8090, help="Liveview bind port")
    return parser.parse_args()


def _print_objects(recipes: Dict[str, ObjectRecipe]) -> None:
    print("Configured objects:")
    for name, recipe in recipes.items():
        print(
            f"- {name}: pose={recipe.pose_name}, conf>={recipe.confidence_min}, "
            f"step_delay_ms={recipe.step_delay_ms}, refine_joints={list(recipe.refine_targets.keys())}"
        )


def _run_pick(orchestrator: PickOrchestrator, object_name: str) -> None:
    try:
        result = orchestrator.pick(object_name)
    except Exception as exc:
        print(f"[pick failed] {exc}")
        return
    print(
        f"[ok] object={result.object_name} conf={result.detection.confidence:.3f} "
        f"center={result.detection.center_xy} refine={result.refined_targets} "
        f"sequence_steps={len(result.executed_sequence)}"
    )


def _watch_detections(detector: YoloDetector, confidence_min: float = 0.25) -> None:
    print("Streaming detections... Press Ctrl+C to stop.")
    try:
        while True:
            detections = detector.read_detections()
            visible = [d for d in detections if d.confidence >= confidence_min]
            if visible:
                best_by_label: Dict[str, float] = {}
                for det in visible:
                    prev = best_by_label.get(det.label, 0.0)
                    if det.confidence > prev:
                        best_by_label[det.label] = det.confidence
                parts = [f"{label}:{score:.2f}" for label, score in sorted(best_by_label.items())]
                print(f"[watch] {', '.join(parts)}")
            else:
                print("[watch] (none)")
            time.sleep(0.15)
    except KeyboardInterrupt:
        print("\nStopped watch mode.")


def main() -> None:
    args = parse_args()
    settings = load_settings()
    recipes = load_object_recipes(settings.object_map_file)

    if args.list:
        _print_objects(recipes)
        return

    detector = YoloDetector(
        model_name=settings.yolo_model,
        camera_index=settings.camera_index,
        camera_map=settings.camera_map,
        conf=settings.detector_conf,
        iou=settings.detector_iou,
        max_det=settings.detector_max_det,
        dedupe_iou=settings.detector_dedupe_iou,
    )
    jetson = JetsonClient(settings.jetson_base_url, timeout_s=settings.request_timeout_s)
    orchestrator = PickOrchestrator(settings=settings, object_recipes=recipes, jetson=jetson, detector=detector)

    try:
        if args.liveview:
            print(f"Liveview started at http://{args.liveview_host}:{args.liveview_port}")
            run_liveview(
                detector=detector,
                settings=settings,
                host=args.liveview_host,
                port=args.liveview_port,
                confidence_min=0.25,
            )
            return

        orchestrator.startup_check()
        print("Startup safety check passed.")

        if args.object:
            result = orchestrator.pick(args.object)
            print(
                f"Picked '{result.object_name}' with confidence={result.detection.confidence:.3f}, "
                f"center={result.detection.center_xy}, refined={result.refined_targets}"
            )
            return

        print("Type commands: pick <object>, <object>, watch, list, quit")
        while True:
            raw = input("ai-service> ").strip()
            if not raw:
                continue
            if raw in {"quit", "exit"}:
                break
            if raw == "list":
                _print_objects(recipes)
                continue
            if raw == "watch":
                _watch_detections(detector)
                continue
            if raw.startswith("pick "):
                object_name = raw.split(maxsplit=1)[1].strip()
                _run_pick(orchestrator, object_name)
                continue
            # Treat plain object name input as shorthand for "pick <object>".
            if raw in recipes:
                _run_pick(orchestrator, raw)
                continue
            print("Unknown command. Use: pick <object>, <object>, watch, list, quit")
    except (JetsonApiError, EmergencyStopActiveError, RuntimeError, TimeoutError, KeyError) as exc:
        message = str(exc)
        print(f"Fatal error: {message}")
        if "emergency_stopped=true" in message or "emergency stop is active" in message:
            print(
                "Hint: clear emergency stop on Jetson backend, then retry: "
                "curl -X POST http://127.0.0.1:8000/emergency/reset"
            )
    finally:
        if args.release_on_exit and not args.liveview:
            try:
                jetson.release_all()
                print("Released all joints.")
            except Exception as exc:  # best effort on shutdown
                print(f"release-all failed: {exc}")
        detector.close()


if __name__ == "__main__":
    main()
