"""Independent black-box unit + Hypothesis property-based test synthesizer."""

from __future__ import annotations

import ast

from taskforge.discovery.llm_backend import LLMBackend, get_backend
from taskforge.models import FeatureCandidate, RepoProfile


def _extract_test_node_ids(test_code: str, test_filename: str = "test_feature.py") -> list[str]:
    tree = ast.parse(test_code)
    nodes: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            nodes.append(f"{test_filename}::{node.name}")
    return nodes


def synthesize_tests(
    candidate: FeatureCandidate,
    profile: RepoProfile,
    backend: LLMBackend | None = None,
) -> tuple[str, list[str], list[str]]:
    """Synthesize independent pytest + Hypothesis feature tests and F2P/P2P manifests."""
    _ = backend or get_backend()
    generators = {
        "click-option-mutex-requires": _tests_option_mutex_requires,
        "click-param-type-duration": _tests_param_type_duration,
        "click-group-command-aliases": _tests_group_command_aliases,
        "click-config-file-default-map": _tests_config_file_default_map,
        "click-command-cli-schema-export": _tests_command_cli_schema_export,
        "click-testing-runner-assertions": _tests_testing_runner_assertions,
    }
    gen = generators.get(candidate.task_id)
    if gen is None:
        raise ValueError(f"No test synthesizer registered for {candidate.task_id!r}")

    test_code = gen()
    ast.parse(test_code)
    fail_to_pass = _extract_test_node_ids(test_code)
    pass_to_pass = list(candidate.regression_test_files)
    return test_code, fail_to_pass, pass_to_pass


