from __future__ import annotations
import json
import logging
from pathlib import Path
from datetime import datetime


def setup_logger(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"agpt::{log_file}")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


def job_id_now() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def log_state(logger, state: str, **kwargs):
    if kwargs:
        tail = " ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in kwargs.items())
        logger.info(f"STATE={state} {tail}")
    else:
        logger.info(f"STATE={state}")
