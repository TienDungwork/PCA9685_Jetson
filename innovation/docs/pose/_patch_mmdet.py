"""Patch mmdet mmcv version upper bound for mmcv 2.2.0."""
import pathlib
import site

candidates = []
for sp in site.getsitepackages():
    p = pathlib.Path(sp) / "mmdet" / "__init__.py"
    if p.exists():
        candidates.append(p)

if not candidates:
    raise SystemExit("mmdet not found")

p = candidates[0]
text = p.read_text(encoding="utf-8")
text = text.replace("mmcv_maximum_version = '2.2.0'", "mmcv_maximum_version = '2.3.0'")
p.write_text(text, encoding="utf-8")
print("patched", p)
