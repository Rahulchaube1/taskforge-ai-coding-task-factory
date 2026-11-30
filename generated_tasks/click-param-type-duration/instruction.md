# Feature Specification: Compound Human-Readable Duration ParamType with Bounds, Clamping & Completion

- **Repository:** `pallets/click` (`https://github.com/pallets/click`)
- **Base Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag `8.5.1`)
- **Working Directory:** `/app`
- **Subsystem:** Type System & Shell Completion
- **Difficulty:** Hard

---

## Problem Statement

Click includes `DateTime`, `IntRange`, and `FloatRange` parameter types, but lacks a first-class parameter type for parsing human-readable **time durations** (e.g., `--timeout 1h30m`, `--backoff 250ms`, `--ttl 7d12h`, `--delay 1.5s`) into Python `datetime.timedelta` objects with range validation, optional clamping, and shell completion.

Implement `click.Duration` and a default singleton `click.DURATION`, exported from both `click.types` and top-level `click`.

## Public API & Signatures

### 1. `click.types.Duration(ParamType[datetime.timedelta])` & `DURATION`

```python
class DurationInfoDict(ParamTypeInfoDict):
    min: float | None
    max: float | None
    clamp: bool
    allow_negative: bool
    default_unit: str

class Duration(ParamType[datetime.timedelta]):
    name = "duration"

    def __init__(
        self,
        min: datetime.timedelta | str | None = None,
        max: datetime.timedelta | str | None = None,
        clamp: bool = False,
        allow_negative: bool = False,
        default_unit: str = "s",
    ) -> None: ...
```

Export `Duration` and `DURATION: t.Final[Duration] = Duration()` in `click.types` and re-export both in `click/__init__.py`.

### 2. Parsing Semantics

Supported duration units (case-insensitive):
| Unit aliases | Meaning | Multiplier (seconds) |
|---|---|---|
| `ms` | milliseconds | `0.001` |
| `s`, `sec`, `secs` | seconds | `1.0` |
| `m`, `min`, `mins` | minutes | `60.0` |
| `h`, `hr`, `hrs` | hours | `3600.0` |
| `d`, `day`, `days` | days | `86400.0` |
| `w`, `wk`, `wks` | weeks | `604800.0` |

Rules:
1. **Valid inputs**:
   - Already a `datetime.timedelta`: bypass string parsing and go directly to sign/range validation.
   - Single-unit strings: `"500ms"`, `"30s"`, `"1.5h"`, `"2days"`, `"1W"`.
   - Compound strings (with optional whitespace between components): `"1h30m"`, `"2d 4h 15m 500ms"`, `"1w2d3h4m5s"`.
   - Bare numbers (integer or decimal, e.g., `"30"`, `"1.5"`, `"-5"`): interpreted using `default_unit`.
   - Optional leading `+` or `-` sign (applies to the entire duration, e.g., `"-1h30m"` equals `-timedelta(hours=1, minutes=30)`).
   - Leading/trailing whitespace is stripped.
2. **Invalid inputs (must call `self.fail(...)`)**:
   - Empty or whitespace-only strings (`""`, `"   "`).
   - Duplicate canonical units in the same expression (e.g., `"1h2h"`, `"5m 10min"` -> both are minutes!).
   - Unknown or unsupported units (e.g., `"5y"`, `"10foo"`, `"3months"`).
   - Malformed numbers or missing numbers (e.g., `"ms"`, `"1.2.3s"`, `"--5s"`, `"nan"`, `"inf"`, `"infs"`).
   - Non-string, non-`timedelta` objects (e.g., `object()`, `["1s"]`).
   - Negative durations (total seconds `< 0`) when `allow_negative=False` (note: `"-0s"` equals `timedelta(0)` which is zero, not negative, and is allowed if within bounds).

### 3. Constructor Validation & Range Bounds

- `default_unit` must be one of the supported unit aliases (case-insensitive, stored in canonical short form: `"ms"`, `"s"`, `"m"`, `"h"`, `"d"`, `"w"`). Invalid `default_unit` raises `ValueError`.
- `min` and `max` may be `None`, `datetime.timedelta`, or a valid duration `str` (parsed at `__init__` time; invalid strings raise `ValueError`).
- If both `min` and `max` are provided and `min > max`, raise `ValueError`.
- If `min` is negative (`min < timedelta(0)`), automatically allow negative values or respect `allow_negative` (if `allow_negative=False` and `min < timedelta(0)`, raise `ValueError`).
- During `convert()`:
  - If `self.min is not None and result < self.min`: clamp to `self.min` when `self.clamp=True`, else `self.fail(...)` with a message containing the range description (e.g., `is not in the range ...`).
  - If `self.max is not None and result > self.max`: clamp to `self.max` when `self.clamp=True`, else `self.fail(...)` with a message containing the range description.

### 4. Metadata, Help & Shell Completion

- `get_metavar(self, param, ctx)` returns `"DURATION"`.
- `to_info_dict(self)` returns:
  ```python
  {
      "param_type": "duration",
      "name": self.name,
      "min": self.min.total_seconds() if self.min is not None else None,
      "max": self.max.total_seconds() if self.max is not None else None,
      "clamp": self.clamp,
      "allow_negative": self.allow_negative,
      "default_unit": self.default_unit,
  }
  ```
- `shell_complete(self, ctx, param, incomplete)`:
  - When `incomplete` is a numeric prefix (e.g., `"5"`, `"1.5"`, `"+10"`, or `"-5"` if `allow_negative=True`), return `CompletionItem` suggestions appending each canonical unit (`"ms"`, `"s"`, `"m"`, `"h"`, `"d"`, `"w"`), filtering out completions whose resulting value violates `min`/`max` when `clamp=False`.
  - When `incomplete` is empty (`""`), return common starter suggestions (`"30s"`, `"1m"`, `"5m"`, `"1h"`, `"1d"`) filtered by `min`/`max` when `clamp=False`.
  - Otherwise return `[]`.

## Repository Constraints & Verification

1. Preserve **100% backward compatibility** with the existing Click test suite (`pytest`).
2. Respect Click's lightweight import guard (`tests/test_imports.py`): do **not** add new top-level standard-library imports outside `ALLOWED_IMPORTS` (use lazy local imports inside functions/methods when needed).
3. Do **not** alter existing `to_info_dict()` output for commands, groups, or options that do not use the newly added feature.
4. All code must be implemented inside `/app/src/click/`.
