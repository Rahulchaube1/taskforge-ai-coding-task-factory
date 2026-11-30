"""Independent feature tests for Result assertions, ANSI stripping, JSON & invoke_many."""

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
    assert "\x1b[" in res.stdout
    assert "\x1b[" in res.stderr
    assert res.plain_stdout == "hello\n"
    assert res.plain_stderr == "warn\n"
    assert "hello" in res.plain_output and "warn" in res.plain_output
    assert "\x1b[" not in res.plain_output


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
        regex=r"v\d+\.\d+\.\d+",
        strip_ansi=True,
    )
    assert chained is res

    res.assert_ok(expected_output="Build v2.4.1 succeeded!\n", strip_ansi=True)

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
    assert results[0].assert_ok(expected_output="ci:one\n")
    assert results[1].assert_error(expected_code=1, contains="failed:two")
    assert results[2].assert_ok(expected_output="ci:three\n")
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
    assert overridden[0].output == "override:one\n"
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