def _tests_option_mutex_requires() -> str:
    return '''"""Independent feature tests for declarative Option exclusive_group & requires."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import click
from click.testing import CliRunner


def test_option_stores_exclusive_group_and_requires_attributes():
    opt = click.Option(
        ["--tls-cert"],
        exclusive_group="  auth  ",
        requires=["tls_key", "ca_bundle", "tls_key"],
    )
    assert opt.exclusive_group == "auth"
    assert opt.requires == ("tls_key", "ca_bundle")

    single = click.Option(["--a"], requires="b")
    assert single.requires == ("b",)


def test_option_rejects_invalid_exclusive_group_and_requires():
    with pytest.raises(ValueError):
        click.Option(["--a"], exclusive_group="")
    with pytest.raises(ValueError):
        click.Option(["--a"], exclusive_group="   ")
    with pytest.raises(ValueError):
        click.Option(["--a"], requires="")
    with pytest.raises(ValueError):
        click.Option(["--a"], requires=["valid", "  "])
    with pytest.raises(ValueError):
        click.Option(["--self-ref"], requires=["self_ref"])


def test_exclusive_group_allows_zero_or_single_option():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, exclusive_group="fmt")
    @click.option("--yaml", "as_yaml", is_flag=True, exclusive_group="fmt")
    @click.option("--toml", "as_toml", is_flag=True, exclusive_group="fmt")
    def cli(as_json, as_yaml, as_toml):
        click.echo(f"{as_json},{as_yaml},{as_toml}")

    runner = CliRunner()
    r0 = runner.invoke(cli, [])
    assert r0.exit_code == 0 and r0.output == "False,False,False\\n"

    r1 = runner.invoke(cli, ["--json"])
    assert r1.exit_code == 0 and r1.output == "True,False,False\\n"

    r2 = runner.invoke(cli, ["--yaml"])
    assert r2.exit_code == 0 and r2.output == "False,True,False\\n"


def test_exclusive_group_rejects_conflicting_cli_options():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, exclusive_group="output-fmt")
    @click.option("--yaml", "as_yaml", is_flag=True, exclusive_group="output-fmt")
    def cli(as_json, as_yaml):
        click.echo("ok")

    runner = CliRunner()
    res = runner.invoke(cli, ["--json", "--yaml"])
    assert res.exit_code == 2
    assert "mutually exclusive" in res.output
    assert "--json" in res.output
    assert "--yaml" in res.output
    assert "output-fmt" in res.output


def test_exclusive_group_does_not_false_trigger_on_defaults():
    @click.command()
    @click.option("--fast/--slow", default=True, exclusive_group="mode")
    @click.option("--safe", is_flag=True, default=False, exclusive_group="mode")
    @click.option("--threads", type=int, default=4, exclusive_group="mode")
    def cli(fast, safe, threads):
        click.echo(f"{fast}-{safe}-{threads}")

    runner = CliRunner()
    # Passing only --safe must NOT conflict with --fast default=True or --threads default=4
    res = runner.invoke(cli, ["--safe"])
    assert res.exit_code == 0
    assert res.output == "True-True-4\\n"

    # Explicitly passing --slow AND --safe MUST conflict
    res_conflict = runner.invoke(cli, ["--slow", "--safe"])
    assert res_conflict.exit_code == 2
    assert "mutually exclusive" in res_conflict.output


def test_exclusive_group_detects_envvar_conflict():
    @click.command()
    @click.option("--token", envvar="APP_TOKEN", exclusive_group="auth")
    @click.option("--keyfile", envvar="APP_KEYFILE", exclusive_group="auth")
    def cli(token, keyfile):
        click.echo(f"{token}:{keyfile}")

    runner = CliRunner()
    res = runner.invoke(cli, ["--keyfile", "k.pem"], env={"APP_TOKEN": "secret"})
    assert res.exit_code == 2
    assert "mutually exclusive" in res.output
    assert "auth" in res.output


def test_independent_exclusive_groups_do_not_interfere():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, exclusive_group="fmt")
    @click.option("--yaml", "as_yaml", is_flag=True, exclusive_group="fmt")
    @click.option("--quiet", is_flag=True, exclusive_group="verbosity")
    @click.option("--verbose", is_flag=True, exclusive_group="verbosity")
    def cli(as_json, as_yaml, quiet, verbose):
        click.echo(f"{as_json},{quiet}")

    runner = CliRunner()
    res = runner.invoke(cli, ["--json", "--quiet"])
    assert res.exit_code == 0
    assert res.output == "True,True\\n"


def test_requires_enforces_companion_options():
    @click.command()
    @click.option("--tls-cert", requires=["tls_key", "ca_cert"])
    @click.option("--tls-key")
    @click.option("--ca-cert")
    def cli(tls_cert, tls_key, ca_cert):
        click.echo(f"{tls_cert}|{tls_key}|{ca_cert}")

    runner = CliRunner()
    # Not passing --tls-cert succeeds
    assert runner.invoke(cli, []).exit_code == 0

    # Missing both companions
    r_missing = runner.invoke(cli, ["--tls-cert", "c.pem"])
    assert r_missing.exit_code == 2
    assert "requires" in r_missing.output
    assert "--tls-cert" in r_missing.output
    assert "--tls-key" in r_missing.output
    assert "--ca-cert" in r_missing.output

    # Missing one companion
    r_one = runner.invoke(cli, ["--tls-cert", "c.pem", "--tls-key", "k.pem"])
    assert r_one.exit_code == 2
    assert "--ca-cert" in r_one.output
    assert "--tls-key" not in r_one.output.split("requires", 1)[1]

    # All provided
    r_ok = runner.invoke(
        cli, ["--tls-cert", "c.pem", "--tls-key", "k.pem", "--ca-cert", "ca.pem"]
    )
    assert r_ok.exit_code == 0
    assert r_ok.output == "c.pem|k.pem|ca.pem\\n"


def test_requires_satisfied_by_envvar_and_default_map():
    @click.command()
    @click.option("--tls-cert", requires=["tls_key"])
    @click.option("--tls-key", envvar="TLS_KEY")
    def cli(tls_cert, tls_key):
        click.echo(f"{tls_cert}:{tls_key}")

    runner = CliRunner()
    res_env = runner.invoke(cli, ["--tls-cert", "a.pem"], env={"TLS_KEY": "b.pem"})
    assert res_env.exit_code == 0
    assert res_env.output == "a.pem:b.pem\\n"

    res_dm = runner.invoke(
        cli, ["--tls-cert", "a.pem"], default_map={"tls_key": "dm.pem"}
    )
    assert res_dm.exit_code == 0
    assert res_dm.output == "a.pem:dm.pem\\n"

    # Falsy default_map values (None / False) must NOT satisfy requires
    res_dm_none = runner.invoke(
        cli, ["--tls-cert", "a.pem"], default_map={"tls_key": None}
    )
    assert res_dm_none.exit_code == 2
    assert "requires" in res_dm_none.output

    @click.command()
    @click.option("--sign", is_flag=True, requires=["use_gpg"])
    @click.option("--use-gpg", is_flag=True)
    def sign_cli(sign, use_gpg):
        click.echo("signed")

    res_dm_false = runner.invoke(
        sign_cli, ["--sign"], default_map={"use_gpg": False}
    )
    assert res_dm_false.exit_code == 2
    assert "requires" in res_dm_false.output


def test_requires_unknown_parameter_raises_usage_error():
    @click.command()
    @click.option("--foo", requires=["nonexistent_param"])
    def cli(foo):
        click.echo(foo)

    runner = CliRunner()
    res = runner.invoke(cli, ["--foo", "val"])
    assert res.exit_code == 2
    assert "nonexistent_param" in res.output


def test_help_formatting_shows_mutex_and_requires_metadata():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, exclusive_group="fmt", help="JSON out.")
    @click.option("--yaml", "as_yaml", is_flag=True, exclusive_group="fmt", help="YAML out.")
    @click.option("--cert", requires=["key"], help="TLS cert.")
    @click.option("--key", help="TLS key.")
    def cli(as_json, as_yaml, cert, key):
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "mutually exclusive: fmt" in res.output
    assert "requires: --key" in res.output


def test_to_info_dict_exposes_constraints_only_when_set():
    plain = click.Option(["--plain"])
    plain_info = plain.to_info_dict()
    assert "exclusive_group" not in plain_info
    assert "requires" not in plain_info

    constrained = click.Option(
        ["--cert"], exclusive_group="tls", requires=["key", "ca"]
    )
    info = constrained.to_info_dict()
    assert info["exclusive_group"] == "tls"
    assert info["requires"] == ["key", "ca"]


@settings(max_examples=30, deadline=None)
@given(
    selected=st.sets(st.sampled_from(["--a", "--b", "--c", "--d"])),
)
def test_property_exclusive_group_cardinality(selected):
    @click.command()
    @click.option("--a", is_flag=True, exclusive_group="g")
    @click.option("--b", is_flag=True, exclusive_group="g")
    @click.option("--c", is_flag=True, exclusive_group="g")
    @click.option("--d", is_flag=True, exclusive_group="g")
    def cli(a, b, c, d):
        click.echo("ok")

    runner = CliRunner()
    res = runner.invoke(cli, sorted(selected))
    if len(selected) <= 1:
        assert res.exit_code == 0
    else:
        assert res.exit_code == 2
        assert "mutually exclusive" in res.output
'''


