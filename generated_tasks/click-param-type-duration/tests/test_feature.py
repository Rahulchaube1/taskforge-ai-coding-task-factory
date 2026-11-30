"""Independent feature tests for click.Duration and click.DURATION ParamType."""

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
    assert ok.output == "90\n"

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
