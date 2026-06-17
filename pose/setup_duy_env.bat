@echo off
REM Setup OpenMMLab stack for RTMW-L Pose Project
REM KHONG cai lai torch/torchvision — giu nguyen CUDA stack cua ban.
REM Usage: setup_duy_env.bat [conda_env_name]
REM        Neu khong truyen ten env, dung CONDA_DEFAULT_ENV hoac "duy".

setlocal EnableDelayedExpansion

set "ENV_NAME=%~1"
if "%ENV_NAME%"=="" (
    if defined CONDA_DEFAULT_ENV (
        set "ENV_NAME=%CONDA_DEFAULT_ENV%"
    ) else (
        set "ENV_NAME=duy"
    )
)

echo === OpenMMLab setup (env: %ENV_NAME%) — khong doi torch/cuda ===

call conda activate %ENV_NAME%
if errorlevel 1 (
    echo Failed to activate conda env "%ENV_NAME%"
    exit /b 1
)

cd /d "%~dp0"

echo.
echo [1/5] Kiem tra PyTorch hien co...
python -c "import torch; v=torch.__version__; cu=torch.version.cuda or 'cpu'; print('  torch', v, '| cuda', torch.cuda.is_available(), '| cuda_ver', cu)"
if errorlevel 1 (
    echo PyTorch chua duoc cai. Hay cai torch truoc, roi chay lai script nay.
    exit /b 1
)

echo.
echo [2/5] Giu numpy 1.x (tranh xung dot torch 2.1) + mmengine + openmim...
pip install "numpy<2"
pip install mmengine openmim

echo.
echo [3/5] mmcv 2.2.0 (wheel tuong thich torch hien co qua mim)...
mim install "mmcv==2.2.0"
if errorlevel 1 (
    echo mim that bai — thu cai wheel theo torch/cuda/python...
    python -c "import sys, torch, subprocess; tv='.'.join(torch.__version__.split('+')[0].split('.')[:2]); cu=torch.version.cuda; tag='cu'+cu.replace('.','') if cu else 'cpu'; py=f'cp{sys.version_info.major}{sys.version_info.minor}'; url=f'https://download.openmmlab.com/mmcv/dist/{tag}/torch{tv}/mmcv-2.2.0-{py}-{py}-win_amd64.whl'; print('  wheel:', url); subprocess.check_call([sys.executable, '-m', 'pip', 'install', url])"
    if errorlevel 1 exit /b 1
)

echo.
echo [4/5] mmdet + mmpose (bo qua chumpy — khong can cho RTMW inference)...
pip install mmdet
pip install mmpose --no-deps
pip install json-tricks munkres xtcocotools

echo.
echo [5/5] Patch mmdet cho mmcv 2.2.0...
python _patch_mmdet.py

echo.
echo [optional] PyQt5 tu requirements.txt...
pip install "PyQt5>=5.15.0" "numpy>=1.23.0,<2"

echo.
python -c "import mmcv, mmdet, mmpose, mmengine; print('OK:', 'mmcv', mmcv.__version__, '| mmdet', mmdet.__version__, '| mmpose', mmpose.__version__)"

echo.
echo Done. Test:  python test_run.py
echo Run app: python main.py
echo.
endlocal
