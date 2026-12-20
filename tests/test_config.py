from pathlib import Path

import pytest

from mcpgw.config import load_config, parse_config, resolve_secret_env
from mcpgw.contracts.errors import ConfigError, ExitCode

ROOT = Path(__file__).resolve().parents[1]


def _stdio(alias: str = "fs", **kw: object) -> dict[str, object]:
    return {"alias": alias, "transport": "stdio", "command": "npx", **kw}


def test_example_config_is_valid() -> None:
    cfg = load_config(ROOT / "mcpgw.example.yaml", env={})
    assert [u.alias for u in cfg.upstreams] == [
        "fs",
        "git",
        "memory",
        "time",
        "thinking",
        "fetch",
        "sqlite",
        "postgres",
        "github",
        "gitlab",
        "docker",
    ]
    assert cfg.ingest.max_pages == 100
    assert cfg.db_path.is_absolute() and cfg.db_path.parent == ROOT / "data"


def test_defaults_match_srs(tmp_path: Path) -> None:
    cfg = parse_config({"config_version": 1}, base_dir=tmp_path, env={})
    assert (cfg.ingest.concurrency, cfg.ingest.max_pages, cfg.ingest.timeout_s) == (4, 100, 30)
    assert cfg.retrieval.search.default_k == 8
    assert cfg.db_path == tmp_path / "data" / "mcpgw.sqlite"


@pytest.mark.parametrize(
    "upstream",
    [
        _stdio("Bad_Alias"),
        _stdio("has_underscore"),
        _stdio("x" * 33),
        {"alias": "fs", "transport": "stdio"},
        {"alias": "fs", "transport": "streamable_http"},
        _stdio(url="http://x"),
        {"alias": "fs", "transport": "carrier-pigeon", "command": "x"},
        _stdio(unexpected_key=1),
    ],
)
def test_invalid_upstreams_rejected(tmp_path: Path, upstream: dict[str, object]) -> None:
    with pytest.raises(ConfigError) as ei:
        parse_config({"config_version": 1, "upstreams": [upstream]}, base_dir=tmp_path, env={})
    assert ei.value.exit_code == ExitCode.USAGE


def test_duplicate_alias_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="duplicate upstream alias"):
        parse_config(
            {"config_version": 1, "upstreams": [_stdio(), _stdio()]}, base_dir=tmp_path, env={}
        )


def test_error_message_names_the_field(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"ingest\.concurrency"):
        parse_config({"config_version": 1, "ingest": {"concurrency": 0}}, base_dir=tmp_path, env={})


def test_env_overrides(tmp_path: Path) -> None:
    env = {
        "MCPGW_GATEWAY__PORT": "9000",
        "MCPGW_INGEST__CONCURRENCY": "2",
        "MCPGW_DB_PATH": "other.sqlite",
        "MCPGW_LOG_LEVEL": "debug",
        "MCPGW_UPSTREAMS__0": "ignored",
    }
    cfg = parse_config({"config_version": 1}, base_dir=tmp_path, env=env)
    assert cfg.db_path == tmp_path / "other.sqlite"
    assert cfg.gateway.port == 9000
    assert cfg.ingest.concurrency == 2
    assert cfg.logging.level == "DEBUG"


def test_load_config_errors(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.yaml", env={})
    bad = tmp_path / "bad.yaml"
    bad.write_text("config_version: 2\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="config_version"):
        load_config(bad, env={})
    bad.write_text("upstreams: [\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="invalid YAML"):
        load_config(bad, env={})


def test_mcpgw_config_env_var(tmp_path: Path) -> None:
    p = tmp_path / "custom.yaml"
    p.write_text("config_version: 1\n", encoding="utf-8")
    assert load_config(env={"MCPGW_CONFIG": str(p)}).data_dir == tmp_path / "data"


def test_resolve_secret_env() -> None:
    assert resolve_secret_env({"TOKEN": "HOST_TOKEN"}, {"HOST_TOKEN": "s3cret"}) == {
        "TOKEN": "s3cret"
    }
    with pytest.raises(ConfigError, match="HOST_TOKEN"):
        resolve_secret_env({"TOKEN": "HOST_TOKEN"}, {})


def test_llm_roles_follow_adr_0003(tmp_path: Path) -> None:
    cfg = parse_config({"config_version": 1}, base_dir=tmp_path, env={})
    llm = cfg.llm
    assert (llm.agent.provider, llm.agent.model) == ("gemini", "gemini-3.5-flash-lite")
    assert (llm.agent_check.provider, llm.agent_check.model) == ("openrouter", "z-ai/glm-5.3:free")
    assert (llm.generator.provider, llm.generator.model) == ("groq", "qwen/qwen3.8-27b")
    assert (llm.agent.max_rpm, llm.agent.max_rpd) == (10, 500)
    assert llm.generator.max_tpm == 8_000
    assert llm.budget_usd == 0
    assert llm.cache_dir == tmp_path / "data" / "llm_cache"
    assert llm.role("agent_check").key_env == "OPENROUTER_API_KEY"


def test_example_config_llm_matches_defaults() -> None:
    cfg = load_config(ROOT / "mcpgw.example.yaml", env={})
    defaults = parse_config({"config_version": 1}, base_dir=ROOT, env={}).llm
    for name in ("agent", "agent_check", "generator"):
        assert cfg.llm.role(name) == defaults.role(name)


def test_generator_must_differ_from_agents(tmp_path: Path) -> None:
    same = {"provider": "gemini", "model": "gemini-3.5-flash-lite", "max_rpm": 1, "max_rpd": 1}
    with pytest.raises(ConfigError, match="different model"):
        parse_config({"config_version": 1, "llm": {"generator": same}}, base_dir=tmp_path, env={})


@pytest.mark.parametrize(
    "role",
    [
        {"provider": "openai", "model": "x", "max_rpm": 1, "max_rpd": 1},
        {"provider": "groq", "model": "", "max_rpm": 1, "max_rpd": 1},
        {"provider": "groq", "model": "x", "max_rpm": 0, "max_rpd": 1},
        {"provider": "groq", "model": "x", "max_rpm": 1},
    ],
)
def test_invalid_llm_role_rejected(tmp_path: Path, role: dict[str, object]) -> None:
    with pytest.raises(ConfigError, match=r"llm\.agent"):
        parse_config({"config_version": 1, "llm": {"agent": role}}, base_dir=tmp_path, env={})


def test_embedding_defaults_to_bge_m3(tmp_path: Path) -> None:
    cfg = parse_config({"config_version": 1}, base_dir=tmp_path, env={})
    assert cfg.retrieval.embedding is not None
    assert cfg.retrieval.embedding.model == "BAAI/bge-m3"
    assert len(cfg.retrieval.embedding.revision) == 40  # a pinned commit, not a branch
