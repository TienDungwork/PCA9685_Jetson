from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List

import yaml

DEFAULT_OBJECT_ALIASES: Dict[str, List[str]] = {
    "bottle": [
        "bottle",
        "chai",
        "cai chai",
        "chai nuoc",
        "lo thuoc",
        "lo thuoc cam",
        "hop thuoc",
    ],
    "cup": [
        "cup",
        "coc",
        "cai coc",
        "ly",
        "cai ly",
        "chen",
    ],
}


def fold_vi_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in normalized if unicodedata.category(ch) != "Mn")


def normalize_command_text(text: str) -> str:
    lowered = fold_vi_accents(text.strip().lower())
    cleaned = re.sub(r"[^\w\s]", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def load_object_aliases(path: str, available_objects: List[str]) -> Dict[str, List[str]]:
    file_path = Path(path)
    aliases: Dict[str, List[str]] = {}
    if file_path.exists():
        raw = yaml.safe_load(file_path.read_text(encoding="utf-8")) or {}
        objects_raw = raw.get("objects", {}) if isinstance(raw, dict) else {}
        if isinstance(objects_raw, dict):
            for object_name, phrases in objects_raw.items():
                if not isinstance(phrases, list):
                    continue
                cleaned = [normalize_command_text(str(phrase)) for phrase in phrases if str(phrase).strip()]
                cleaned = [phrase for phrase in cleaned if phrase]
                if cleaned:
                    aliases[str(object_name)] = cleaned

    for object_name in available_objects:
        aliases.setdefault(object_name, [normalize_command_text(object_name)])

    for object_name, phrases in DEFAULT_OBJECT_ALIASES.items():
        if object_name not in aliases:
            aliases[object_name] = [normalize_command_text(p) for p in phrases]
        else:
            existing = set(aliases[object_name])
            for phrase in phrases:
                normalized = normalize_command_text(phrase)
                if normalized and normalized not in existing:
                    aliases[object_name].append(normalized)
                    existing.add(normalized)
    return aliases


def _first_keyword(text: str, keywords: List[str]) -> str:
    for keyword in sorted(keywords, key=len, reverse=True):
        if keyword and keyword in text:
            return keyword
    return ""


def _match_action(text: str, action_keywords: Dict[str, List[str]]) -> tuple[str, str]:
    best_action = "unknown"
    best_keyword = ""
    best_len = 0
    for action, keywords in action_keywords.items():
        keyword = _first_keyword(text, keywords)
        if keyword and len(keyword) > best_len:
            best_action = action
            best_keyword = keyword
            best_len = len(keyword)
    return best_action, best_keyword


def _match_object(text: str, object_aliases: Dict[str, List[str]]) -> tuple[str | None, str]:
    best_object: str | None = None
    best_keyword = ""
    best_len = 0
    for object_name, aliases in object_aliases.items():
        keyword = _first_keyword(text, aliases)
        if keyword and len(keyword) > best_len:
            best_object = object_name
            best_keyword = keyword
            best_len = len(keyword)
    return best_object, best_keyword


def parse_vi_command(
    raw_text: str,
    available_objects: List[str],
    object_aliases: Dict[str, List[str]] | None = None,
) -> Dict[str, Any]:
    text = normalize_command_text(raw_text)
    aliases = object_aliases or load_object_aliases("", available_objects)

    if not text:
        return {
            "intent": "unknown",
            "action": "unknown",
            "object_name": None,
            "message_vi": "Yeu cau trong. Vi du: 'Gap cho toi lo thuoc' hoac 'Nhat cai chai'.",
            "matched_keywords": [],
        }

    action_keywords: Dict[str, List[str]] = {
        "release": [
            "tha ra",
            "bo kep",
            "nha ra",
            "nha kep",
            "mo kep",
            "mo gap",
            "tha",
            "bo",
            "nha",
        ],
        "pick": [
            "nhat",
            "gap",
            "kep",
            "lay",
            "gom",
            "gom lai",
            "cho toi",
            "dua toi",
            "dua cho toi",
            "giup toi",
            "cam",
            "mang",
            "lay giup",
            "gap giup",
            "nhat giup",
        ],
        "stop": ["dung", "tam dung", "huy", "cancel", "stop"],
        "list": ["liet ke", "danh sach", "co gi", "list"],
    }
    normalized_actions = {
        action: [normalize_command_text(keyword) for keyword in keywords]
        for action, keywords in action_keywords.items()
    }

    matched_action, matched_action_keyword = _match_action(text, normalized_actions)
    matched_object, matched_object_keyword = _match_object(text, aliases)

    if matched_action == "unknown" and matched_object:
        matched_action = "pick"
        if not matched_action_keyword:
            matched_action_keyword = matched_object_keyword

    matched_keywords = [k for k in [matched_action_keyword, matched_object_keyword] if k]

    if matched_action == "pick":
        if matched_object:
            return {
                "intent": "pick_object",
                "action": "pick",
                "object_name": matched_object,
                "message_vi": f"Da hieu yeu cau gap/nhat: '{matched_object}'.",
                "matched_keywords": matched_keywords,
            }
        return {
            "intent": "pick_missing_object",
            "action": "pick",
            "object_name": None,
            "message_vi": (
                "Da hieu hanh dong gap/nhat nhung chua thay ten vat the. "
                "Vi du: lo thuoc, cai chai, coc, cup."
            ),
            "matched_keywords": matched_keywords,
        }

    if matched_action == "release":
        return {
            "intent": "release",
            "action": "release",
            "object_name": matched_object,
            "message_vi": "Da hieu yeu cau nha/mo kep. Chi dieu khien CH_5 ve goc nha.",
            "matched_keywords": matched_keywords,
        }

    if matched_action == "stop":
        return {
            "intent": "stop",
            "action": "stop",
            "object_name": None,
            "message_vi": "Da hieu yeu cau dung/tam dung thao tac.",
            "matched_keywords": matched_keywords,
        }

    if matched_action == "list":
        return {
            "intent": "list_objects",
            "action": "list",
            "object_name": None,
            "message_vi": f"Danh sach vat the: {', '.join(sorted(available_objects))}.",
            "matched_keywords": matched_keywords,
        }

    return {
        "intent": "unknown",
        "action": "unknown",
        "object_name": matched_object,
        "message_vi": (
            "Chua hieu ro yeu cau. Thu: 'Gap lo thuoc', 'Nhat cai chai', "
            "'Gap cho toi coc', 'Nha kep', 'Liet ke vat the'."
        ),
        "matched_keywords": matched_keywords,
    }
