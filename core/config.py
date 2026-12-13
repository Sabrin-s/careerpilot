"""Loads config.yaml and .env (or Streamlit secrets)."""
import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def env(name: str, default: str = "") -> str:
    """Read a setting from environment, falling back to Streamlit secrets."""
    val = os.getenv(name)
    if val:
        return val
    try:  # Streamlit Community Cloud stores keys in st.secrets
        import streamlit as st
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return default


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    cfg.setdefault("priority_cities", [])
    return cfg


def all_cities(cfg: dict) -> list[str]:
    out = []
    for cities in cfg.get("cities", {}).values():
        out.extend(cities)
    return out


def track_cities(cfg: dict, track: str) -> list[str]:
    c = (cfg.get("tracks", {}).get(track) or {}).get("cities", "all")
    return all_cities(cfg) if c in (None, "all") else list(c)


def track_roles(cfg: dict, track: str) -> list[str]:
    return list((cfg.get("tracks", {}).get(track) or {}).get("roles", []))


def all_roles(cfg: dict) -> list[str]:
    return list(dict.fromkeys(r for t in cfg.get("tracks", {}) for r in track_roles(cfg, t)))


def city_state(cfg: dict) -> dict[str, str]:
    return {c: state for state, cities in cfg.get("cities", {}).items() for c in cities}
