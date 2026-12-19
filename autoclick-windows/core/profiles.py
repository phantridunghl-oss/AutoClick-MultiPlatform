from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .models import AppConfig

DEFAULT_PROFILE_NAMES = ("Profile 1", "Profile 2", "Profile 3")


class ProfileManager:
    """Manages multiple named AppConfig profiles persisted to JSON."""

    def __init__(self, storage_path: Optional[Path] = None) -> None:
        self.storage_path = storage_path or (Path.home() / ".autoclicker_pro" / "profiles.json")
        self.active_profile: str = DEFAULT_PROFILE_NAMES[0]
        self.profiles: Dict[str, AppConfig] = {}
        self.load()

    def _ensure_defaults(self) -> None:
        if not self.profiles:
            for name in DEFAULT_PROFILE_NAMES:
                self.profiles[name] = AppConfig()
        if self.active_profile not in self.profiles:
            self.active_profile = next(iter(self.profiles.keys()))

    def load(self) -> None:
        self.profiles = {}
        if self.storage_path.exists():
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                raw_profiles = raw.get("profiles", {})
                if isinstance(raw_profiles, dict):
                    for name, cfg_dict in raw_profiles.items():
                        if isinstance(name, str) and name.strip() and isinstance(cfg_dict, dict):
                            self.profiles[name.strip()] = AppConfig.from_dict(cfg_dict)
                active = raw.get("active_profile", "")
                if isinstance(active, str) and active in self.profiles:
                    self.active_profile = active
            except Exception:
                self.profiles = {}
        self._ensure_defaults()

    def save(self) -> None:
        self._ensure_defaults()
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "active_profile": self.active_profile,
            "profiles": {name: cfg.normalize().to_dict() for name, cfg in self.profiles.items()},
        }
        self.storage_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def list_names(self) -> List[str]:
        self._ensure_defaults()
        return list(self.profiles.keys())

    def get_active_name(self) -> str:
        self._ensure_defaults()
        return self.active_profile

    def get_active_index(self) -> int:
        names = self.list_names()
        try:
            return names.index(self.active_profile)
        except ValueError:
            return 0

    def get_active_config(self) -> AppConfig:
        self._ensure_defaults()
        return AppConfig.from_dict(self.profiles[self.active_profile].to_dict())

    def save_profile(self, name: str, cfg: AppConfig) -> None:
        clean = name.strip()
        if not clean:
            return
        self.profiles[clean] = AppConfig.from_dict(cfg.to_dict())
        self.active_profile = clean
        self.save()

    def create_profile(self, name: str, cfg: Optional[AppConfig] = None) -> str:
        clean = name.strip()
        if not clean:
            raise ValueError("Tên profile không được để trống.")
        if clean in self.profiles:
            raise ValueError(f"Profile '{clean}' đã tồn tại.")
        self.profiles[clean] = AppConfig.from_dict(cfg.to_dict()) if cfg else AppConfig()
        self.active_profile = clean
        self.save()
        return clean

    def rename_profile(self, old_name: str, new_name: str) -> str:
        clean_new = new_name.strip()
        if not clean_new:
            raise ValueError("Tên profile mới không được để trống.")
        if old_name not in self.profiles:
            raise KeyError(f"Không tìm thấy profile '{old_name}'.")
        if clean_new != old_name and clean_new in self.profiles:
            raise ValueError(f"Profile '{clean_new}' đã tồn tại.")
        if clean_new == old_name:
            return clean_new

        rebuilt: Dict[str, AppConfig] = {}
        for k, v in self.profiles.items():
            rebuilt[clean_new if k == old_name else k] = v
        self.profiles = rebuilt
        if self.active_profile == old_name:
            self.active_profile = clean_new
        self.save()
        return clean_new

    def delete_profile(self, name: str) -> str:
        if len(self.profiles) <= 1:
            raise ValueError("Không thể xóa profile cuối cùng.")
        if name not in self.profiles:
            raise KeyError(f"Không tìm thấy profile '{name}'.")
        del self.profiles[name]
        if self.active_profile == name:
            self.active_profile = next(iter(self.profiles.keys()))
        self.save()
        return self.active_profile

    def switch_to(self, name: str) -> AppConfig:
        if name not in self.profiles:
            raise KeyError(f"Không tìm thấy profile '{name}'.")
        self.active_profile = name
        self.save()
        return self.get_active_config()

    def switch_by_index(self, index: int) -> Optional[Tuple[str, AppConfig]]:
        names = self.list_names()
        if 0 <= index < len(names):
            target = names[index]
            return target, self.switch_to(target)
        return None
