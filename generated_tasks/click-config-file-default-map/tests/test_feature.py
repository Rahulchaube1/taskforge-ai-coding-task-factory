"""Independent feature tests for Context.load_default_map and click.config_option."""

from __future__ import annotations

import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import click
from click.testing import CliRunner


def test_load_default_map_json_toml_ini_and_normalization(tmp_path):
    cmd = click.Command("app")

    json_cfg = tmp_path / "cfg.json"
    json_cfg.write_text(
        json.dumps({"log-level": "debug", "serve": {"max-workers": 8}}),
        encoding="utf-8",
    )
    ctx_j = click.Context(cmd)
    res_j = ctx_j.load_default_map(json_cfg)
    assert res_j == {"log_level": "debug", "serve": {"max_workers": 8}}
    assert ctx_j.default_map == res_j

    toml_cfg = tmp_path / "cfg.toml"
    toml_cfg.write_text(
        'log-level = "warning"\n[serve]\nmax-workers = 16\nport = 8080\n',
        encoding="utf-8",
    )
    ctx_t = click.Context(cmd)
    res_t = ctx_t.load_default_map(toml_cfg)
    assert res_t == {"log_level": "warning", "serve": {"max_workers": 16, "port": 8080}}

    ini_cfg = tmp_path / "cfg.ini"
    ini_cfg.write_text(
        "[DEFAULT]\nlog-level = info\n[serve]\nmax-workers = 4\nfmt = %Y-%m-%d\n",
        encoding="utf-8",
    )
    ctx_i = click.Context(cmd)
    res_i = ctx_i.load_default_map(ini_cfg)
    assert res_i["log_level"] == "info"
    assert res_i["serve"]["max_workers"] == "4"
    assert res_i["serve"]["fmt"] == "%Y-%m-%d"


def test_load_default_map_dotted_section_extraction(tmp_path):
    toml_cfg = tmp_path / "pyproject.toml"
    toml_cfg.write_text(
        '[tool.my-app]\nretries = 3\n[tool.my-app.deploy]\ndry-run = true\n',
        encoding="utf-8",
    )
    ctx = click.Context(click.Command("app"))
    loaded = ctx.load_default_map(toml_cfg, section="tool.my-app")
    assert loaded == {"retries": 3, "deploy": {"dry_run": True}}

    with pytest.raises(KeyError):
        ctx.load_default_map(toml_cfg, section="tool.missing")

    # Traversing through a non-dict scalar section must raise KeyError cleanly
    with pytest.raises(KeyError):
        ctx.load_default_map(toml_cfg, section="tool.my-app.retries.nested")


def test_load_default_map_merge_strategies(tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(
        json.dumps({"host": "cfg-host", "serve": {"port": 9000, "tls": True}}),
        encoding="utf-8",
    )

    # override: incoming overwrites leaf keys, deep-merges nested dicts
    ctx_o = click.Context(
        click.Command("app"),
        default_map={"host": "init-host", "keep": 1, "serve": {"port": 8000, "workers": 2}},
    )
    ctx_o.load_default_map(cfg, merge_strategy="override")
    assert ctx_o.default_map == {
        "host": "cfg-host",
        "keep": 1,
        "serve": {"port": 9000, "workers": 2, "tls": True},
    }

    # preserve_existing: existing keys win, incoming fills only missing keys
    ctx_p = click.Context(
        click.Command("app"),
        default_map={"host": "init-host", "serve": {"port": 8000}},
    )
    ctx_p.load_default_map(cfg, merge_strategy="preserve_existing")
    assert ctx_p.default_map == {
        "host": "init-host",
        "serve": {"port": 8000, "tls": True},
    }

    # replace: wipes existing default_map
    ctx_r = click.Context(click.Command("app"), default_map={"stale": True})
    ctx_r.load_default_map(cfg, merge_strategy="replace")
    assert ctx_r.default_map == {"host": "cfg-host", "serve": {"port": 9000, "tls": True}}


def test_load_default_map_error_handling(tmp_path):
    ctx = click.Context(click.Command("app"))

    with pytest.raises(FileNotFoundError):
        ctx.load_default_map(tmp_path / "does-not-exist.json")

    unknown = tmp_path / "cfg.xyz"
    unknown.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError):
        ctx.load_default_map(unknown)
    # Explicit format override works on unknown extension!
    assert ctx.load_default_map(unknown, format="json") == {}

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError):
        ctx.load_default_map(bad_json)

    list_json = tmp_path / "list.json"
    list_json.write_text("[1, 2, 3]", encoding="utf-8")
    with pytest.raises(ValueError):
        ctx.load_default_map(list_json)

    bad_toml = tmp_path / "bad.toml"
    bad_toml.write_text("= invalid", encoding="utf-8")
    with pytest.raises(ValueError):
        ctx.load_default_map(bad_toml)

    with pytest.raises(ValueError):
        ctx.load_default_map(unknown, format="json", merge_strategy="bogus")  # type: ignore[arg-type]