def _tests_param_type_duration() -> str:
    return '''"""Independent feature tests for click.Duration and click.DURATION ParamType."""

from __future__ import annotations

from datetime import timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import click
from click.shell_completion import ShellComplete
from click.testing import CliRunner


def test_duration_exports_and_metavar():
    assert hasattr(click, "Duration")
    assert hasattr(click, "DURATION")
    assert isinstance(click.DURATION, click.Duration)
    assert click.DURATION.name == "duration"

    cmd = click.Command("run", params=[click.Option(["--timeout"], type=click.DURATION)])
    ctx = click.Context(cmd)
    assert click.DURATION.get_metavar(cmd.params[0], ctx) == "DURATION"


def test_duration_parses_single_and_compound_units():
    d = click.DURATION
    assert d.convert("500ms", None, None) == timedelta(milliseconds=500)
    assert d.convert("30s", None, None) == timedelta(seconds=30)
    assert d.convert("2secs", None, None) == timedelta(seconds=2)
    assert d.convert("5m", None, None) == timedelta(minutes=5)
    assert d.convert("1.5h", None, None) == timedelta(hours=1, minutes=30)
    assert d.convert("1h30m", None, None) == timedelta(hours=1, minutes=30)
    assert d.convert("2d 4h 15m 500ms", None, None) == timedelta(
        days=2, hours=4, minutes=15, milliseconds=500
    )
    assert d.convert("1w2d3h4m5s", None, None) == timedelta(
        weeks=1, days=2, hours=3, minutes=4, seconds=5
    )
    assert d.convert("  2DAYS 3HRS  ", None, None) == timedelta(days=2, hours=3)
    assert d.convert("+10s", None, None) == timedelta(seconds=10)
    assert d.convert("-0s", None, None) == timedelta(0)


def test_duration_bare_number_uses_default_unit():
    assert click.Duration(default_unit="s").convert("45", None, None) == timedelta(seconds=45)
    assert click.Duration(default_unit="min").convert("2.5", None, None) == timedelta(minutes=2, seconds=30)
    assert click.Duration(default_unit="ms").convert("250", None, None) == timedelta(milliseconds=250)
    assert click.Duration(default_unit="days").default_unit == "d"


def test_duration_passthrough_timedelta_validates_sign_and_bounds():
    d = click.Duration(min="10s", max="1m")
    assert d.convert(timedelta(seconds=30), None, None) == timedelta(seconds=30)

    with pytest.raises(click.BadParameter):
        d.convert(timedelta(seconds=5), None, None)

    with pytest.raises(click.BadParameter):
        click.DURATION.convert(timedelta(seconds=-1), None, None)


def test_duration_rejects_malformed_duplicate_unknown_and_negative_inputs():
    d = click.DURATION
    invalid_inputs = [
        "",
        "   ",
        "ms",
        "1h2h",
        "5m 10min",
        "5y",
        "10foo",
        "1.2.3s",
        "--5s",
        "nan",
        "inf",
        "infs",
        "-5s",
        "-1h30m",
        object(),
        ["10s"],
    ]
    for bad in invalid_inputs:
        with pytest.raises(click.BadParameter):
            d.convert(bad, None, None)


def test_duration_allow_negative_parses_signed_compound():
    d = click.Duration(allow_negative=True)
    assert d.convert("-1h30m", None, None) == -timedelta(hours=1, minutes=30)
    assert d.convert("-500ms", None, None) == -timedelta(milliseconds=500)
    assert d.convert("-10", None, None) == -timedelta(seconds=10)


def test_duration_constructor_validation():
    with pytest.raises(ValueError):
        click.Duration(default_unit="years")
    with pytest.raises(ValueError):
        click.Duration(min="10m", max="5m")
    with pytest.raises(ValueError):
        click.Duration(min="not-a-duration")
    with pytest.raises(ValueError):
        click.Duration(min="-5s", allow_negative=False)
    with pytest.raises(ValueError):
        click.Duration(max="-1s", allow_negative=False)


def test_duration_range_bounds_and_clamping():
    strict = click.Duration(min="10s", max="2m", clamp=False)
    assert strict.convert("10s", None, None) == timedelta(seconds=10)
    assert strict.convert("2m", None, None) == timedelta(minutes=2)

    with pytest.raises(click.BadParameter, match="range"):
        strict.convert("9s", None, None)
    with pytest.raises(click.BadParameter, match="range"):
        strict.convert("2m1s", None, None)

    clamped = click.Duration(min=timedelta(seconds=10), max="2m", clamp=True)
    assert clamped.convert("1s", None, None) == timedelta(seconds=10)
    assert clamped.convert("5m", None, None) == timedelta(minutes=2)

    min_only = click.Duration(min="10s")
    with pytest.raises(click.BadParameter, match=r"x>=0:00:10"):
        min_only.convert("5s", None, None)

    max_only = click.Duration(max="1m")
    with pytest.raises(click.BadParameter, match=r"x<=0:01:00"):
        max_only.convert("2m", None, None)


def test_duration_cli_integration_and_help():
    @click.command()
    @click.option("--timeout", type=click.Duration(min="1s", max="1h"), required=True)
    def run(timeout):
        click.echo(f"{int(timeout.total_seconds())}")

    runner = CliRunner()
    ok = runner.invoke(run, ["--timeout", "1m30s"])
    assert ok.exit_code == 0
    assert ok.output == "90\\n"

    bad = runner.invoke(run, ["--timeout", "2h"])
    assert bad.exit_code == 2
    assert "range" in bad.output

    help_res = runner.invoke(run, ["--help"])
    assert "DURATION" in help_res.output


def test_duration_to_info_dict():
    d = click.Duration(min="5s", max="1m", clamp=True, allow_negative=False, default_unit="ms")
    info = d.to_info_dict()
    assert info == {
        "param_type": "duration",
        "name": "duration",
        "min": 5.0,
        "max": 60.0,
        "clamp": True,
        "allow_negative": False,
        "default_unit": "ms",
    }


def test_duration_shell_complete_filters_by_bounds():
    @click.command()
    @click.option("--ttl", type=click.Duration(min="10s", max="10m"))
    def cli(ttl):
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    # Numeric prefix "30": 30ms (too small), 30s (valid), 30m/30h/30d/30w (too large)
    vals = [c.value for c in comp.get_completions(["--ttl"], "30")]
    assert vals == ["30s"]

    # Empty incomplete: starter suggestions filtered to [10s, 10m] -> 30s, 1m, 5m
    starters = [c.value for c in comp.get_completions(["--ttl"], "")]
    assert starters == ["30s", "1m", "5m"]

    # Non-numeric incomplete returns empty
    assert comp.get_completions(["--ttl"], "abc") == []

    # Direct ParamType.shell_complete for negative prefixes (avoids CLI '-' flag parsing)
    neg_type = click.Duration(min="-1m", max="1m", allow_negative=True)
    pos_type = click.Duration(min="10s", max="10m", allow_negative=False)
    opt = click.Option(["--offset"], type=neg_type)
    ctx = click.Context(click.Command("c", params=[opt]))
    assert [c.value for c in pos_type.shell_complete(ctx, opt, "-5")] == []
    assert [c.value for c in neg_type.shell_complete(ctx, opt, "-30")] == ["-30ms", "-30s"]


@settings(max_examples=40, deadline=None)
@given(
    hours=st.integers(min_value=0, max_value=48),
    minutes=st.integers(min_value=0, max_value=59),
    seconds=st.integers(min_value=0, max_value=59),
    ms=st.integers(min_value=0, max_value=999),
)
def test_property_compound_duration_exact_timedelta(hours, minutes, seconds, ms):
    expr = f"{hours}h{minutes}m{seconds}s{ms}ms"
    expected = timedelta(hours=hours, minutes=minutes, seconds=seconds, milliseconds=ms)
    assert click.DURATION.convert(expr, None, None) == expected
'''


