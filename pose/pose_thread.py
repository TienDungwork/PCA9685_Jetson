"""PoseThread: suy luận RTMW-L 256x192 — vai, cánh tay, ngón tay + góc khuỷu."""

from __future__ import annotations

import cv2
import numpy as np
from PyQt5.QtCore import QThread

from arm_visualizer import draw_arms_hands_and_angles
from utils import (
    FpsCounter,
    LatestFrameQueue,
    ProcessedFrame,
    detect_person_bboxes,
    draw_status_overlay,
    get_device_label,
    select_nearest_person_bbox,
)

# Chỉ nhận diện 1 người gần nhất (bbox lớn nhất trên frame)
SINGLE_NEAREST_PERSON = True
BBOX_THR = 0.3
NMS_THR = 0.3
KPT_THR = 0.5


class PoseThread(QThread):
    """Luồng nhận frame thô, chạy MMPose RTMW-L, vẽ skeleton và đưa ra queue."""

    def __init__(
        self,
        input_queue: LatestFrameQueue,
        output_queue: LatestFrameQueue,
        inferencer,
        device,
        robot_controller=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.input_queue = input_queue
        self.output_queue = output_queue
        self.inferencer = inferencer
        self.device = device
        self.robot_controller = robot_controller
        self.device_label = get_device_label(device)
        self._stop_flag = False
        self._fps_counter = FpsCounter()

    def stop(self) -> None:
        """Yêu cầu dừng thread an toàn."""
        self._stop_flag = True

    def _run_inference(self, frame_bgr: np.ndarray):
        """Chạy suy luận trên một frame BGR, trả về (ảnh, số người, góc khuỷu)."""
        if not SINGLE_NEAREST_PERSON:
            vis, count = self._run_inference_all_persons(frame_bgr)
            return vis, count, {}, None

        from mmpose.apis.inference import inference_topdown

        all_bboxes = detect_person_bboxes(
            self.inferencer,
            frame_bgr,
            bbox_thr=BBOX_THR,
            nms_thr=NMS_THR,
        )
        nearest = select_nearest_person_bbox(all_bboxes)
        if nearest is None:
            return frame_bgr.copy(), 0, {}, None

        # Chỉ pose cho 1 người gần nhất
        pose_results = inference_topdown(
            self.inferencer.model,
            frame_bgr,
            bboxes=nearest[None, :4],
        )
        if not pose_results:
            return frame_bgr.copy(), 0, {}, None

        sample = pose_results[0]
        kpts = sample.pred_instances.keypoints[0]
        scores = sample.pred_instances.keypoint_scores[0]

        draw_result = draw_arms_hands_and_angles(
            frame_bgr,
            kpts,
            scores,
            kpt_thr=KPT_THR,
        )

        if self.robot_controller is not None and draw_result.active_arm is not None:
            self.robot_controller.update_from_pose(
                draw_result.angles,
                kpts,
                scores,
                frame_bgr.shape[1],
                active_arm=draw_result.active_arm,
            )

        return draw_result.image, 1, draw_result.joint_angles, draw_result.active_arm

    def _run_inference_all_persons(self, frame_bgr: np.ndarray):
        """Suy luận tất cả người (fallback nếu tắt SINGLE_NEAREST_PERSON)."""
        result_gen = self.inferencer(
            frame_bgr,
            return_vis=True,
            show=False,
            draw_bbox=False,
            kpt_thr=KPT_THR,
            radius=3,
            thickness=2,
            skeleton_style="mmpose",
        )
        result = next(result_gen)

        vis_list = result.get("visualization") or []
        if vis_list and vis_list[0] is not None:
            vis_bgr = cv2.cvtColor(vis_list[0], cv2.COLOR_RGB2BGR)
        else:
            vis_bgr = frame_bgr.copy()

        preds = result.get("predictions", [[]])
        person_count = len(preds[0]) if preds and preds[0] else 0
        return vis_bgr, person_count

    def run(self) -> None:
        print("[PoseThread] RTMW-L 256x192 — single nearest person, dual-arm pose.")

        while not self._stop_flag:
            frame = self.input_queue.get_latest(timeout=0.05)
            if frame is None:
                continue

            try:
                vis_bgr, person_count, joint_angles, active_arm = self._run_inference(frame)
            except Exception as exc:
                print(f"[PoseThread] Inference error: {exc}")
                vis_bgr = frame.copy()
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
                single_person=SINGLE_NEAREST_PERSON,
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
                    "robot_status": (
                        self.robot_controller.status if self.robot_controller else None
                    ),
                },
            )
            self.output_queue.put_latest(packet)

        print("[PoseThread] Stopped.")
