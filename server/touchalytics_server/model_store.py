"""ModelStore (SDD 8.1): serves the current model version from memory.

MySQL's model_versions row with status 'current' is the source of truth. Each authentication
compares its version ID with the one in memory and loads the file only when they differ, so a
restart, or a version promoted from the CLI, is picked up without training (Req 7.4.7).

One lock covers loading and training, so concurrent first calls for a newly enrolled user cause
exactly one refit (Req 7.4.6.1). The service is assumed to run as a single process; with several
worker processes, each would keep its own copy and could refit separately.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

from sqlalchemy.engine import Engine

from . import repository as repo
from .errors import RetrainInProgress
from .trainer import ServedModel, TrainerConfig, load_model_file, train

log = logging.getLogger(__name__)


class ModelStore:
    def __init__(self, engine: Engine, model_dir: Path, config: TrainerConfig):
        self.engine = engine
        self.model_dir = Path(model_dir)
        self.config = config
        self._lock = threading.RLock()
        self._served: Optional[ServedModel] = None

    def load_current(self) -> None:
        """Called at startup: load the current version, never train."""
        try:
            with self.engine.connect() as conn:
                row = repo.current_model(conn)
        except Exception:
            log.warning("database unavailable at startup; the model loads on first use")
            return
        if row is None:
            log.info("no current model version yet")
        else:
            self.served(row)

    def served(self, current_row: Optional[dict]) -> Optional[ServedModel]:
        """The in-memory model for `current_row` (from repo.current_model), loading it if needed.
        None if there is no current version or its file cannot be loaded."""
        if current_row is None:
            return None
        cached = self._served
        if cached is not None and cached.version_id == current_row["version_id"]:
            return cached
        with self._lock:
            cached = self._served
            if cached is not None and cached.version_id == current_row["version_id"]:
                return cached
            try:
                models = load_model_file(self.model_dir, current_row["model_path"])
            except Exception:
                log.exception("cannot load model version %s from %s", current_row["version_id"],
                              current_row["model_path"])
                return None
            self._served = ServedModel(current_row["version_id"], models)
            log.info("loaded model version %d (%d users)", current_row["version_id"], len(models))
            return self._served

    def refit_for(self, user_id: int) -> Optional[ServedModel]:
        """Retrain once so that `user_id` is served (Req 7.4.6.1). The new version is always
        promoted, since that user must be served (SDD 11.2)."""
        with self._lock:
            with self.engine.connect() as conn:  # another request may have refit while we waited
                served = self.served(repo.current_model(conn))
            if served is not None and user_id in served.models:
                return served
            log.info("user %d is not in the current model: retraining once", user_id)
            _summary, served = train(self.engine, self.model_dir, self.config, always_promote=True)
            if served is not None:
                self._served = served
            return served

    def retrain(self) -> dict:
        """POST /model/retrain: the normal promotion rule. 409 if training is already running."""
        if not self._lock.acquire(blocking=False):
            raise RetrainInProgress("a retrain is already running")
        try:
            summary, served = train(self.engine, self.model_dir, self.config)
            if served is not None:
                self._served = served
            return summary
        finally:
            self._lock.release()
