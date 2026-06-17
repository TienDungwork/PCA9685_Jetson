Hệ thống AI Điều khiển Cánh tay Robot 6DOF: Giải pháp Thao tác Gián tiếp Thời gian thực

Tóm tắt Điều hành

Tài liệu này trình bày về hệ thống AI điều khiển cánh tay robot 6 bậc tự do (6DOF) được phát triển bởi đội ngũ AI - Team 1 thuộc AT IN. Mục tiêu cốt lõi của hệ thống là thay thế sự hiện diện trực tiếp của con người trong các môi trường làm việc nguy hiểm bằng cách sử dụng robot mô phỏng cử động tay người theo thời gian thực. Bằng cách kết hợp giữa thị giác máy tính, trí tuệ nhân tạo (Pose AI) và kiến trúc điều khiển đa lớp, hệ thống cho phép giữ nguyên sự khéo léo của thao tác tay người trong khi loại bỏ hoàn toàn các rủi ro về sức khỏe và tính mạng.

1. Phân tích Bối cảnh và Giải pháp

Trong nhiều lĩnh vực công nghiệp, tồn tại những môi trường mà con người không nên tiếp xúc trực tiếp nhưng lại đòi hỏi sự khéo léo đặc thù của bàn tay người.

1.1. Các rủi ro trong môi trường làm việc truyền thống

* Môi trường khắc nghiệt: Nhiệt độ cao, bụi mịn và khí độc.
* Nguy cơ hóa chất: Tiếp xúc với các chất độc hại hoặc có tính ăn mòn cao.
* Rủi ro cơ khí: Các mối nguy từ máy móc và thiết bị nặng.
* Hạn chế của bảo hộ: Đồ bảo hộ nặng nề làm giảm sự linh hoạt và hiệu quả công việc.

1.2. Giải pháp thao tác gián tiếp (Hệ thống AT IN)

Hệ thống chuyển đổi từ thao tác trực tiếp sang thao tác gián tiếp với các ưu điểm vượt trội:

* An toàn tuyệt đối: Người vận hành làm việc trong phòng điều khiển an toàn.
* Thay thế tiếp xúc: AI và Robot thực hiện các tiếp xúc vật lý thay cho con người.
* Mô phỏng chính xác: Sử dụng camera quan sát để AI hiểu hành vi và điều khiển robot mô phỏng lại trong thời gian thực.

2. Kiến trúc Hệ thống Điều khiển Gián tiếp

Hệ thống được cấu thành từ ba trụ cột chính, phối hợp nhịp nhàng để chuyển đổi hình ảnh thành hành động cơ khí.

Thành phần	Chi tiết kỹ thuật	Chức năng
Nhận thức	Camera USB	Thu nhận hình ảnh tay người vận hành liên tục làm đầu vào cho mô hình AI.
Bộ não	Jetson Orin Nano & Pose AI	Phân tích khung xương, nhận diện vị trí các khớp (vai, khuỷu, cổ tay) theo thời gian thực.
Cơ khí	Cánh tay Robot 6DOF & Hệ điều khiển	Chuyển đổi dữ liệu hành vi thành góc quay động cơ, bắt chước chính xác cử động.

3. Cấu trúc Phần cứng và Sơ đồ Kết nối

3.1. Các khối chức năng phần cứng

1. Nhãn quan & Não bộ (Xử lý AI): Gồm Camera USB thu ảnh và Jetson Orin Nano để chạy mô hình Pose AI nặng.
2. Hệ thần kinh (Điều khiển trung gian): Sử dụng MCU (Arduino hoặc STM32) để giữ nhịp điều khiển và PCA9685 Servo Driver để tạo xung PWM ổn định.
3. Cơ bắp (Cơ cấu chấp hành): Cánh tay Robot 6 bậc tự do phản hồi chuyển động.
4. Trái tim & Khiên bảo vệ: Nguồn servo riêng biệt (6V 10A-15A) chống sụt áp và nút E-stop để dừng khẩn cấp bằng phần cứng.

3.2. Nguyên tắc kết nối và tối ưu tín hiệu

Để đảm bảo hệ thống vận hành ổn định và tránh nhiễu, sơ đồ kết nối tuân thủ các nguyên tắc:

