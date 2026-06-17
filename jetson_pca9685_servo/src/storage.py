from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Dict


class ProfileStore:
    def __init__(self, path: str = "data/servo_profiles.json"):
        self.path = Path(path)
        self._lock = Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.store_dir = self.path.parent / "profiles"
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.section_files = {
            "poses": self.store_dir / "poses.json",
            "calibrations": self.store_dir / "calibrations.json",
            "layouts": self.store_dir / "layouts.json",
            "settings": self.store_dir / "settings.json",
            "runtime_pose": self.store_dir / "runtime_pose.json",
        }
        self.default_settings = {
            "default_move_speed_dps": 30.0,
            "startup_speed_dps": 30.0,
            "startup_pose_name": "",
            "pre_release_pose_name": "",
            "startup_apply_on_boot": False,
            "startup_max_delta_deg": 10.0,
            "joint_speed_dps": {},
            "joint_speed_profile": {},
            "pose_sync_groups": {},
            "pose_sync_threaded": False,
        }
        self._bootstrap_from_legacy_if_needed()
        self._ensure_sections_exist()
        self._sync_legacy_snapshot()

    def _bootstrap_from_legacy_if_needed(self) -> None:
        has_split = any(fp.exists() for fp in self.section_files.values())
        if has_split:
            return
        if self.path.exists():
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            self._write_section("poses", data.get("poses", {}))
            self._write_section("calibrations", data.get("calibrations", {}))
            self._write_section("layouts", data.get("layouts", {}))
            settings = dict(self.default_settings)
            settings.update(data.get("settings", {}))
            self._write_section("settings", settings)
            self._write_section("runtime_pose", data.get("runtime_pose", {"joints": {}}))

    def _ensure_sections_exist(self) -> None:
        if not self.section_files["poses"].exists():
            self._write_section("poses", {})
        if not self.section_files["calibrations"].exists():
            self._write_section("calibrations", {})
        if not self.section_files["layouts"].exists():
            self._write_section("layouts", {})
        if not self.section_files["settings"].exists():
            self._write_section("settings", dict(self.default_settings))
        if not self.section_files["runtime_pose"].exists():
            self._write_section("runtime_pose", {"joints": {}, "updated_at": self._now_iso()})

    def _read_section(self, section: str) -> Dict[str, Any]:
        fp = self.section_files[section]
        with fp.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if section == "settings":
            merged = dict(self.default_settings)
            merged.update(data or {})
            return merged
        if section == "layouts":
            normalized: Dict[str, Any] = {}
            for name, layout in (data or {}).items():
                if not isinstance(layout, dict):
                    continue
                item = dict(layout)
                if "start_angle" in item and "done_angle" in item:
                    try:
                        a = float(item["start_angle"])
                        b = float(item["done_angle"])
                        item["min_angle"] = min(a, b)
                        item["max_angle"] = max(a, b)
                    except (TypeError, ValueError):
                        pass
                normalized[name] = item
            return normalized
        return dict(data or {})

    def _write_section(self, section: str, value: Dict[str, Any]) -> None:
        fp = self.section_files[section]
        with fp.open("w", encoding="utf-8") as f:
            json.dump(value, f, indent=2, ensure_ascii=True)

    def _sync_legacy_snapshot(self) -> None:
        snapshot = {
            "poses": self._read_section("poses"),
            "calibrations": self._read_section("calibrations"),
            "layouts": self._read_section("layouts"),
            "settings": self._read_section("settings"),
            "runtime_pose": self._read_section("runtime_pose"),
        }
        with self.path.open("w", encoding="utf-8") as f:
            json.dump(snapshot, f, indent=2, ensure_ascii=True)

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def get_all(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "poses": self._read_section("poses"),
                "calibrations": self._read_section("calibrations"),
                "layouts": self._read_section("layouts"),
                "settings": self._read_section("settings"),
                "runtime_pose": self._read_section("runtime_pose"),
            }

    def save_pose(self, name: str, angles: Dict[str, float], metadata: Dict[str, Any] | None = None) -> Dict[str, Any]:
        with self._lock:
            poses = self._read_section("poses")
            now = self._now_iso()
            entry = poses.get(name, {})
            created_at = entry.get("created_at", now)
            poses[name] = {
                "angles": angles,
                "metadata": metadata or {},
                "created_at": created_at,
                "updated_at": now,
            }
            self._write_section("poses", poses)
            self._sync_legacy_snapshot()
            return poses[name]

    def delete_pose(self, name: str) -> bool:
        with self._lock:
            poses = self._read_section("poses")
            if name not in poses:
                return False
            del poses[name]
            self._write_section("poses", poses)
            self._sync_legacy_snapshot()
            return True

    def save_calibration(
        self,
        joint_name: str,
        min_angle: float,
        max_angle: float,
        notes: str = "",
    ) -> Dict[str, Any]:
        with self._lock:
            calibrations = self._read_section("calibrations")
            calibrations[joint_name] = {
                "min_angle": float(min_angle),
                "max_angle": float(max_angle),
                "notes": notes,
                "updated_at": self._now_iso(),
            }
            self._write_section("calibrations", calibrations)
            self._sync_legacy_snapshot()
            return calibrations[joint_name]

    def save_layout(
        self,
        joint_name: str,
        start_angle: float,
        done_angle: float,
        enabled: bool = True,
    ) -> Dict[str, Any]:
        with self._lock:
            layouts = self._read_section("layouts")
            low = min(float(start_angle), float(done_angle))
            high = max(float(start_angle), float(done_angle))
            layouts[joint_name] = {
                "start_angle": float(start_angle),
                "done_angle": float(done_angle),
                "min_angle": low,
                "max_angle": high,
                "enabled": bool(enabled),
                "updated_at": self._now_iso(),
            }
            self._write_section("layouts", layouts)
            calibrations = self._read_section("calibrations")
            calibrations[joint_name] = {
                "min_angle": low,
                "max_angle": high,
                "enabled": bool(enabled),
                "notes": "auto-synced from layout",
                "updated_at": self._now_iso(),
            }
            self._write_section("calibrations", calibrations)
            self._sync_legacy_snapshot()
            return layouts[joint_name]

    def set_layout_enabled(self, joint_name: str, enabled: bool) -> Dict[str, Any]:
        with self._lock:
            layouts = self._read_section("layouts")
            if joint_name not in layouts:
                raise KeyError(f"layout not found for joint: {joint_name}")
            layouts[joint_name]["enabled"] = bool(enabled)
            layouts[joint_name]["updated_at"] = self._now_iso()
            self._write_section("layouts", layouts)
            low = float(layouts[joint_name].get("min_angle", 0.0))
            high = float(layouts[joint_name].get("max_angle", 0.0))
            calibrations = self._read_section("calibrations")
            calibrations[joint_name] = {
                "min_angle": low,
                "max_angle": high,
                "enabled": bool(enabled),
                "notes": f"auto-synced from layout (enabled={bool(enabled)})",
                "updated_at": self._now_iso(),
            }
            self._write_section("calibrations", calibrations)
            self._sync_legacy_snapshot()
            return layouts[joint_name]

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            return self._read_section("settings")

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            settings = self._read_section("settings")
            settings.update(updates)
            self._write_section("settings", settings)
            self._sync_legacy_snapshot()
            return settings

    def get_runtime_pose(self) -> Dict[str, Any]:
        with self._lock:
            return self._read_section("runtime_pose")

    def save_runtime_pose(self, joints: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        with self._lock:
            payload = {
                "joints": joints,
                "updated_at": self._now_iso(),
            }
            self._write_section("runtime_pose", payload)
            self._sync_legacy_snapshot()
            return payload