def _tests_group_command_aliases() -> str:
    return '''"""Independent feature tests for Group command aliases."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import click
from click.shell_completion import ShellComplete
from click.testing import CliRunner


def test_command_and_group_decorator_register_aliases():
    @click.group()
    @click.pass_context
    def cli(ctx):
        ctx.obj = ctx.invoked_subcommand

    @cli.command("list", aliases=["ls", "l"])
    @click.pass_context
    def list_cmd(ctx):
        click.echo(f"list:{ctx.parent.obj}:{ctx.info_name}")

    @cli.group("config", aliases=["cfg"])
    def cfg_group():
        pass

    @cfg_group.command("show", aliases=["s"])
    def show_cmd():
        click.echo("shown")

    assert cli.get_aliases("list") == ("ls", "l")
    assert cli.get_aliases("config") == ("cfg",)
    assert cli.get_aliases("unknown") == ()

    runner = CliRunner()
    for token in ("list", "ls", "l"):
        res = runner.invoke(cli, [token])
        assert res.exit_code == 0
        assert res.output == "list:list:list\\n"

    res_nested = runner.invoke(cli, ["cfg", "s"])
    assert res_nested.exit_code == 0
    assert res_nested.output == "shown\\n"


def test_add_command_registers_and_deduplicates_aliases():
    cli = click.Group()

    @click.command("remove")
    def rm_cmd():
        click.echo("removed")

    cli.add_command(rm_cmd, aliases=["rm", "del", "rm"])
    assert cli.get_aliases("remove") == ("rm", "del")

    runner = CliRunner()
    assert runner.invoke(cli, ["del"]).output == "removed\\n"


def test_alias_collision_and_validation_errors():
    cli = click.Group()

    @click.command("list")
    def list_cmd():
        pass

    @click.command("show")
    def show_cmd():
        pass

    @click.command("ls")
    def ls_cmd():
        pass

    cli.add_command(list_cmd, aliases=["ls"])

    # Empty / whitespace alias
    with pytest.raises(ValueError):
        cli.add_command(show_cmd, aliases=[""])
    with pytest.raises(ValueError):
        cli.add_command(show_cmd, aliases=["   "])

    # Alias identical to canonical command name
    with pytest.raises(ValueError):
        cli.add_command(show_cmd, aliases=["show"])

    # Alias colliding with existing command name
    with pytest.raises(ValueError):
        cli.add_command(show_cmd, aliases=["list"])

    # Alias colliding with another command's alias
    with pytest.raises(ValueError):
        cli.add_command(show_cmd, aliases=["ls"])

    # Canonical command colliding with an existing alias
    with pytest.raises(ValueError):
        cli.add_command(ls_cmd)


def test_resolve_alias_respects_token_normalize_func():
    @click.group(context_settings={"token_normalize_func": str.lower})
    @click.pass_context
    def cli(ctx):
        ctx.obj = ctx.invoked_subcommand

    @cli.command("deploy", aliases=["Dep", "d"])
    @click.pass_context
    def deploy(ctx):
        click.echo(f"deployed:{ctx.parent.obj}:{ctx.info_name}")

    runner = CliRunner()
    assert runner.invoke(cli, ["dep"]).output == "deployed:deploy:deploy\\n"
    assert runner.invoke(cli, ["DEP"]).output == "deployed:deploy:deploy\\n"
    assert runner.invoke(cli, ["D"]).output == "deployed:deploy:deploy\\n"
    assert runner.invoke(cli, ["DEPLOY"]).output == "deployed:deploy:deploy\\n"

    ctx = click.Context(cli, token_normalize_func=str.lower)
    assert cli.resolve_alias(ctx, "dep") == "deploy"
    assert cli.resolve_alias(ctx, "DEP") == "deploy"
    assert cli.resolve_alias(ctx, "unknown") == "unknown"
    assert cli.get_command(ctx, "Dep") is deploy
    assert cli.get_command(ctx, "dep") is deploy
    assert cli.get_command(ctx, "missing") is None


def test_help_formatting_deduplicates_aliases_and_hides_hidden_commands():
    @click.group()
    def cli():
        pass

    @cli.command("list", aliases=["ls", "l"], help="List items.")
    def list_cmd():
        pass

    @cli.command("secret", aliases=["sec"], hidden=True, help="Hidden cmd.")
    def secret_cmd():
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "list (ls, l)" in res.output
    assert "secret" not in res.output
    assert "sec" not in res.output
    # Alias must not appear as its own separate command row
    lines = [line.strip() for line in res.output.splitlines()]
    assert not any(line.startswith("ls ") or line == "ls" for line in lines)


def test_fuzzy_no_such_command_suggests_aliases():
    @click.group()
    def cli():
        pass

    @cli.command("status", aliases=["stat"])
    def status_cmd():
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["stta"])
    assert res.exit_code == 2
    assert "stat" in res.output


def test_chained_group_works_with_aliases():
    @click.group(chain=True)
    def cli():
        pass

    @cli.command("build", aliases=["b"])
    def build():
        click.echo("build")

    @cli.command("test", aliases=["t"])
    def test_cmd():
        click.echo("test")

    runner = CliRunner()
    res = runner.invoke(cli, ["b", "t"])
    assert res.exit_code == 0
    assert res.output == "build\\ntest\\n"


def test_command_collection_supports_source_aliases():
    g1 = click.Group()

    @g1.command("status", aliases=["st"])
    def status():
        click.echo("ok-status")

    g2 = click.Group()

    @g2.command("deploy", aliases=["dep"])
    def deploy():
        click.echo("ok-deploy")

    coll = click.CommandCollection(sources=[g1, g2])
    assert coll.get_aliases("status") == ("st",)
    assert coll.get_aliases("deploy") == ("dep",)

    runner = CliRunner()
    assert runner.invoke(coll, ["st"]).output == "ok-status\\n"
    assert runner.invoke(coll, ["dep"]).output == "ok-deploy\\n"

    help_out = runner.invoke(coll, ["--help"]).output
    assert "status (st)" in help_out
    assert "deploy (dep)" in help_out


def test_to_info_dict_backward_compat_and_aliases_exposure():
    plain_group = click.Group("plain")
    plain_group.add_command(click.Command("run"))
    with click.Context(plain_group) as ctx:
        assert "aliases" not in plain_group.to_info_dict(ctx)

    aliased_group = click.Group("aliased")
    aliased_group.add_command(click.Command("run"), aliases=["r", "go"])
    with click.Context(aliased_group) as ctx:
        info = aliased_group.to_info_dict(ctx)
        assert info["aliases"] == {"run": ["r", "go"]}


def test_shell_complete_includes_matching_visible_aliases():
    @click.group()
    def cli():
        pass

    @cli.command("remove", aliases=["rm", "del"])
    def remove_cmd():
        pass

    @cli.command("secret", aliases=["rmsecret"], hidden=True)
    def secret_cmd():
        pass

    comp = ShellComplete(cli, {}, "cli", "_CLI_COMPLETE")
    # Empty incomplete: canonical commands only
    empty_vals = [c.value for c in comp.get_completions([], "")]
    assert empty_vals == ["remove"]

    # Prefix matching alias "rm": returns visible alias, excludes hidden command's alias
    rm_vals = [c.value for c in comp.get_completions([], "rm")]
    assert rm_vals == ["rm"]

    # Prefix matching "r": returns canonical "remove" AND alias "rm"
    r_vals = [c.value for c in comp.get_completions([], "r")]
    assert "remove" in r_vals and "rm" in r_vals


@settings(max_examples=30, deadline=None)
@given(
    alias=st.from_regex(r"[a-z][a-z0-9]{1,8}", fullmatch=True).filter(
        lambda s: s != "target"
    )
)
def test_property_arbitrary_alias_invokes_canonical_command(alias):
    cli = click.Group()

    @cli.command("target", aliases=[alias])
    @click.pass_context
    def target_cmd(ctx):
        click.echo(ctx.info_name)

    runner = CliRunner()
    res = runner.invoke(cli, [alias])
    assert res.exit_code == 0
    assert res.output == "target\\n"
'''


