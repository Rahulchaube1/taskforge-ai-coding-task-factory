"""Independent feature tests for Command.to_cli_schema and click.schema_option."""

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
