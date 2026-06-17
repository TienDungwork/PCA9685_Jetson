Tạo một ứng dụng web sử dụng Three.js để mô phỏng cánh tay robot servo 3D.

Yêu cầu:

Robot có 6 servo:

CH0: Base Yaw
- Xoay toàn bộ đế quanh trục Z
- Giới hạn: -180° đến 180°

CH1: Shoulder
- Khớp vai
- Quay trong mặt phẳng dọc
- Giới hạn: 0° đến 180°

CH2: Elbow
- Khớp khuỷu
- Giới hạn: 0° đến 180°

CH3: Wrist Roll
- Xoay cổ tay quanh trục dọc của cánh tay
- Giới hạn: -180° đến 180°

CH4: Wrist Pitch
- Hất cổ tay lên xuống
- Giới hạn: -90° đến 90°

CH5: Gripper
- Độ mở của kẹp
- 0 = đóng hoàn toàn
- 100 = mở hoàn toàn

Mô hình robot:

Base:
- Hình trụ màu đen
- Cao 20mm
- Bán kính 30mm

Link1 (Shoulder):
- Dài 120mm
- Hộp chữ nhật màu đen

Link2 (Elbow):
- Dài 120mm
- Hộp chữ nhật màu đen

Link3 (Wrist):
- Dài 60mm
- Hộp chữ nhật màu đen

Gripper:
- Hai ngón kẹp
- Mở đóng theo CH5

Yêu cầu kỹ thuật:

1. Dùng Three.js ES Module.
2. Có OrbitControls.
3. Có GridHelper.
4. Có AxesHelper.
5. Nền màu xám nhạt.
6. Hiển thị trục tọa độ XYZ.

7. Dùng dat.GUI hoặc lil-gui tạo slider:

CH0
CH1
CH2
CH3
CH4
CH5

8. Robot phải được xây dựng bằng cấu trúc hierarchy:

Base
 └── Shoulder
      └── Elbow
           └── WristRoll
                └── WristPitch
                     └── Gripper

9. Khi thay đổi slider:
- Robot cập nhật realtime 60 FPS.
- Các khớp quay đúng theo hierarchy.

10. Hiển thị tọa độ đầu kẹp:

X:
Y:
Z:

11. Tính Forward Kinematics bằng Three.js matrixWorld.

12. Hiển thị một quả cầu đỏ tại TCP (Tool Center Point).

13. Hiển thị:
- Góc từng servo
- Vị trí TCP

14. Tổ chức code thành:

index.html
main.js
robot.js

15. Code phải chạy trực tiếp bằng:

npm install
npm run dev

với Vite.

Mục tiêu:
Tạo mô phỏng giống một cánh tay robot servo DIY dùng MG996R và PCA9685 với 5 bậc tự do + gripper, tương tự các tay robot desktop trong phòng thí nghiệm và giáo dục STEM.