* Nguyên tắc GND: Tất cả các thành phần (Jetson, MCU, PCA9685 và nguồn servo) phải có chung điểm nối đất (GND) để đồng bộ tín hiệu.
* Cách ly năng lượng: Đường nguồn (V+) của servo được tách biệt hoàn toàn với nguồn của bo mạch điều khiển nhằm tránh nhiễu và sụt áp gây reset hệ thống.
* Giao thức truyền thông: Jetson giao tiếp với MCU qua USB Serial/UART/I2C; MCU giao tiếp với Servo Driver qua I2C.

4. Luồng Xử lý AI: Từ Hình ảnh đến Chuyển động

Quá trình xử lý được thực hiện qua 5 bước nghiêm ngặt:

1. Thu ảnh: Camera ghi nhận hình ảnh thực tế của người vận hành.
2. Pose AI: Nhận diện tọa độ không gian của các khớp vai, khuỷu tay, cổ tay và bàn tay.
3. Joint Mapping (Lõi MVP): Chuyển đổi ý định thành tọa độ mục tiêu:
  * Tay đưa trái/phải \rightarrow Khớp J1.
  * Nâng/hạ cánh tay \rightarrow Khớp J2.
  * Co/duỗi khuỷu tay \rightarrow Khớp J3.
  * Nắm/mở bàn tay \rightarrow Gripper (Cơ cấu kẹp).
4. Safety Check: Kiểm duyệt tốc độ, giới hạn góc quay và kiểm tra mất dấu (tracking).
5. Execution: Điều khiển Servo di chuyển đến vị trí đã được xác thực an toàn.

5. Thiết kế An toàn: 3 Lớp Bảo vệ

Hệ thống được thiết kế với tư duy ưu tiên an toàn qua ba tầng phòng ngự:

* Lớp 1: Cách ly Phần cứng:
  * Sử dụng nguồn độc lập cho Servo để tránh sụt áp gây treo bo mạch xử lý.
  * Nút E-stop vật lý có khả năng cắt nguồn trực tiếp, độc lập hoàn toàn với phần mềm.
* Lớp 2: Vi điều khiển trung gian (Watchdog):
  * MCU trung gian duy trì nhịp tín hiệu. Nếu Jetson bị lag hoặc treo, MCU sẽ kích hoạt cơ chế can thiệp để giữ an toàn cho robot.
* Lớp 3: Quy tắc logic AI:
  * Clamping: Tự động giới hạn (Clamp) lệnh nếu vượt quá giới hạn góc hoặc tốc độ cho phép.
  * Tracking Failure: Khi mất dấu hoặc độ tin cậy của AI thấp, hệ thống sẽ giữ nguyên vị trí cũ hoặc tự động trả về vị trí Home.

6. Lộ trình Phát triển và Tầm nhìn

6.1. Lộ trình phát triển hệ thống

1. Nền tảng: Lắp ráp phần cứng cơ bản (Camera, Jetson, MCU, E-stop).
2. Tương tác vật lý: Tích hợp điều khiển bàn tay (mở/nắm Gripper) - Hoàn thành mục tiêu MVP.
3. Mượt mà & Ổn định: Triển khai thuật toán lọc nhiễu (Filter), giới hạn biên độ khớp, Watchdog và quy trình Home Pose.
4. Nâng cấp toàn diện: Tích hợp Động học ngược (IK), sử dụng 2 Camera Depth (chiều sâu) và Servo có phản hồi (Feedback).

6.2. Triết lý và Tầm nhìn

Tầm nhìn của dự án không dừng lại ở việc thay thế con người, mà là tạo ra một "cánh tay nối dài" an toàn:

"Chúng tôi không chế tạo robot để thay thế con người. Chúng tôi tạo ra hệ thống để đưa robot vào những nơi nguy hiểm nhất, trả con người về vùng an toàn."

Hệ thống hiện tại đảm bảo mô phỏng thao tác chính xác với độ trễ thấp, kiến trúc cách ly an toàn và sẵn sàng mở rộng lên các tiêu chuẩn công nghiệp cao hơn như ROS 2 và Depth AI.