def _tests_config_file_default_map() -> str:
    return '''"""Independent feature tests for Context.load_default_map and click.config_option."""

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
        'log-level = "warning"\\n[serve]\\nmax-workers = 16\\nport = 8080\\n',
        encoding="utf-8",
    )
    ctx_t = click.Context(cmd)
    res_t = ctx_t.load_default_map(toml_cfg)
    assert res_t == {"log_level": "warning", "serve": {"max_workers": 16, "port": 8080}}

    ini_cfg = tmp_path / "cfg.ini"
    ini_cfg.write_text(
        "[DEFAULT]\\nlog-level = info\\n[serve]\\nmax-workers = 4\\nfmt = %Y-%m-%d\\n",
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
        '[tool.my-app]\\nretries = 3\\n[tool.my-app.deploy]\\ndry-run = true\\n',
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
        'host = "from-config"\\nport = 9090\\ndebug = true\\n',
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
    assert r1.output == "from-config:9090:True\\n"

    # Envvar overrides config
    r2 = runner.invoke(serve, ["--config", str(cfg)], env={"APP_HOST": "from-env"})
    assert r2.exit_code == 0
    assert r2.output == "from-env:9090:True\\n"

    # Explicit CLI flag overrides both envvar and config
    r3 = runner.invoke(
        serve,
        ["--config", str(cfg), "--host", "from-cli", "--port", "7000", "--no-debug"],
        env={"APP_HOST": "from-env", "APP_PORT": "6000"},
    )
    assert r3.exit_code == 0
    assert r3.output == "from-cli:7000:False\\n"


def test_config_option_propagates_to_nested_group_subcommands(tmp_path):
    cfg = tmp_path / "app.toml"
    cfg.write_text(
        '[tool.cli]\\nverbose = true\\n[tool.cli.deploy]\\nenv = "staging"\\nreplicas = 5\\n',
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
    assert res.output == "True:staging:5\\n"

    res_override = runner.invoke(cli, ["-f", str(cfg), "deploy", "--replicas", "9"])
    assert res_override.exit_code == 0
    assert res_override.output == "True:staging:9\\n"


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
    assert r_default.output == "ok\\n"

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
'''


