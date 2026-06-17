# Run robot arm camera teleoperation app (Jetson)

```bash
cd /home/atin/dungnt/innovation
bash run_app.sh
```

Or manually:

```bash
source /home/atin/DUY/bin/activate
export PYTHONPATH="/home/atin/dungnt/innovation/docs/pose/_____duymmpose:/home/atin/dungnt/innovation"
export DISPLAY="${DISPLAY:-:0}"
python3 main.py
```

Integration smoke test (no GUI):

```bash
bash tests/run_integration_hw.sh
```