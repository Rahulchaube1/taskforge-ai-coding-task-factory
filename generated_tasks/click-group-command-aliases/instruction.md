# Feature Specification: First-Class Group Command Aliases with Collision Guard, Normalization & Completion

- **Repository:** `pallets/click` (`https://github.com/pallets/click`)
- **Base Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag `8.5.1`)
- **Working Directory:** `/app`
- **Subsystem:** Group Command Routing & Completion
- **Difficulty:** Hard

---

## Problem Statement

Real-world CLIs (such as `git`, `kubectl`, and `gh`) routinely provide short or alternative **command aliases** (e.g., `list` aliased as `ls` and `l`, or `remove` aliased as `rm` and `del`). Click's `Group` currently requires users to subclass `Group` and override `get_command` manually, which breaks help deduplication, fuzzy typo suggestions, `CommandCollection`, `to_info_dict()`, and shell completion.

Add first-class command alias support to `click.Group` and `click.CommandCollection`.

## Public API & Signatures

### 1. Alias Registration

- Initialize `self._aliases: dict[str, str] = {}` (mapping `alias -> canonical_name`) and `self._command_aliases: dict[str, list[str]] = {}` (mapping `canonical_name -> list[alias]`) in `Group.__init__`.
- Update `Group.add_command`:
  ```python
  def add_command(
      self,
      cmd: Command,
      name: str | None = None,
      aliases: cabc.Sequence[str] | None = None,
  ) -> None:
  ```
- Update `Group.command(...)` and `Group.group(...)` shortcut decorators so passing `aliases=[...]` forwards `aliases` to `self.add_command(cmd, aliases=aliases)` (and does **not** pass unknown `aliases` kwarg into `Command.__init__`).

### 2. Alias Validation & Collision Detection

When registering `aliases` for canonical command `name`:
- Each alias must be a non-empty string (empty/whitespace-only raises `ValueError`).
- An alias equal to the canonical command `name` itself raises `ValueError`.
- Duplicate aliases within the same registration call are deduplicated (preserving order) or rejected? **Preserve order and deduplicate**, EXCEPT if an alias already belongs to a *different* command or matches an *existing* canonical command name, raise `ValueError`.
- Conversely, if `add_command(cmd, name)` registers a canonical command whose `name` collides with an already-registered alias on this group, raise `ValueError`.

### 3. Alias Lookup & Resolution Methods

Add two public methods to `Group`:
- `resolve_alias(self, ctx: Context, cmd_name: str) -> str`:
  - Returns the canonical command name if `cmd_name` is a registered alias (checking `cmd_name` directly, and if not found and `ctx.token_normalize_func` is set, checking normalized aliases against `ctx.token_normalize_func(cmd_name)`).
  - If `cmd_name` is not an alias, returns `cmd_name` unchanged.
- `get_aliases(self, cmd_name: str) -> tuple[str, ...]`:
  - Returns the tuple of registered aliases for canonical command `cmd_name` in registration order (or `()` if none).

Update `Group.get_command(self, ctx, cmd_name)`:
- First look up `self.commands.get(cmd_name)`.
- If not found, resolve via `canonical = self.resolve_alias(ctx, cmd_name)` and return `self.commands.get(canonical)`.

Update `Group.resolve_command(self, ctx, args)`:
- Resolves aliases cleanly (including with `ctx.token_normalize_func`, e.g., case-insensitive aliases!).
- When an alias resolves to a canonical command, the returned `cmd_name` must be the **canonical command name** (so `ctx.invoked_subcommand` and `sub_ctx.info_name` consistently identify the canonical command, and chained groups / `CommandCollection` work identically!).
- When no command or alias matches and `NoSuchCommand` is raised, pass `possibilities` containing **both** canonical command names AND registered aliases (so typo suggestions like `"Did you mean ...?"` work for misspelled aliases too!).

### 4. `CommandCollection` Support

- Override `CommandCollection.resolve_alias` and `CommandCollection.get_aliases` so aliases defined on source groups are discovered, resolved, displayed in `--help`, and suggested in `NoSuchCommand` errors cleanly!

### 5. Help Formatting, Introspection & Shell Completion

- **`Group.format_commands(ctx, formatter)`**:
  - Do **not** list aliases as separate rows.
  - For any visible command that has aliases (via `self.get_aliases(subcommand)`), render the left column as `"{subcommand} ({', '.join(aliases)})"` (e.g., `list (ls, l)`), properly accounting for the formatted label width when computing `limit` for short help wrapping.
  - Hidden commands and their aliases remain hidden.
- **`Group.to_info_dict(ctx)`**:
  - When at least one alias is registered on the group, include `"aliases": {cmd: list(als) for cmd, als in ...}` in `info_dict`.
  - When NO aliases are registered, do **not** include the `"aliases"` key (100% backward compatibility with `test_info_dict.py`).
- **`Group.shell_complete(ctx, incomplete)`**:
  - Always returns matching visible canonical commands (existing behavior).
  - Additionally, if `incomplete` is non-empty, include any visible alias starting with `incomplete` (with `help=command.get_short_help_str()`), without duplicating canonical names.

## Repository Constraints & Verification

1. Preserve **100% backward compatibility** with the existing Click test suite (`pytest`).
2. Respect Click's lightweight import guard (`tests/test_imports.py`): do **not** add new top-level standard-library imports outside `ALLOWED_IMPORTS` (use lazy local imports inside functions/methods when needed).
3. Do **not** alter existing `to_info_dict()` output for commands, groups, or options that do not use the newly added feature.
4. All code must be implemented inside `/app/src/click/`.
