#!/usr/bin/env python3
"""Locate the local clone of the STL hackathon GRID data repository.

The data repository is licensed for hackathon use only and must never be
committed or redistributed, so it lives OUTSIDE this project. Resolution order:
1. STL_DATA_DIR environment variable
2. ../stl-hackathon-2026-grid-starter relative to this project
"""
import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_RELATIVE = Path("..") / "stl-hackathon-2026-grid-starter"


def stl_data_dir():
    env = os.environ.get("STL_DATA_DIR")
    if env:
        return Path(env)
    return (PROJECT_DIR / DEFAULT_RELATIVE).resolve()


def meta_dir():
    return stl_data_dir() / "meta"


def feed_dir():
    return stl_data_dir() / "lol"


def data_ok():
    return meta_dir().exists() and feed_dir().exists()
