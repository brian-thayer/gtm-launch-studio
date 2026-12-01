"""The S30 checks against the real Bedrock account, as assertions. These calls cost money (invariant 8),
so the test is deselected by default and also skipped unless `GTM_ALLOW_BEDROCK=1` is set:

    GTM_ALLOW_BEDROCK=1 uv run pytest -q -m bedrock

The checks live in ``scripts/smoke_bedrock.py`` so the script and this test cannot drift apart.
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import Engine

from gtm_studio.adapters.llm import build_llm_client
from gtm_studio.adapters.llm.routes import load_model_routes
from gtm_studio.db.engine import make_session_factory
from gtm_studio.settings import REPO_ROOT, Settings

# Read at import, because the autouse fixture removes every GTM_* variable before each test runs.
# GTM_MODELS_PATH points at an untracked routes file when the committed one doesn't fit the account (for
# example an inference-profile ARN, which holds the account ID).
ALLOWED = os.environ.get("GTM_ALLOW_BEDROCK") == "1"
MODELS_PATH = os.environ.get("GTM_MODELS_PATH")

pytestmark = [
    pytest.mark.bedrock,
    pytest.mark.skipif(not ALLOWED, reason="set GTM_ALLOW_BEDROCK=1 to make real Bedrock calls"),
]


def test_the_adapter_works_against_the_real_account(settings: Settings, migrated_engine: Engine) -> None:
    spec = importlib.util.spec_from_file_location("smoke_bedrock", REPO_ROOT / "scripts" / "smoke_bedrock.py")
    assert spec is not None and spec.loader is not None
    smoke = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = smoke  # a dataclass looks its own module up here
    spec.loader.exec_module(smoke)

    update: dict[str, object] = {"llm_provider": "bedrock", "allow_bedrock": True}
    if MODELS_PATH:
        update["models_path"] = Path(MODELS_PATH)
    real = settings.model_copy(update=update)
    checks = smoke.run_checks(
        build_llm_client(real), load_model_routes(real.models_file), make_session_factory(migrated_engine)
    )

    failed = [f"{check.name}: {check.detail}" for check in checks if not check.ok]
    assert not failed, "; ".join(failed)