def _tests_command_cli_schema_export() -> str:
    return '''"""Independent feature tests for Command.to_cli_schema and click.schema_option."""

from __future__ import annotations

import json
import uuid
from datetime import datetime

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import click
from click.testing import CliRunner


def test_command_to_cli_schema_maps_all_builtin_param_types():
    @click.command("process", help="Process records.", epilog="Done.")
    @click.option("--name", type=str, required=True, help="Record name.")
    @click.option("--count", "-v", count=True)
    @click.option("--port", type=click.IntRange(1, 65535))
    @click.option("--ratio", type=click.FloatRange(0.0, 1.0, min_open=True, max_open=True))
    @click.option("--flag/--no-flag", default=False)
    @click.option("--id", "uid", type=click.UUID)
    @click.option("--when", type=click.DateTime(formats=["%Y-%m-%d"]))
    @click.option("--fmt", type=click.Choice(["json", "yaml"], case_sensitive=False))
    @click.option("--out", type=click.Path(dir_okay=False))
    @click.option("--fp", type=click.File("w"))
    @click.option("--pair", type=(str, int))
    @click.option("--tag", multiple=True, type=str)
    @click.option("--coords", nargs=3, type=float)
    @click.argument("files", nargs=-1, type=click.Path())
    def process(**kwargs):
        pass

    schema = process.to_cli_schema()
    # Must be 100% JSON serializable
    serialized = json.dumps(schema)
    assert isinstance(serialized, str)

    assert schema["schema_version"] == "1.0"
    assert schema["kind"] == "command"
    assert schema["name"] == "process"
    assert schema["epilog"] == "Done."

    opts = {o["name"]: o for o in schema["options"]}
    assert "_click_default_help" not in opts
    assert opts["name"]["schema"] == {"type": "string"}
    assert opts["name"]["required"] is True
    assert opts["count"]["schema"] == {"type": "integer", "minimum": 0}
    assert opts["port"]["schema"] == {"type": "integer", "minimum": 1, "maximum": 65535}
    assert opts["ratio"]["schema"] == {
        "type": "number",
        "exclusiveMinimum": 0.0,
        "exclusiveMaximum": 1.0,
    }
    assert opts["flag"]["schema"] == {"type": "boolean"}
    assert opts["flag"]["secondary_opts"] == ["--no-flag"]
    assert opts["uid"]["schema"] == {"type": "string", "format": "uuid"}
    assert opts["when"]["schema"] == {
        "type": "string",
        "format": "date-time",
        "x-click-formats": ["%Y-%m-%d"],
    }
    assert opts["fmt"]["schema"] == {
        "type": "string",
        "enum": ["json", "yaml"],
        "x-click-case-sensitive": False,
    }
    assert opts["out"]["schema"]["format"] == "path"
    assert opts["out"]["schema"]["x-click-dir-okay"] is False
    assert opts["fp"]["schema"] == {"type": "string", "format": "file", "x-click-mode": "w"}
    assert opts["pair"]["schema"] == {
        "type": "array",
        "prefixItems": [{"type": "string"}, {"type": "integer"}],
        "minItems": 2,
        "maxItems": 2,
    }
    assert opts["tag"]["schema"] == {"type": "array", "items": {"type": "string"}}
    assert opts["coords"]["schema"] == {
        "type": "array",
        "items": {"type": "number"},
        "minItems": 3,
        "maxItems": 3,
    }

    assert len(schema["arguments"]) == 1
    assert schema["arguments"][0]["name"] == "files"
    assert schema["arguments"][0]["schema"]["type"] == "array"


def test_group_to_cli_schema_hidden_and_max_depth_and_cycles():
    @click.group("root")
    @click.option("--secret", hidden=True)
    def root(secret):
        pass

    @root.group("db")
    def db():
        pass

    @db.command("migrate")
    def migrate():
        pass

    @root.command("internal", hidden=True)
    def internal():
        pass

    # Default excludes hidden options and hidden subcommands
    s_default = root.to_cli_schema()
    assert s_default["kind"] == "group"
    assert [o["name"] for o in s_default["options"]] == []
    assert list(s_default["subcommands"].keys()) == ["db"]
    assert list(s_default["subcommands"]["db"]["subcommands"].keys()) == ["migrate"]

    # include_hidden=True includes both
    s_hidden = root.to_cli_schema(include_hidden=True)
    assert [o["name"] for o in s_hidden["options"]] == ["secret"]
    assert "internal" in s_hidden["subcommands"]

    # max_depth=0 stops before subcommands
    s_d0 = root.to_cli_schema(max_depth=0)
    assert s_d0["subcommands"] == {}

    # max_depth=1 includes db but not db.migrate
    s_d1 = root.to_cli_schema(max_depth=1)
    assert "db" in s_d1["subcommands"]
    assert s_d1["subcommands"]["db"]["subcommands"] == {}

    # Negative max_depth raises ValueError on both Group and Command
    with pytest.raises(ValueError):
        root.to_cli_schema(max_depth=-1)
    with pytest.raises(ValueError):
        migrate.to_cli_schema(max_depth=-1)

    # Cyclic group reference does not infinite-loop
    cyclic = click.Group("loop")
    cyclic.add_command(cyclic, name="self")
    s_cyc = cyclic.to_cli_schema()
    assert s_cyc["subcommands"] == {}


def test_to_cli_schema_handles_non_json_defaults_and_custom_types():
    class CustomType(click.ParamType):
        name = "custom_token"

        def convert(self, value, param, ctx):
            return value

    default_uid = uuid.uuid4()
    default_dt = datetime(2026, 1, 2, 3, 4, 5)

    @click.command("special")
    @click.option("--dyn", default=lambda: "computed")
    @click.option("--uid", default=default_uid)
    @click.option("--dt", default=default_dt)
    @click.option("--tok", type=CustomType())
    def special(dyn, uid, dt, tok):
        pass

    schema = special.to_cli_schema()
    json.dumps(schema)  # Must not raise TypeError
    opts = {o["name"]: o for o in schema["options"]}
    assert opts["dyn"]["default"] is None
    assert opts["uid"]["default"] == str(default_uid)
    assert opts["dt"]["default"] == str(default_dt)
    assert opts["tok"]["schema"] == {"type": "string", "x-click-type": "custom_token"}


def test_schema_option_eager_cli_output():
    @click.group("tool")
    @click.schema_option()
    def tool():
        click.echo("ran-tool")

    @tool.command("ping")
    @click.option("--host", required=True)
    def ping(host):
        click.echo(f"pong:{host}")

    runner = CliRunner()
    # Without --schema, command executes normally
    r_normal = runner.invoke(tool, ["ping", "--host", "example.com"])
    assert r_normal.exit_code == 0
    assert "ran-tool" in r_normal.output
    assert "pong:example.com" in r_normal.output

    # Resilient parsing with --schema must not exit
    ctx_res = tool.make_context("tool", ["--schema"], resilient_parsing=True)
    assert ctx_res.resilient_parsing is True

    res = runner.invoke(tool, ["--schema"])
    assert res.exit_code == 0
    data = json.loads(res.output)
    assert data["name"] == "tool"
    assert data["kind"] == "group"
    assert "ping" in data["subcommands"]
    assert "ran-tool" not in res.output


def test_schema_option_custom_decl_and_max_depth():
    @click.group("app")
    @click.schema_option("--dump-schema", max_depth=0, indent=None)
    def app():
        pass

    @app.command("sub")
    def sub():
        pass

    runner = CliRunner()
    res = runner.invoke(app, ["--dump-schema"])
    assert res.exit_code == 0
    # Compact single-line JSON when indent=None
    assert len(res.output.strip().splitlines()) == 1
    data = json.loads(res.output)
    assert data["subcommands"] == {}


@settings(max_examples=25, deadline=None)
@given(
    lo=st.integers(min_value=-100, max_value=50),
    span=st.integers(min_value=0, max_value=100),
    min_open=st.booleans(),
    max_open=st.booleans(),
)
def test_property_int_range_schema_bounds_preserved(lo, span, min_open, max_open):
    hi = lo + span
    if min_open and max_open and hi - lo <= 1:
        hi = lo + 2
    rng = click.IntRange(min=lo, max=hi, min_open=min_open, max_open=max_open)
    cmd = click.Command("r", params=[click.Option(["--n"], type=rng)])
    schema = cmd.to_cli_schema()
    opt_schema = schema["options"][0]["schema"]
    assert opt_schema["type"] == "integer"
    assert opt_schema["exclusiveMinimum" if min_open else "minimum"] == lo
    assert opt_schema["exclusiveMaximum" if max_open else "maximum"] == hi
'''


