# Feature Specification: Hierarchical JSON/TOML/INI Configuration Loader & Declarative config_option

- **Repository:** `pallets/click` (`https://github.com/pallets/click`)
- **Base Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag `8.5.1`)
- **Working Directory:** `/app`
- **Subsystem:** Context Lifecycle & Config Precedence
- **Difficulty:** Hard

---

## Problem Statement

Click supports `ctx.default_map` for overriding parameter defaults programmatically, but provides no built-in way to load hierarchical configuration files (JSON, TOML, or INI) into `ctx.default_map` with clean merging, key normalization, and standard CLI precedence (`CLI args > environment variables > config file > parameter defaults`).

Implement `Context.load_default_map()` and the eager decorator `click.config_option()`.

## Public API & Signatures

### 1. `Context.load_default_map`

Add a method to `click.Context`:

```python
def load_default_map(
    self,
    path: str | os.PathLike[str],
    *,
    format: str | None = None,
    section: str | None = None,
    merge_strategy: t.Literal["override", "preserve_existing", "replace"] = "override",
) -> dict[str, t.Any]:
```

#### Supported Formats
- `"json"` (auto-detected from `.json`) — parsed via stdlib `json` (lazy import!).
- `"toml"` (auto-detected from `.toml`) — parsed via stdlib `tomllib` (lazy import!).
- `"ini"` (auto-detected from `.ini`, `.cfg`, `.conf`) — parsed via stdlib `configparser.ConfigParser` (interpolated off or `RawConfigParser`? Use `ConfigParser(interpolation=None)` so `%` characters in values don't crash; section names become nested sub-dicts, and `[DEFAULT]` entries are placed at the root mapping if present, while named sections become sub-dictionaries!).
- Format detection is case-insensitive on extension or explicit `format` argument.
- Unsupported or undetectable formats raise `ValueError`.
- Missing file raises `FileNotFoundError`.
- Malformed file content (invalid JSON/TOML/INI) raises `ValueError` with a descriptive message.
- Root parsed document must be a mapping (`dict`); non-mapping JSON roots (e.g., JSON list `[1, 2]`) raise `ValueError`.

#### Section Extraction
- If `section` is specified (supports dotted paths like `"tool.myapp"` or simple keys like `"server"`):
  - Traverse nested mappings by splitting on `"."` (also matching normalized hyphen/underscore keys).
  - If any segment is missing or not a mapping, raise `KeyError` (or `ValueError` when wrapped by `config_option`).

#### Key Normalization (Recursive)
- Recursively normalize all dictionary keys by replacing `"-"` with `"_"` (e.g., `{"log-level": "debug", "serve": {"max-workers": 4}}` -> `{"log_level": "debug", "serve": {"max_workers": 4}}`), while preserving values intact.
- For INI files, coerce simple string values? Keep INI values as strings (Click's `ParamType.convert` automatically converts strings from `default_map` to `int`, `float`, `bool`, etc.!), EXCEPT preserve exact types for JSON and TOML!

#### Merge Strategies into `self.default_map`
- `"override"` (default): Deep-merge loaded config **over** existing `self.default_map` (nested dicts are merged recursively; leaf keys in loaded config overwrite existing keys in `default_map`).
- `"preserve_existing"`: Deep-merge loaded config **under** existing `self.default_map` (existing keys in `default_map` win; loaded config fills only missing keys).
- `"replace"`: Replace `self.default_map` completely with the loaded config dict.
- Any invalid `merge_strategy` raises `ValueError`.
- Returns the resulting `self.default_map` dictionary (guaranteed to be a `dict`).

### 2. `click.config_option` Decorator

Add `config_option` in `click/decorators.py` and export it in `click/__init__.py`:

```python
def config_option(
    *param_decls: str,
    format: str | None = None,
    section: str | None = None,
    merge_strategy: t.Literal["override", "preserve_existing", "replace"] = "override",
    **kwargs: t.Any,
) -> t.Callable[[FC], FC]:
```

- Default option declaration if `param_decls` is empty: `("-c", "--config")` (wait: if user passes custom decls like `"--settings"`, use those; when empty, use `("--config",)` so it never collides with a command's own `-c` option!).
- Configured as `is_eager=True`, `expose_value=False`, `type=Path(exists=False, dir_okay=False)`, with default `help="Load configuration defaults from a JSON, TOML, or INI file."`.
- Callback behavior:
  - If `value is None` or `ctx.resilient_parsing`: return immediately (no-op).
  - Calls `ctx.load_default_map(value, format=format, section=section, merge_strategy=merge_strategy)`.
  - Converts `FileNotFoundError`, `ValueError`, `KeyError`, `OSError` into `click.BadParameter(str(exc), ctx=ctx, param=param)` so the CLI exits cleanly with exit code 2 and a helpful error message!
- Precedence guarantee: Because `config_option` is eager, it populates `ctx.default_map` before non-eager options and subcommands resolve defaults, while explicit CLI flags and environment variables STILL override values loaded from the config file!

## Repository Constraints & Verification

1. Preserve **100% backward compatibility** with the existing Click test suite (`pytest`).
2. Respect Click's lightweight import guard (`tests/test_imports.py`): do **not** add new top-level standard-library imports outside `ALLOWED_IMPORTS` (use lazy local imports inside functions/methods when needed).
3. Do **not** alter existing `to_info_dict()` output for commands, groups, or options that do not use the newly added feature.
4. All code must be implemented inside `/app/src/click/`.
