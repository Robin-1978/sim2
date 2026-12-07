"""Provider configuration for world creation, independent of simulation settings."""

import os
from pathlib import Path

from ..infra.models.config import LLMConfig
from ..infra.models.gateway import LLMRouter


def load_authoring_router() -> LLMRouter:
    configured = os.environ.get("SIM2_AUTHORING_LLM_CONFIG")
    path = Path(configured).expanduser() if configured else Path.home() / ".sim2" / "authoring-llm.json"
    if not path.is_file():
        raise FileNotFoundError(f"WorldBuilder model configuration not found at {path}. See examples/authoring-llm-config.example.json.")
    return LLMRouter(LLMConfig.load(path))
