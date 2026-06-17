# Jetson PCA9685 Servo Control

Project mau de dieu khien PCA9685 va servo tu Jetson qua I2C (`/dev/i2c-1`).
Chi dung `adafruit_servokit` (blinka), khong con fallback sang `smbus2`.

## Cau truc thu muc

```text
jetson_pca9685_servo/
├── README.md
├── requirements.txt
├── src/
│   ├── __init__.py
│   ├── pca9685_controller.py
│   └── servo_demo.py
└── scripts/
    └── run_demo.sh
```

## 1) Dau day nhanh

- Jetson `SDA` -> PCA9685 `SDA`
- Jetson `SCL` -> PCA9685 `SCL`
- Jetson `3.3V` -> PCA9685 `VCC` (logic)
- Jetson `GND` -> PCA9685 `GND`
- Nguon servo 5V cap vao `V+` cua PCA9685, nho noi chung `GND` voi Jetson.

## 2) Cai dat

```bash
cd jetson_pca9685_servo
sudo apt update
sudo apt install -y i2c-tools python3-venv python3-smbus

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install Jetson.GPIO
```

Kiem tra I2C:

```bash
sudo i2cdetect -y -r 1
```

Neu thay `0x40` la PCA9685 da duoc nhan.

Luu y thu vien:

```bash
source .venv/bin/activate
pip install adafruit-circuitpython-servokit adafruit-blinka
```

Neu gap loi `No module named 'Jetson'`, cai lai:

```bash
source .venv/bin/activate
pip install Jetson.GPIO
```

## 3) Chay demo

```bash
cd jetson_pca9685_servo
bash scripts/run_demo.sh
```

Hoac:

```bash
cd jetson_pca9685_servo
source .venv/bin/activate
python -m src.servo_demo --channel 0 --address 0x40 --bus 1
```

## 4) API de model AI dieu khien khop

Chay API server:

```bash
cd jetson_pca9685_servo
bash scripts/run_api.sh
```

Web UI:

- Mo trinh duyet: `http://<jetson-ip>:8000/`
- UI co day du: move tung khop, release, move nhieu khop (qua pose), sweep test range, luu pose, xoa pose.
- Du lieu test/calibration duoc luu tai: `data/servo_profiles.json`

API endpoints:

- `GET /health` -> trang thai service
- `GET /joints` -> danh sach khop + state hien tai
- `POST /joints/{joint_name}/move` -> dieu khien 1 khop
- `POST /joints/move` -> dieu khien nhieu khop cung luc
- `POST /joints/{joint_name}/release`
- `POST /joints/release-all`
- `GET /profiles`
- `POST /poses`
- `POST /poses/{name}/apply`
- `DELETE /poses/{name}`
- `POST /joints/{joint_name}/sweep` (thu nghiem dai goc va luu calibration)

Vi du:

```bash
curl -X GET http://127.0.0.1:8000/joints
curl -X POST http://127.0.0.1:8000/joints/joint_0/move -H "Content-Type: application/json" -d '{"angle": 90}'
curl -X POST http://127.0.0.1:8000/joints/move -H "Content-Type: application/json" -d '{"targets":{"joint_0":45,"joint_1":120},"step_delay_ms":50}'
```

Map `joint -> channel` nam trong `src/config.py`, ban sua file nay theo robot that.

## 4.1) Toc do servo nen dat bao nhieu?

- Neu khong truyen `speed_dps`, he thong se de ServoKit dieu khien truc tiep (di theo toc do co khi tu nhien cua servo).
- Theo thong so pho bien:
  - SG90 ~ `0.12 s / 60deg` (xap xi `500 deg/s`, no-load, 4.8V).
  - MG996R ~ `0.17 s / 60deg` (xap xi `353 deg/s`, no-load, 4.8V), 6V co the nhanh hon.
- Thuc te robot co tai thuong chay cham hon rat nhieu. De an toan va giam giat:
  - bat dau voi `speed_dps` khoang `60-120`.
  - tay/canh nhe co the thu `120-180`.
  - khop tai nang nen de `40-90`.

## 5) Neu servo khong quay

Chay script chan doan de quet kenh va giu goc lau hon:

```bash
cd jetson_pca9685_servo
source .venv/bin/activate
python -m src.servo_diagnose --start 0 --end 15 --hold 2 --keep
```

Neu thay led kenh tren PCA nhap nhay ma servo khong quay:
- Kiem tra day signal servo cam dung kenh (S)
- Kiem tra nguon servo 5V vao `V+` (khong lay tu 3.3V cua Jetson)
- Noi chung `GND` cua nguon servo voi `GND` Jetson/PCA9685
- Thu doi xung: `--min-us 400 --max-us 2600`


bash -c 'source ~/.nvm/nvm.sh && nvm use 20 && node -v && npm run dev'