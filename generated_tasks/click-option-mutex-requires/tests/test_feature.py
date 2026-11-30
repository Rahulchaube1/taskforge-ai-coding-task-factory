"""Independent feature tests for declarative Option exclusive_group & requires."""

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
    assert r0.exit_code == 0 and r0.output == "False,False,False\n"

    r1 = runner.invoke(cli, ["--json"])
    assert r1.exit_code == 0 and r1.output == "True,False,False\n"

    r2 = runner.invoke(cli, ["--yaml"])
    assert r2.exit_code == 0 and r2.output == "False,True,False\n"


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
    assert res.output == "True-True-4\n"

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
    assert res.output == "True,True\n"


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
    assert r_ok.output == "c.pem|k.pem|ca.pem\n"


def test_requires_satisfied_by_envvar_and_default_map():
    @click.command()
    @click.option("--tls-cert", requires=["tls_key"])
    @click.option("--tls-key", envvar="TLS_KEY")
    def cli(tls_cert, tls_key):
        click.echo(f"{tls_cert}:{tls_key}")

    runner = CliRunner()
    res_env = runner.invoke(cli, ["--tls-cert", "a.pem"], env={"TLS_KEY": "b.pem"})
    assert res_env.exit_code == 0
    assert res_env.output == "a.pem:b.pem\n"

    res_dm = runner.invoke(
        cli, ["--tls-cert", "a.pem"], default_map={"tls_key": "dm.pem"}
    )
    assert res_dm.exit_code == 0
    assert res_dm.output == "a.pem:dm.pem\n"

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
