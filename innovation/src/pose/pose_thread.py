"""Pose inference thread — RTMPose whole-body."""

from __future__ import annotations

from PyQt5.QtCore import QThread

from src.camera.stream import ProcessedFrame
from src.config_loader import get_config
from src.pose.inference import (
    detect_person_bboxes,
    get_device_label,
    run_gpu_inference,
    select_nearest_person_bbox,
)
from src.pose.overlay import FpsCounter, draw_status_overlay
from src.pose.visualizer import draw_arms_hands_and_angles


class PoseThread(QThread):
    def __init__(self, input_queue, output_queue, inferencer, device, robot_controller=None, parent=None) -> None:
        super().__init__(parent)
        self.input_queue = input_queue
        self.output_queue = output_queue
        self.inferencer = inferencer
        self.device = device
        self.robot_controller = robot_controller
        self.device_label = get_device_label(device)
        self._stop_flag = False
        self._fps_counter = FpsCounter()
        cfg = get_config()
        self._kpt_thr = cfg.min_kpt_score
        self._det_interval = cfg.det_interval
        self._bbox_thr = cfg.bbox_thr
        self._nms_thr = cfg.nms_thr
        self._frame_idx = 0
        self._cached_bbox = None

    def stop(self) -> None:
        self._stop_flag = True

    def _resolve_bbox(self, frame_bgr):
        self._frame_idx += 1
        run_det = self._cached_bbox is None or self._frame_idx % self._det_interval == 0
        if run_det:
            all_bboxes = detect_person_bboxes(
                self.inferencer, frame_bgr, bbox_thr=self._bbox_thr, nms_thr=self._nms_thr
            )
            nearest = select_nearest_person_bbox(all_bboxes)
            self._cached_bbox = nearest
        return self._cached_bbox

    def _run_inference(self, frame_bgr):
        from mmpose.apis.inference import inference_topdown

        nearest = self._resolve_bbox(frame_bgr)
        if nearest is None:
            return frame_bgr, 0, {}, None

        # RTMPose SimCC head requires FP32; autocast FP16 causes Float/Half mismatch.
        pose_results = run_gpu_inference(
            self.device,
            lambda: inference_topdown(self.inferencer.model, frame_bgr, bboxes=nearest[None, :4]),
            allow_fp16=False,
        )
        if not pose_results:
            self._cached_bbox = None
            return frame_bgr, 0, {}, None

        sample = pose_results[0]
        kpts = sample.pred_instances.keypoints[0]
        scores = sample.pred_instances.keypoint_scores[0]
        draw_result = draw_arms_hands_and_angles(frame_bgr, kpts, scores, kpt_thr=self._kpt_thr)

        if self.robot_controller is not None and draw_result.active_arm is not None:
            self.robot_controller.update_from_pose(
                draw_result.angles,
                kpts,
                scores,
                frame_bgr.shape[1],
                active_arm=draw_result.active_arm,
            )

        return draw_result.image, 1, draw_result.joint_angles, draw_result.active_arm

    def run(self) -> None:
        while not self._stop_flag:
            frame = self.input_queue.get_latest(timeout=0.05)
            if frame is None:
                continue
            try:
                vis_bgr, person_count, joint_angles, active_arm = self._run_inference(frame)
            except Exception as exc:
                print(f"[PoseThread] Inference error: {exc}")
                vis_bgr = frame
                person_count = 0
                joint_angles = {}
                active_arm = None

            fps = self._fps_counter.tick()
            h, w = vis_bgr.shape[:2]
            vis_bgr = draw_status_overlay(
                vis_bgr,
                fps=fps,
                device_label=self.device_label,
                person_count=person_count,
                joint_angles=joint_angles,
                active_arm=active_arm,
            )
            packet = ProcessedFrame(
                image=vis_bgr,
                fps=fps,
                person_count=person_count,
                frame_width=w,
                frame_height=h,
                device_label=self.device_label,
                extra={
                    "joint_angles": joint_angles,
                    "active_arm": active_arm,
                    "robot_status": self.robot_controller.status if self.robot_controller else None,
                },
            )
            self.output_queue.put_latest(packet)