def _tests_testing_runner_assertions() -> str:
    return '''"""Independent feature tests for Result assertions, ANSI stripping, JSON & invoke_many."""

from __future__ import annotations

import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import click
from click.testing import CliRunner


def test_result_records_duration_ms_and_normalized_argv():
    import time

    @click.command()
    @click.option("--name", default="world")
    @click.option("--sleep-ms", type=int, default=0)
    def greet(name, sleep_ms):
        if sleep_ms:
            time.sleep(sleep_ms / 1000.0)
        click.echo(f"hi {name}")

    runner = CliRunner()
    r1 = runner.invoke(greet, "--name 'Alice Smith' --sleep-ms 25")
    assert r1.exit_code == 0
    assert isinstance(r1.duration_ms, float)
    assert r1.duration_ms >= 15.0
    assert r1.argv == ("--name", "Alice Smith", "--sleep-ms", "25")

    r2 = runner.invoke(greet)
    assert r2.argv == ()
    assert r2.duration_ms >= 0.0

    # Result with exit_code=0 but non-None exception must fail assert_ok()
    from click.testing import Result

    synthetic = Result(runner, b"", b"", b"", None, 0, RuntimeError("unexpected"))
    with pytest.raises(AssertionError):
        synthetic.assert_ok()


def test_result_plain_output_stdout_stderr_strip_ansi():
    @click.command()
    def colored():
        click.secho("hello", fg="green", bold=True)
        click.secho("warn", fg="red", err=True)

    runner = CliRunner()
    res = runner.invoke(colored, color=True)
    assert "\\x1b[" in res.stdout
    assert "\\x1b[" in res.stderr
    assert res.plain_stdout == "hello\\n"
    assert res.plain_stderr == "warn\\n"
    assert "hello" in res.plain_output and "warn" in res.plain_output
    assert "\\x1b[" not in res.plain_output


def test_result_json_parsing_and_error_diagnostics():
    @click.command()
    @click.option("--mode", default="valid")
    def emit(mode):
        if mode == "valid":
            click.echo(json.dumps({"status": "ok", "items": [1, 2, 3]}))
        elif mode == "styled":
            click.secho(json.dumps({"styled": True}), fg="cyan")
        elif mode == "empty":
            return
        else:
            click.echo("not-json-payload")

    runner = CliRunner()
    assert runner.invoke(emit, ["--mode", "valid"]).json() == {
        "status": "ok",
        "items": [1, 2, 3],
    }

    r_styled = runner.invoke(emit, ["--mode", "styled"], color=True)
    with pytest.raises(ValueError):
        r_styled.json(strip_ansi=False)
    assert r_styled.json(strip_ansi=True) == {"styled": True}

    with pytest.raises(ValueError, match="empty"):
        runner.invoke(emit, ["--mode", "empty"]).json()

    with pytest.raises(ValueError, match="not-json-payload"):
        runner.invoke(emit, ["--mode", "bad"]).json()


def test_result_assert_ok_predicates_and_chaining():
    @click.command()
    @click.option("--fail", is_flag=True)
    def cmd(fail):
        if fail:
            raise click.ClickException("boom")
        click.secho("Build v2.4.1 succeeded!", fg="green")

    runner = CliRunner()
    res = runner.invoke(cmd, color=True)
    chained = res.assert_ok(
        contains=["Build", "succeeded"],
        not_contains=["FAILED", "ERROR"],
        regex=r"v\\d+\\.\\d+\\.\\d+",
        strip_ansi=True,
    )
    assert chained is res

    res.assert_ok(expected_output="Build v2.4.1 succeeded!\\n", strip_ansi=True)

    with pytest.raises(AssertionError, match="Output mismatch"):
        res.assert_ok(expected_output="wrong", strip_ansi=True)

    with pytest.raises(AssertionError, match="contain"):
        res.assert_ok(contains="missing-token", strip_ansi=True)

    with pytest.raises(AssertionError, match="NOT to contain"):
        res.assert_ok(not_contains="succeeded", strip_ansi=True)

    with pytest.raises(AssertionError, match="regex"):
        res.assert_ok(regex=r"^NOMATCH$", strip_ansi=True)

    bad = runner.invoke(cmd, ["--fail"])
    with pytest.raises(AssertionError, match="exit_code=1"):
        bad.assert_ok()


def test_result_assert_error_predicates():
    @click.command()
    @click.option("--mode", default="ok")
    def cmd(mode):
        if mode == "usage":
            raise click.UsageError("bad flag")
        if mode == "crash":
            raise RuntimeError("kaboom")
        click.echo("fine")

    runner = CliRunner()
    ok = runner.invoke(cmd, ["--mode", "ok"])
    with pytest.raises(AssertionError, match="non-zero"):
        ok.assert_error()

    err = runner.invoke(cmd, ["--mode", "usage"])
    assert err.assert_error(expected_code=2, contains="bad flag") is err

    with pytest.raises(AssertionError, match="exit_code=1"):
        err.assert_error(expected_code=1)

    crash = runner.invoke(cmd, ["--mode", "crash"])
    assert crash.assert_error(expected_code=1, exception_type=RuntimeError) is crash
    with pytest.raises(AssertionError, match="ValueError"):
        crash.assert_error(exception_type=ValueError)


def test_invoke_many_sequence_stop_on_error_and_shared_env():
    @click.command()
    @click.argument("step")
    @click.option("--prefix", envvar="STEP_PREFIX", default="none")
    @click.option("--fail", is_flag=True)
    def cli(step, prefix, fail):
        if fail:
            raise click.ClickException(f"failed:{step}")
        click.echo(f"{prefix}:{step}")

    runner = CliRunner()
    assert runner.invoke_many(cli, []) == []

    shared = {"STEP_PREFIX": "ci"}
    results = runner.invoke_many(
        cli,
        [["one"], ["two", "--fail"], ["three"]],
        shared_env=shared,
        stop_on_error=False,
    )
    assert len(results) == 3
    assert results[0].assert_ok(expected_output="ci:one\\n")
    assert results[1].assert_error(expected_code=1, contains="failed:two")
    assert results[2].assert_ok(expected_output="ci:three\\n")
    assert shared == {"STEP_PREFIX": "ci"}

    # stop_on_error=True halts after step 2
    stopped = runner.invoke_many(
        cli,
        ["one", "two --fail", "three"],
        shared_env=shared,
        stop_on_error=True,
    )
    assert len(stopped) == 2
    assert stopped[0].exit_code == 0
    assert stopped[1].exit_code == 1

    # Per-call env overrides shared_env without mutating shared_env
    overridden = runner.invoke_many(
        cli,
        [["one"]],
        shared_env=shared,
        env={"STEP_PREFIX": "override"},
    )
    assert overridden[0].output == "override:one\\n"
    assert shared == {"STEP_PREFIX": "ci"}


@settings(max_examples=30, deadline=None)
@given(
    payload=st.dictionaries(
        keys=st.from_regex(r"[a-z]{1,8}", fullmatch=True),
        values=st.one_of(st.integers(-100, 100), st.booleans(), st.text(max_size=12)),
        max_size=6,
    )
)
def test_property_result_json_roundtrip(payload):
    @click.command()
    def emit():
        click.echo(json.dumps(payload))

    runner = CliRunner()
    res = runner.invoke(emit).assert_ok()
    assert res.json() == payload
'''
