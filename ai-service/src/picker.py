from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from src.config import ObjectRecipe, Settings
from src.detector import Detection, YoloDetector
from src.jetson_client import JetsonClient
from src.roi import load_roi_polygons
from src.safety import assert_not_emergency, clamp_targets_by_safety, validate_pose_angles_within_safety


@dataclass
class PickResult:
    object_name: str
    detection: Detection
    applied_pose: Dict[str, float]
    refined_targets: Dict[str, float]
    executed_sequence: list[Dict[str, float]]


class PickOrchestrator:
    def __init__(
        self,
        settings: Settings,
        object_recipes: Dict[str, ObjectRecipe],
        jetson: JetsonClient,
        detector: YoloDetector,
    ) -> None:
        self.settings = settings
        self.object_recipes = object_recipes
        self.jetson = jetson
        self.detector = detector

    def startup_check(self) -> None:
        health = self.jetson.health()
        if not health.get("ok"):
            raise RuntimeError(f"backend health check failed: {health}")
        state = self.jetson.joints_state()
        assert_not_emergency(state)

    def pick(self, object_name: str) -> PickResult:
        if object_name not in self.object_recipes:
            raise KeyError(f"object not configured: {object_name}")
        recipe = self.object_recipes[object_name]

        roi_polygons = load_roi_polygons(self.settings.roi_polygon_file)
        detection = self.detector.wait_for_target_in_rois(
            target_label=object_name,
            confidence_min=recipe.confidence_min,
            timeout_s=self.settings.frame_wait_timeout_s,
            roi_polygons=roi_polygons,
        )

        state = self.jetson.joints_state()
        assert_not_emergency(state)
        joints_map = state["joints"]
        profiles = self.jetson.profiles()
        pose = profiles.get("poses", {}).get(recipe.pose_name)
        if not isinstance(pose, dict):
            raise KeyError(f"pose not found in profiles: {recipe.pose_name}")
        pose_angles = pose.get("angles", {})
        if not isinstance(pose_angles, dict):
            raise ValueError(f"invalid pose format for '{recipe.pose_name}': missing angles mapping")
        validate_pose_angles_within_safety(recipe.pose_name, pose_angles, joints_map)

        pose_resp = self.jetson.apply_pose(recipe.pose_name, step_delay_ms=recipe.step_delay_ms)
        applied_pose = pose_resp.get("applied", {})

        clamped_refine = clamp_targets_by_safety(recipe.refine_targets, joints_map)
        executed_sequence: list[Dict[str, float]] = []
        if clamped_refine:
            self.jetson.move_many(clamped_refine, step_delay_ms=recipe.step_delay_ms)
            executed_sequence.append(clamped_refine)

        # Optional grasp/lift sequence after refine.
        for step in recipe.grasp_sequence:
            clamped_step = clamp_targets_by_safety(step, joints_map)
            self.jetson.move_many(clamped_step, step_delay_ms=recipe.step_delay_ms)
            executed_sequence.append(clamped_step)

        return PickResult(
            object_name=object_name,
            detection=detection,
            applied_pose=applied_pose,
            refined_targets=clamped_refine,
            executed_sequence=executed_sequence,
        )
