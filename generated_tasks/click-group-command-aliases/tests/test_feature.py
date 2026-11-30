"""Independent feature tests for Group command aliases."""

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
        assert res.output == "list:list:list\n"

    res_nested = runner.invoke(cli, ["cfg", "s"])
    assert res_nested.exit_code == 0
    assert res_nested.output == "shown\n"


def test_add_command_registers_and_deduplicates_aliases():
    cli = click.Group()

    @click.command("remove")
    def rm_cmd():
        click.echo("removed")

    cli.add_command(rm_cmd, aliases=["rm", "del", "rm"])
    assert cli.get_aliases("remove") == ("rm", "del")

    runner = CliRunner()
    assert runner.invoke(cli, ["del"]).output == "removed\n"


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
    assert runner.invoke(cli, ["dep"]).output == "deployed:deploy:deploy\n"
    assert runner.invoke(cli, ["DEP"]).output == "deployed:deploy:deploy\n"
    assert runner.invoke(cli, ["D"]).output == "deployed:deploy:deploy\n"
    assert runner.invoke(cli, ["DEPLOY"]).output == "deployed:deploy:deploy\n"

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
    assert res.output == "build\ntest\n"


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
    assert runner.invoke(coll, ["st"]).output == "ok-status\n"
    assert runner.invoke(coll, ["dep"]).output == "ok-deploy\n"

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
    assert res.output == "target\n"
