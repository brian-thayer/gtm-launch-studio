"""``config/models.yaml``: loading, validation and what ``build_llm_client`` does with it."""

import subprocess
import sys
from pathlib import Path

import pytest

from gtm_studio.adapters.llm import BEDROCK_DISABLED, build_llm_client
from gtm_studio.adapters.llm import bedrock as bedrock_module
from gtm_studio.adapters.llm.bedrock import BedrockLLM
from gtm_studio.adapters.llm.mock import MockLLM
from gtm_studio.adapters.llm.routes import ModelRoutesError, load_model_routes
from gtm_studio.domain.llm import LLMProviderError
from gtm_studio.settings import REPO_ROOT, Settings

VALID = """\
client: legacy
region: eu-west-1
routes:
  writer:
    model: anthropic.claude-sonnet-test
    max_tokens: 8000
  smoke:
    model: arn:aws:bedrock:eu-west-1:000000000000:application-inference-profile/abc
    max_tokens: 512
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "models.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_valid_file_loads(tmp_path: Path) -> None:
    routes = load_model_routes(_write(tmp_path, VALID))

    assert (routes.client, routes.region) == ("legacy", "eu-west-1")
    assert routes.require("writer").model == "anthropic.claude-sonnet-test"
    assert routes.require("writer").max_tokens == 8000
    assert routes.require("smoke").model.startswith("arn:aws:bedrock:")


def test_client_and_region_are_optional(tmp_path: Path) -> None:
    routes = load_model_routes(_write(tmp_path, "routes:\n  writer: {model: m, max_tokens: 10}\n"))

    assert (routes.client, routes.region) == ("mantle", None)


def test_the_committed_file_loads_and_has_the_routes_the_smoke_check_and_the_writer_need() -> None:
    routes = load_model_routes(REPO_ROOT / "config" / "models.yaml")

    assert {"writer", "smoke"} <= set(routes.routes)
    assert routes.client in ("mantle", "legacy")


def test_an_unknown_route_fails_clearly_and_lists_the_ones_that_exist(tmp_path: Path) -> None:
    routes = load_model_routes(_write(tmp_path, VALID))

    with pytest.raises(ModelRoutesError, match=r"no route 'judge'.*smoke, writer"):
        routes.require("judge")


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("routes:\n  writer: {max_tokens: 10}\n", "routes.writer.model"),
        ("routes:\n  writer: {model: '  ', max_tokens: 10}\n", "routes.writer.model"),
        ("routes:\n  writer: {model: m}\n", "routes.writer.max_tokens"),
        ("routes:\n  writer: {model: m, max_tokens: 0}\n", "routes.writer.max_tokens"),
        ("routes:\n  writer: {model: m, max_tokens: 10, temperature: 0}\n", "routes.writer.temperature"),
        ("client: grpc\nroutes:\n  writer: {model: m, max_tokens: 10}\n", "client"),
        ("region: us-east-1\n", "routes"),
        ("", "file"),
    ],
)
def test_a_wrong_shape_is_refused_naming_the_file_and_the_field(
    tmp_path: Path, text: str, fragment: str
) -> None:
    with pytest.raises(ModelRoutesError) as caught:
        load_model_routes(_write(tmp_path, text))

    assert "models.yaml is invalid" in caught.value.detail
    assert fragment in caught.value.detail


def test_text_that_is_not_yaml_and_a_missing_file_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ModelRoutesError, match="not valid YAML"):
        load_model_routes(_write(tmp_path, "routes: [unclosed"))
    with pytest.raises(ModelRoutesError, match="not found"):
        load_model_routes(tmp_path / "absent.yaml")


# ------------------------------------------------------------------------------ settings
def test_the_models_file_is_in_the_config_dir_unless_a_path_is_given(tmp_path: Path) -> None:
    assert Settings(env="test", config_dir=tmp_path).models_file == tmp_path / "models.yaml"
    assert Settings(env="test").models_file == REPO_ROOT / "config" / "models.yaml"

    elsewhere = Settings(env="test", models_path=Path("config/other.yaml"))
    assert elsewhere.models_file == REPO_ROOT / "config" / "other.yaml"  # relative means from the repo root


# ----------------------------------------------------------------------- build_llm_client
def test_mock_is_the_default_and_never_imports_the_cloud_sdks() -> None:
    assert isinstance(build_llm_client(Settings(env="test")), MockLLM)

    code = (
        "import sys\n"
        "from gtm_studio.adapters.llm import build_llm_client\n"
        "from gtm_studio.settings import Settings\n"
        "build_llm_client(Settings.defaults())\n"
        "loaded = sorted(n for n in sys.modules if n.split('.')[0] in ('anthropic', 'boto3', 'botocore'))\n"
        "print(','.join(loaded) or 'none')\n"
    )
    done = subprocess.run(  # noqa: S603 (our own interpreter, our own code)
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True, timeout=60
    )

    assert done.stdout.strip() == "none"


def test_bedrock_is_refused_unless_it_is_allowed(tmp_path: Path) -> None:
    settings = Settings(env="test", llm_provider="bedrock", models_path=_write(tmp_path, VALID))

    with pytest.raises(LLMProviderError, match=BEDROCK_DISABLED):
        build_llm_client(settings)


def test_an_allowed_bedrock_client_reads_the_routes_but_makes_no_sdk_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(**_kwargs: object) -> None:
        raise AssertionError("an SDK client was built while constructing the Bedrock adapter")

    monkeypatch.setattr(bedrock_module, "AnthropicBedrockMantle", forbidden)
    monkeypatch.setattr(bedrock_module, "AnthropicBedrock", forbidden)
    settings = Settings(
        env="test", llm_provider="bedrock", allow_bedrock=True, models_path=_write(tmp_path, VALID)
    )

    assert isinstance(build_llm_client(settings), BedrockLLM)


def test_an_allowed_bedrock_client_with_a_bad_routes_file_fails_when_it_is_built(tmp_path: Path) -> None:
    settings = Settings(
        env="test",
        llm_provider="bedrock",
        allow_bedrock=True,
        models_path=_write(tmp_path, "routes: {}\nclient: nope\n"),
    )

    with pytest.raises(ModelRoutesError, match="client"):
        build_llm_client(settings)