def test_config_option_precedence_cli_over_env_over_config_over_default(tmp_path):
    cfg = tmp_path / "settings.toml"
    cfg.write_text(
        'host = "from-config"\nport = 9090\ndebug = true\n',
        encoding="utf-8",
    )

    @click.command()
    @click.config_option()
    @click.option("--host", envvar="APP_HOST", default="localhost")
    @click.option("--port", type=int, envvar="APP_PORT", default=8000)
    @click.option("--debug/--no-debug", default=False)
    def serve(host, port, debug):
        click.echo(f"{host}:{port}:{debug}")

    runner = CliRunner()
    # Config overrides param defaults
    r1 = runner.invoke(serve, ["--config", str(cfg)])
    assert r1.exit_code == 0
    assert r1.output == "from-config:9090:True\n"

    # Envvar overrides config
    r2 = runner.invoke(serve, ["--config", str(cfg)], env={"APP_HOST": "from-env"})
    assert r2.exit_code == 0
    assert r2.output == "from-env:9090:True\n"

    # Explicit CLI flag overrides both envvar and config
    r3 = runner.invoke(
        serve,
        ["--config", str(cfg), "--host", "from-cli", "--port", "7000", "--no-debug"],
        env={"APP_HOST": "from-env", "APP_PORT": "6000"},
    )
    assert r3.exit_code == 0
    assert r3.output == "from-cli:7000:False\n"


def test_config_option_propagates_to_nested_group_subcommands(tmp_path):
    cfg = tmp_path / "app.toml"
    cfg.write_text(
        '[tool.cli]\nverbose = true\n[tool.cli.deploy]\nenv = "staging"\nreplicas = 5\n',
        encoding="utf-8",
    )

    @click.group()
    @click.config_option("-f", "--config-file", section="tool.cli")
    @click.option("--verbose", is_flag=True, default=False)
    @click.pass_context
    def cli(ctx, verbose):
        ctx.obj = verbose

    @cli.command()
    @click.option("--env", default="dev")
    @click.option("--replicas", type=int, default=1)
    @click.pass_obj
    def deploy(verbose, env, replicas):
        click.echo(f"{verbose}:{env}:{replicas}")

    runner = CliRunner()
    res = runner.invoke(cli, ["-f", str(cfg), "deploy"])
    assert res.exit_code == 0
    assert res.output == "True:staging:5\n"

    res_override = runner.invoke(cli, ["-f", str(cfg), "deploy", "--replicas", "9"])
    assert res_override.exit_code == 0
    assert res_override.output == "True:staging:9\n"


def test_config_option_surfaces_clean_bad_parameter_on_errors(tmp_path):
    @click.command()
    @click.config_option()
    @click.option("--x", default="ok")
    def cli(x):
        click.echo(x)

    runner = CliRunner()
    # Invoking without --config must succeed cleanly with default value
    r_default = runner.invoke(cli, [])
    assert r_default.exit_code == 0
    assert r_default.output == "ok\n"

    # Resilient parsing (e.g. shell completion) must not crash on missing file
    ctx_res = cli.make_context("cli", ["--config", str(tmp_path / "missing.json")], resilient_parsing=True)
    assert ctx_res.default_map is None

    r_missing = runner.invoke(cli, ["--config", str(tmp_path / "missing.json")])
    assert r_missing.exit_code == 2
    assert "not found" in r_missing.output.lower()

    bad = tmp_path / "broken.json"
    bad.write_text("{bad", encoding="utf-8")
    r_bad = runner.invoke(cli, ["--config", str(bad)])
    assert r_bad.exit_code == 2
    assert "json" in r_bad.output.lower()


@settings(max_examples=25, deadline=None)
@given(
    key_parts=st.lists(
        st.from_regex(r"[a-z]{2,6}", fullmatch=True), min_size=2, max_size=3
    ),
    val=st.integers(min_value=-1000, max_value=1000),
)
def test_property_hyphen_key_normalization_roundtrip(tmp_path_factory, key_parts, val):
    hyphen_key = "-".join(key_parts)
    under_key = "_".join(key_parts)
    d = tmp_path_factory.mktemp("cfg")
    p = d / "c.json"
    p.write_text(json.dumps({hyphen_key: val}), encoding="utf-8")
    ctx = click.Context(click.Command("app"))
    loaded = ctx.load_default_map(p)
    assert loaded[under_key] == val
