"""Reference-implementation patch synthesizer operating on an isolated git checkout."""

from __future__ import annotations

import ast
import shutil
import subprocess
import tempfile
from pathlib import Path

from taskforge.discovery.llm_backend import LLMBackend, get_backend
from taskforge.models import FeatureCandidate, RepoProfile


def _replace_once(path: Path, target: str, replacement: str) -> None:
    content = path.read_text(encoding="utf-8")
    count = content.count(target)
    if count != 1:
        raise RuntimeError(
            f"Expected exactly 1 occurrence of anchor in {path.name}, found {count}:\n{target[:120]!r}"
        )
    path.write_text(content.replace(target, replacement, 1), encoding="utf-8")


def _apply_option_mutex_requires(worktree: Path) -> None:
    core_py = worktree / "src" / "click" / "core.py"
    types_py = worktree / "src" / "click" / "types.py"

    # 1. Extend OptionHelpExtra in types.py
    _replace_once(
        types_py,
        """class OptionHelpExtra(t.TypedDict, total=False):
    envvars: tuple[str, ...]
    default: str
    range: str
    required: str""",
        """class OptionHelpExtra(t.TypedDict, total=False):
    envvars: tuple[str, ...]
    default: str
    range: str
    required: str
    exclusive_group: str
    requires: str""",
    )

    # 2. Extend Option.__init__ signature and attributes in core.py
    _replace_once(
        core_py,
        """        show_choices: bool = True,
        show_envvar: bool = False,
        deprecated: bool | str = False,
        **attrs: t.Any,
    ) -> None:""",
        """        show_choices: bool = True,
        show_envvar: bool = False,
        deprecated: bool | str = False,
        exclusive_group: str | None = None,
        requires: cabc.Sequence[str] | str | None = None,
        **attrs: t.Any,
    ) -> None:""",
    )

    _replace_once(
        core_py,
        """        self.allow_from_autoenv = allow_from_autoenv
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar

        # Phase 5: validate. Raises on illegal kwarg combinations.
        self._validate(prompt, deprecated)""",
        """        self.allow_from_autoenv = allow_from_autoenv
        self.show_default = show_default
        self.show_choices = show_choices
        self.show_envvar = show_envvar

        if exclusive_group is not None:
            if not isinstance(exclusive_group, str) or not exclusive_group.strip():
                raise ValueError("'exclusive_group' must be a non-empty string.")
            self.exclusive_group: str | None = exclusive_group.strip()
        else:
            self.exclusive_group = None

        if requires is None:
            self.requires: tuple[str, ...] = ()
        elif isinstance(requires, str):
            if not requires.strip():
                raise ValueError("'requires' entries must be non-empty strings.")
            self.requires = (requires.strip(),)
        else:
            seen_req: list[str] = []
            for req in requires:
                if not isinstance(req, str) or not req.strip():
                    raise ValueError("'requires' entries must be non-empty strings.")
                cleaned = req.strip()
                if cleaned not in seen_req:
                    seen_req.append(cleaned)
            self.requires = tuple(seen_req)

        if self.name and self.name in self.requires:
            raise ValueError(
                f"Option {self.name!r} cannot list itself in 'requires'."
            )

        # Phase 5: validate. Raises on illegal kwarg combinations.
        self._validate(prompt, deprecated)""",
    )

    # 3. Extend Option.to_info_dict (backward-compatible)
    _replace_once(
        core_py,
        """        info_dict.update(
            default=self._hide_unset(self._resolve_lazy_default(self.default)),
            prompt=self.prompt,
            is_flag=self.is_flag,
            flag_value=self.flag_activation_value,
            count=self.count,
            hidden=self.hidden,
        )
        return info_dict""",
        """        info_dict.update(
            default=self._hide_unset(self._resolve_lazy_default(self.default)),
            prompt=self.prompt,
            is_flag=self.is_flag,
            flag_value=self.flag_activation_value,
            count=self.count,
            hidden=self.hidden,
        )
        if self.exclusive_group is not None:
            info_dict["exclusive_group"] = self.exclusive_group
        if self.requires:
            info_dict["requires"] = list(self.requires)
        return info_dict""",
    )

    # 4. Extend Option.get_help_record and Option.get_help_extra
    _replace_once(
        core_py,
        """        if "required" in extra:
            extra_items.append(_(extra["required"]))

        if extra_items:""",
        """        if "required" in extra:
            extra_items.append(_(extra["required"]))
        if "exclusive_group" in extra:
            extra_items.append(extra["exclusive_group"])
        if "requires" in extra:
            extra_items.append(extra["requires"])

        if extra_items:""",
    )

    _replace_once(
        core_py,
        """        if self.required:
            extra["required"] = "required"

        return extra""",
        """        if self.required:
            extra["required"] = "required"

        if self.exclusive_group is not None:
            extra["exclusive_group"] = f"mutually exclusive: {self.exclusive_group}"

        if self.requires:
            by_name = {
                p.name: p for p in ctx.command.get_params(ctx) if p.name is not None
            }
            targets = [
                by_name[req].opts[0]
                if req in by_name and by_name[req].opts
                else req
                for req in self.requires
            ]
            extra["requires"] = f"requires: {', '.join(targets)}"

        return extra""",
    )

    # 5. Add constraint validation in Command.parse_args
    _replace_once(
        core_py,
        """        for name, value in ctx.params.items():
            if value is UNSET:
                ctx.params[name] = None

        if args and not ctx.allow_extra_args and not ctx.resilient_parsing:""",
        """        for name, value in ctx.params.items():
            if value is UNSET:
                ctx.params[name] = None

        if not ctx.resilient_parsing:
            self._validate_option_constraints(ctx)

        if args and not ctx.allow_extra_args and not ctx.resilient_parsing:""",
    )

    _replace_once(
        core_py,
        """        ctx.args = args
        ctx._opt_prefixes.update(parser._opt_prefixes)
        return args

    def invoke(self, ctx: Context) -> t.Any:""",
        """        ctx.args = args
        ctx._opt_prefixes.update(parser._opt_prefixes)
        return args

    def _validate_option_constraints(self, ctx: Context) -> None:
        \"\"\"Validate declarative ``exclusive_group`` and ``requires`` constraints.\"\"\"
        explicit_sources = {
            ParameterSource.COMMANDLINE,
            ParameterSource.ENVIRONMENT,
            ParameterSource.PROMPT,
        }
        params = self.get_params(ctx)
        params_by_name: dict[str, Parameter] = {
            p.name: p for p in params if p.name is not None
        }
        options = [p for p in params if isinstance(p, Option)]

        def _is_explicit(param: Parameter) -> bool:
            if not param.name:
                return False
            return ctx.get_parameter_source(param.name) in explicit_sources

        def _is_satisfied(req_name: str) -> bool:
            src = ctx.get_parameter_source(req_name)
            if src in explicit_sources:
                return True
            if src == ParameterSource.DEFAULT_MAP:
                val = ctx.params.get(req_name)
                return val is not None and val is not False and val != ()
            return False

        # 1. Mutual exclusion groups
        groups: dict[str, list[Option]] = {}
        for opt in options:
            if opt.exclusive_group is not None and _is_explicit(opt):
                groups.setdefault(opt.exclusive_group, []).append(opt)

        for group_name, active_opts in groups.items():
            if len(active_opts) > 1:
                first_hint = active_opts[0].get_error_hint(ctx)
                second_hint = active_opts[1].get_error_hint(ctx)
                raise UsageError(
                    _(
                        "Illegal usage: {opt1} is mutually exclusive with {opt2}"
                        " (group '{group}')."
                    ).format(opt1=first_hint, opt2=second_hint, group=group_name),
                    ctx=ctx,
                )

        # 2. Dependency requirements
        for opt in options:
            if not opt.requires or not _is_explicit(opt):
                continue
            missing_hints: list[str] = []
            for req_name in opt.requires:
                if req_name not in params_by_name:
                    raise UsageError(
                        _(
                            "Illegal usage: {opt} requires unknown parameter"
                            " '{missing}'."
                        ).format(opt=opt.get_error_hint(ctx), missing=req_name),
                        ctx=ctx,
                    )
                if not _is_satisfied(req_name):
                    missing_hints.append(params_by_name[req_name].get_error_hint(ctx))

            if missing_hints:
                raise UsageError(
                    _("Illegal usage: {opt} requires {missing}.").format(
                        opt=opt.get_error_hint(ctx),
                        missing=", ".join(missing_hints),
                    ),
                    ctx=ctx,
                )

    def invoke(self, ctx: Context) -> t.Any:""",
    )


def _apply_param_type_duration(worktree: Path) -> None:
    types_py = worktree / "src" / "click" / "types.py"
    init_py = worktree / "src" / "click" / "__init__.py"

    duration_code = r'''

class DurationInfoDict(ParamTypeInfoDict):
    min: float | None
    max: float | None
    clamp: bool
    allow_negative: bool
    default_unit: str


class Duration(ParamType[t.Any]):
    """Parse human-readable duration strings into :class:`datetime.timedelta`.

    Supports single and compound units (``ms``, ``s``/``sec``/``secs``,
    ``m``/``min``/``mins``, ``h``/``hr``/``hrs``, ``d``/``day``/``days``,
    ``w``/``wk``/``wks``), fractional values, bare numbers interpreted with
    ``default_unit``, optional range bounds ``min``/``max`` with ``clamp``,
    and numeric-prefix shell completion.
    """

    name = "duration"

    _UNIT_ALIASES: t.ClassVar[dict[str, tuple[str, float]]] = {
        "ms": ("ms", 0.001),
        "s": ("s", 1.0),
        "sec": ("s", 1.0),
        "secs": ("s", 1.0),
        "m": ("m", 60.0),
        "min": ("m", 60.0),
        "mins": ("m", 60.0),
        "h": ("h", 3600.0),
        "hr": ("h", 3600.0),
        "hrs": ("h", 3600.0),
        "d": ("d", 86400.0),
        "day": ("d", 86400.0),
        "days": ("d", 86400.0),
        "w": ("w", 604800.0),
        "wk": ("w", 604800.0),
        "wks": ("w", 604800.0),
    }
    _CANONICAL_UNITS: t.ClassVar[tuple[str, ...]] = ("ms", "s", "m", "h", "d", "w")

    def __init__(
        self,
        min: t.Any = None,
        max: t.Any = None,
        clamp: bool = False,
        allow_negative: bool = False,
        default_unit: str = "s",
    ) -> None:
        from datetime import timedelta

        if not isinstance(default_unit, str) or default_unit.lower() not in self._UNIT_ALIASES:
            raise ValueError(f"Unsupported default_unit {default_unit!r}.")
        self.default_unit: str = self._UNIT_ALIASES[default_unit.lower()][0]
        self.clamp = clamp
        self.allow_negative = allow_negative
        self.min: timedelta | None = self._coerce_bound(min, "min")
        self.max: timedelta | None = self._coerce_bound(max, "max")

        if self.min is not None and self.min < timedelta(0) and not self.allow_negative:
            raise ValueError(
                "Negative 'min' duration requires 'allow_negative=True'."
            )
        if self.max is not None and self.max < timedelta(0) and not self.allow_negative:
            raise ValueError(
                "Negative 'max' duration requires 'allow_negative=True'."
            )
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("'min' duration cannot be greater than 'max' duration.")

    def _coerce_bound(self, bound: t.Any, label: str) -> t.Any:
        from datetime import timedelta

        if bound is None:
            return None
        if isinstance(bound, timedelta):
            return bound
        if isinstance(bound, str):
            return self._parse_duration_str(bound)
        raise ValueError(
            f"'{label}' must be a datetime.timedelta, duration string, or None."
        )

    def _parse_duration_str(self, raw: str) -> t.Any:
        import math
        import re
        from datetime import timedelta

        text = raw.strip()
        if not text:
            raise ValueError(f"{raw!r} is not a valid duration.")

        sign = 1.0
        if text[0] == "+":
            text = text[1:].strip()
        elif text[0] == "-":
            sign = -1.0
            text = text[1:].strip()

        if not text:
            raise ValueError(f"{raw!r} is not a valid duration.")

        # Bare number -> apply default_unit
        if re.fullmatch(r"(?:\d+(?:\.\d+)?|\.\d+)", text):
            num = float(text)
            if not math.isfinite(num):
                raise ValueError(f"{raw!r} is not a valid duration.")
            _, mult = self._UNIT_ALIASES[self.default_unit]
            return timedelta(seconds=sign * num * mult)

        token_re = re.compile(r"(\d+(?:\.\d+)?|\.\d+)\s*([A-Za-z]+)")
        pos = 0
        seen_units: set[str] = set()
        total_seconds = 0.0

        while pos < len(text):
            while pos < len(text) and text[pos].isspace():
                pos += 1
            match = token_re.match(text, pos)
            if match is None:
                raise ValueError(f"{raw!r} is not a valid duration.")
            num_str, unit_raw = match.group(1), match.group(2).lower()
            if unit_raw not in self._UNIT_ALIASES:
                raise ValueError(
                    f"Unknown duration unit {match.group(2)!r} in {raw!r}."
                )
            canonical_unit, mult = self._UNIT_ALIASES[unit_raw]
            if canonical_unit in seen_units:
                raise ValueError(
                    f"Duplicate duration unit {canonical_unit!r} in {raw!r}."
                )
            seen_units.add(canonical_unit)
            num = float(num_str)
            if not math.isfinite(num):
                raise ValueError(f"{raw!r} is not a valid duration.")
            total_seconds += num * mult
            pos = match.end()

        if not seen_units:
            raise ValueError(f"{raw!r} is not a valid duration.")

        return timedelta(seconds=sign * total_seconds)

    def _describe_range(self) -> str:
        if self.min is None:
            return f"x<={self.max}"
        if self.max is None:
            return f"x>={self.min}"
        return f"{self.min}<=x<={self.max}"

    def to_info_dict(self) -> DurationInfoDict:
        info_dict = super().to_info_dict()
        info_dict.update(
            param_type="duration",
            min=self.min.total_seconds() if self.min is not None else None,
            max=self.max.total_seconds() if self.max is not None else None,
            clamp=self.clamp,
            allow_negative=self.allow_negative,
            default_unit=self.default_unit,
        )
        return t.cast(DurationInfoDict, info_dict)

    def get_metavar(self, param: Parameter, ctx: Context) -> str:
        return "DURATION"

    def convert(
        self, value: t.Any, param: Parameter | None, ctx: Context | None
    ) -> t.Any:
        from datetime import timedelta

        if isinstance(value, timedelta):
            rv = value
        elif isinstance(value, str):
            try:
                rv = self._parse_duration_str(value)
            except ValueError as exc:
                self.fail(str(exc), param, ctx)
        else:
            self.fail(
                _("{value!r} is not a valid duration.").format(value=value),
                param,
                ctx,
            )

        if rv < timedelta(0) and not self.allow_negative:
            self.fail(
                _("Negative durations are not allowed: {value!r}.").format(value=value),
                param,
                ctx,
            )

        if self.min is not None and rv < self.min:
            if self.clamp:
                return self.min
            self.fail(
                _("{value} is not in the range {range}.").format(
                    value=rv, range=self._describe_range()
                ),
                param,
                ctx,
            )

        if self.max is not None and rv > self.max:
            if self.clamp:
                return self.max
            self.fail(
                _("{value} is not in the range {range}.").format(
                    value=rv, range=self._describe_range()
                ),
                param,
                ctx,
            )

        return rv

    def _within_bounds(self, value: t.Any) -> bool:
        if self.clamp:
            return True
        if self.min is not None and value < self.min:
            return False
        if self.max is not None and value > self.max:
            return False
        return True

    def shell_complete(
        self, ctx: Context, param: Parameter, incomplete: str
    ) -> list[CompletionItem]:
        import re

        from click.shell_completion import CompletionItem

        candidates: list[str] = []
        if incomplete == "":
            candidates = ["30s", "1m", "5m", "1h", "1d"]
        elif re.fullmatch(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)", incomplete):
            if incomplete.startswith("-") and not self.allow_negative:
                return []
            candidates = [f"{incomplete}{u}" for u in self._CANONICAL_UNITS]
        else:
            return []

        items: list[CompletionItem] = []
        for cand in candidates:
            try:
                parsed = self._parse_duration_str(cand)
            except ValueError:
                continue
            if self._within_bounds(parsed):
                items.append(CompletionItem(cand))
        return items

    def __repr__(self) -> str:
        return (
            f"Duration(min={self.min!r}, max={self.max!r}, "
            f"clamp={self.clamp!r}, allow_negative={self.allow_negative!r}, "
            f"default_unit={self.default_unit!r})"
        )
'''

    _replace_once(
        types_py,
        """#: A UUID parameter.
UUID: t.Final[UUIDParameterType] = UUIDParameterType()""",
        duration_code
        + """

#: A UUID parameter.
UUID: t.Final[UUIDParameterType] = UUIDParameterType()

#: A human-readable duration parameter parsing strings into :class:`datetime.timedelta`.
DURATION: t.Final[Duration] = Duration()""",
    )

    _replace_once(
        init_py,
        """from .types import DateTime as DateTime""",
        """from .types import DateTime as DateTime
from .types import DURATION as DURATION
from .types import Duration as Duration""",
    )


def _apply_group_command_aliases(worktree: Path) -> None:
    core_py = worktree / "src" / "click" / "core.py"

    # 1. Initialize alias maps in Group.__init__
    _replace_once(
        core_py,
        """        #: The registered subcommands by their exported names.
        self.commands = commands""",
        """        #: The registered subcommands by their exported names.
        self.commands = commands
        #: Mapping of registered alias -> canonical command name.
        self._aliases: dict[str, str] = {}
        #: Mapping of canonical command name -> ordered list of aliases.
        self._command_aliases: dict[str, list[str]] = {}""",
    )

    # 2. Update Group.to_info_dict (backward-compatible)
    _replace_once(
        core_py,
        """        info_dict.update(commands=commands, chain=self.chain)
        return info_dict""",
        """        info_dict.update(commands=commands, chain=self.chain)
        aliases_map = {
            cmd_name: list(als)
            for cmd_name, als in self._command_aliases.items()
            if als
        }
        if aliases_map:
            info_dict["aliases"] = aliases_map
        return info_dict""",
    )

    # 3. Update Group.add_command + add resolve_alias / get_aliases
    _replace_once(
        core_py,
        """    def add_command(self, cmd: Command, name: str | None = None) -> None:
        \"\"\"Registers another :class:`Command` with this group.  If the name
        is not provided, the name of the command is used.
        \"\"\"
        name = name or cmd.name
        if name is None:
            raise TypeError("Command has no name.")
        _check_nested_chain(self, name, cmd, register=True)
        self.commands[name] = cmd""",
        """    def add_command(
        self,
        cmd: Command,
        name: str | None = None,
        aliases: cabc.Sequence[str] | None = None,
    ) -> None:
        \"\"\"Registers another :class:`Command` with this group.  If the name
        is not provided, the name of the command is used. Optional ``aliases``
        register alternative invocation names pointing to ``name``.
        \"\"\"
        name = name or cmd.name
        if name is None:
            raise TypeError("Command has no name.")
        if name in self._aliases:
            raise ValueError(
                f"Command name {name!r} collides with existing alias for"
                f" {self._aliases[name]!r}."
            )
        _check_nested_chain(self, name, cmd, register=True)

        normalized_aliases: list[str] = []
        if aliases is not None:
            for alias in aliases:
                if not isinstance(alias, str) or not alias.strip():
                    raise ValueError("Command aliases must be non-empty strings.")
                if alias == name:
                    raise ValueError(
                        f"Alias {alias!r} cannot be identical to command name {name!r}."
                    )
                if alias in self.commands:
                    raise ValueError(
                        f"Alias {alias!r} collides with existing command {alias!r}."
                    )
                existing_owner = self._aliases.get(alias)
                if existing_owner is not None and existing_owner != name:
                    raise ValueError(
                        f"Alias {alias!r} is already registered for command"
                        f" {existing_owner!r}."
                    )
                if alias not in normalized_aliases:
                    normalized_aliases.append(alias)

        self.commands[name] = cmd
        if normalized_aliases:
            existing_list = self._command_aliases.setdefault(name, [])
            for alias in normalized_aliases:
                self._aliases[alias] = name
                if alias not in existing_list:
                    existing_list.append(alias)

    def resolve_alias(self, ctx: Context, cmd_name: str) -> str:
        \"\"\"Resolve a registered command alias to its canonical command name.\"\"\"
        if cmd_name in self._aliases:
            return self._aliases[cmd_name]
        if ctx.token_normalize_func is not None:
            norm = ctx.token_normalize_func(cmd_name)
            if norm in self._aliases:
                return self._aliases[norm]
            for alias, canonical in self._aliases.items():
                if ctx.token_normalize_func(alias) == norm:
                    return canonical
        return cmd_name

    def get_aliases(self, cmd_name: str) -> tuple[str, ...]:
        \"\"\"Return registered aliases for ``cmd_name`` in registration order.\"\"\"
        return tuple(self._command_aliases.get(cmd_name, ()))""",
    )

    # 4. Forward aliases in Group.command() and Group.group()
    _replace_once(
        core_py,
        """        if self.command_class and kwargs.get("cls") is None:
            kwargs["cls"] = self.command_class

        def decorator(f: t.Callable[..., t.Any]) -> Command:
            cmd: Command = command(*args, **kwargs)(f)
            self.add_command(cmd)
            return cmd""",
        """        aliases = kwargs.pop("aliases", None)

        if self.command_class and kwargs.get("cls") is None:
            kwargs["cls"] = self.command_class

        def decorator(f: t.Callable[..., t.Any]) -> Command:
            cmd: Command = command(*args, **kwargs)(f)
            self.add_command(cmd, aliases=aliases)
            return cmd""",
    )

    _replace_once(
        core_py,
        """        if self.group_class is not None and kwargs.get("cls") is None:
            if self.group_class is type:
                kwargs["cls"] = type(self)
            else:
                kwargs["cls"] = self.group_class

        def decorator(f: t.Callable[..., t.Any]) -> Group:
            cmd: Group = group(*args, **kwargs)(f)
            self.add_command(cmd)
            return cmd""",
        """        aliases = kwargs.pop("aliases", None)

        if self.group_class is not None and kwargs.get("cls") is None:
            if self.group_class is type:
                kwargs["cls"] = type(self)
            else:
                kwargs["cls"] = self.group_class

        def decorator(f: t.Callable[..., t.Any]) -> Group:
            cmd: Group = group(*args, **kwargs)(f)
            self.add_command(cmd, aliases=aliases)
            return cmd""",
    )

    # 5. Update Group.get_command, format_commands, resolve_command, shell_complete
    _replace_once(
        core_py,
        """    def get_command(self, ctx: Context, cmd_name: str) -> Command | None:
        \"\"\"Given a context and a command name, this returns a :class:`Command`
        object if it exists or returns ``None``.
        \"\"\"
        return self.commands.get(cmd_name)""",
        """    def get_command(self, ctx: Context, cmd_name: str) -> Command | None:
        \"\"\"Given a context and a command name, this returns a :class:`Command`
        object if it exists or returns ``None``.
        \"\"\"
        cmd = self.commands.get(cmd_name)
        if cmd is not None:
            return cmd
        canonical = self.resolve_alias(ctx, cmd_name)
        if canonical != cmd_name:
            return self.commands.get(canonical)
        return None""",
    )

    _replace_once(
        core_py,
        """        # allow for 3 times the default spacing
        if len(commands):
            limit = formatter.width - 6 - max(len(cmd[0]) for cmd in commands)

            rows = []
            for subcommand, cmd in commands:
                help = cmd.get_short_help_str(limit)
                rows.append((subcommand, help))""",
        """        # allow for 3 times the default spacing
        if len(commands):
            labeled = []
            for subcommand, cmd in commands:
                cmd_aliases = self.get_aliases(subcommand)
                label = (
                    f"{subcommand} ({', '.join(cmd_aliases)})"
                    if cmd_aliases
                    else subcommand
                )
                labeled.append((label, cmd))

            limit = formatter.width - 6 - max(len(item[0]) for item in labeled)

            rows = []
            for label, cmd in labeled:
                help = cmd.get_short_help_str(limit)
                rows.append((label, help))""",
    )

    _replace_once(
        core_py,
        """        # Get the command
        cmd = self.get_command(ctx, cmd_name)

        # If we can't find the command but there is a normalization
        # function available, we try with that one.
        if cmd is None and ctx.token_normalize_func is not None:
            cmd_name = ctx.token_normalize_func(cmd_name)
            cmd = self.get_command(ctx, cmd_name)

        # If we don't find the command we want to show an error message
        # to the user that it was not provided.  However, there is
        # something else we should do: if the first argument looks like
        # an option we want to kick off parsing again for arguments to
        # resolve things like --help which now should go to the main
        # place.
        if cmd is None and not ctx.resilient_parsing:
            if _split_opt(cmd_name)[0]:
                self.parse_args(ctx, args)
            raise NoSuchCommand(cmd_name, possibilities=self.commands, ctx=ctx)
        return cmd_name if cmd else None, cmd, args[1:]""",
        """        # Resolve alias to canonical name when registered
        canonical_name = self.resolve_alias(ctx, cmd_name)
        cmd = self.get_command(ctx, canonical_name)
        if cmd is not None:
            cmd_name = canonical_name

        # If we can't find the command but there is a normalization
        # function available, we try with that one.
        if cmd is None and ctx.token_normalize_func is not None:
            norm_name = ctx.token_normalize_func(cmd_name)
            canonical_norm = self.resolve_alias(ctx, norm_name)
            cmd = self.get_command(ctx, canonical_norm)
            cmd_name = canonical_norm if cmd is not None else norm_name

        # If we don't find the command we want to show an error message
        # to the user that it was not provided.  However, there is
        # something else we should do: if the first argument looks like
        # an option we want to kick off parsing again for arguments to
        # resolve things like --help which now should go to the main
        # place.
        if cmd is None and not ctx.resilient_parsing:
            if _split_opt(cmd_name)[0]:
                self.parse_args(ctx, args)
            possibilities = self._collect_all_command_names(ctx)
            raise NoSuchCommand(cmd_name, possibilities=possibilities, ctx=ctx)
        return cmd_name if cmd else None, cmd, args[1:]

    def _collect_all_command_names(self, ctx: Context) -> list[str]:
        names = list(self.list_commands(ctx))
        for cmd_name in list(names):
            for alias in self.get_aliases(cmd_name):
                if alias not in names:
                    names.append(alias)
        for alias in self._aliases:
            if alias not in names:
                names.append(alias)
        return names""",
    )

    _replace_once(
        core_py,
        """        results = [
            CompletionItem(name, help=command.get_short_help_str())
            for name, command in _complete_visible_commands(ctx, incomplete)
        ]
        results.extend(super().shell_complete(ctx, incomplete))
        return results""",
        """        results = [
            CompletionItem(name, help=command.get_short_help_str())
            for name, command in _complete_visible_commands(ctx, incomplete)
        ]
        if incomplete:
            seen_values = {item.value for item in results}
            for cmd_name in self.list_commands(ctx):
                command = self.get_command(ctx, cmd_name)
                if command is None or command.hidden:
                    continue
                for alias in self.get_aliases(cmd_name):
                    if alias.startswith(incomplete) and alias not in seen_values:
                        results.append(
                            CompletionItem(alias, help=command.get_short_help_str())
                        )
                        seen_values.add(alias)
        results.extend(super().shell_complete(ctx, incomplete))
        return results""",
    )

    # 6. Support aliases across CommandCollection sources
    _replace_once(
        core_py,
        """    def list_commands(self, ctx: Context) -> list[str]:
        rv: set[str] = set(super().list_commands(ctx))

        for source in self.sources:
            rv.update(source.list_commands(ctx))

        return sorted(rv)""",
        """    def resolve_alias(self, ctx: Context, cmd_name: str) -> str:
        resolved = super().resolve_alias(ctx, cmd_name)
        if resolved != cmd_name:
            return resolved
        for source in self.sources:
            src_resolved = source.resolve_alias(ctx, cmd_name)
            if src_resolved != cmd_name:
                return src_resolved
        return cmd_name

    def get_aliases(self, cmd_name: str) -> tuple[str, ...]:
        aliases = list(super().get_aliases(cmd_name))
        for source in self.sources:
            for alias in source.get_aliases(cmd_name):
                if alias not in aliases:
                    aliases.append(alias)
        return tuple(aliases)

    def list_commands(self, ctx: Context) -> list[str]:
        rv: set[str] = set(super().list_commands(ctx))

        for source in self.sources:
            rv.update(source.list_commands(ctx))

        return sorted(rv)""",
    )


def _apply_config_file_default_map(worktree: Path) -> None:
    core_py = worktree / "src" / "click" / "core.py"
    decorators_py = worktree / "src" / "click" / "decorators.py"
    init_py = worktree / "src" / "click" / "__init__.py"

    # 1. Add Context.load_default_map in core.py (all non-allowlisted imports stay lazy!)
    _replace_once(
        core_py,
        """    def lookup_default(self, name: str, call: bool = True) -> t.Any | None:""",
        """    def load_default_map(
        self,
        path: str | os.PathLike[str],
        *,
        format: str | None = None,
        section: str | None = None,
        merge_strategy: t.Literal["override", "preserve_existing", "replace"] = "override",
    ) -> dict[str, t.Any]:
        \"\"\"Load a JSON, TOML, or INI config file and merge it into ``self.default_map``.

        Keys are recursively normalized (``-`` -> ``_``) to match Click parameter names.
        \"\"\"
        if merge_strategy not in ("override", "preserve_existing", "replace"):
            raise ValueError(
                f"Unsupported merge_strategy {merge_strategy!r}; expected"
                " 'override', 'preserve_existing', or 'replace'."
            )

        file_path = os.fspath(path)
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"Configuration file not found: {file_path}")

        fmt = format.lower() if format is not None else None
        if fmt is None:
            _, ext = os.path.splitext(file_path)
            ext_lower = ext.lower()
            if ext_lower == ".json":
                fmt = "json"
            elif ext_lower == ".toml":
                fmt = "toml"
            elif ext_lower in (".ini", ".cfg", ".conf"):
                fmt = "ini"
            else:
                raise ValueError(
                    f"Could not detect configuration format for {file_path!r};"
                    " pass format='json', 'toml', or 'ini'."
                )

        if fmt == "json":
            import json

            try:
                with open(file_path, encoding="utf-8") as fp:
                    loaded = json.load(fp)
            except Exception as exc:
                raise ValueError(
                    f"Failed to parse JSON config {file_path!r}: {exc}"
                ) from exc
        elif fmt == "toml":
            import tomllib

            try:
                with open(file_path, "rb") as fp:
                    loaded = tomllib.load(fp)
            except Exception as exc:
                raise ValueError(
                    f"Failed to parse TOML config {file_path!r}: {exc}"
                ) from exc
        elif fmt == "ini":
            import configparser

            parser = configparser.ConfigParser(interpolation=None)
            try:
                with open(file_path, encoding="utf-8") as fp:
                    parser.read_file(fp)
            except Exception as exc:
                raise ValueError(
                    f"Failed to parse INI config {file_path!r}: {exc}"
                ) from exc
            loaded = dict(parser.defaults())
            for sec_name in parser.sections():
                loaded[sec_name] = {
                    k: v
                    for k, v in parser.items(sec_name)
                    if k not in parser.defaults() or v != parser.defaults()[k]
                }
        else:
            raise ValueError(
                f"Unsupported configuration format {fmt!r}; expected 'json', 'toml', or 'ini'."
            )

        if not isinstance(loaded, dict):
            raise ValueError(
                f"Configuration root in {file_path!r} must be a mapping, got"
                f" {type(loaded).__name__}."
            )

        def _normalize(obj: t.Any) -> t.Any:
            if isinstance(obj, dict):
                return {
                    str(k).replace("-", "_"): _normalize(v) for k, v in obj.items()
                }
            return obj

        normalized: dict[str, t.Any] = _normalize(loaded)

        if section is not None:
            current: t.Any = normalized
            for part in section.split("."):
                norm_part = part.replace("-", "_")
                if not isinstance(current, dict) or norm_part not in current:
                    raise KeyError(
                        f"Configuration section {section!r} not found in {file_path!r}."
                    )
                current = current[norm_part]
            if not isinstance(current, dict):
                raise ValueError(
                    f"Configuration section {section!r} in {file_path!r} must be a mapping."
                )
            normalized = current

        def _deep_merge(
            base: dict[str, t.Any], incoming: dict[str, t.Any], overwrite: bool
        ) -> dict[str, t.Any]:
            result = dict(base)
            for key, val in incoming.items():
                if (
                    key in result
                    and isinstance(result[key], dict)
                    and isinstance(val, dict)
                ):
                    result[key] = _deep_merge(result[key], val, overwrite=overwrite)
                elif overwrite or key not in result:
                    result[key] = val
            return result

        existing = dict(self.default_map) if self.default_map is not None else {}
        if merge_strategy == "replace":
            merged = normalized
        elif merge_strategy == "override":
            merged = _deep_merge(existing, normalized, overwrite=True)
        else:
            merged = _deep_merge(existing, normalized, overwrite=False)

        self.default_map = merged
        return merged

    def lookup_default(self, name: str, call: bool = True) -> t.Any | None:""",
    )

    # 2. Add click.config_option in decorators.py
    _replace_once(
        decorators_py,
        """    kwargs.setdefault("help", _("Show this message and exit."))
    kwargs.setdefault("callback", show_help)

    return option(*param_decls, **kwargs)""",
        """    kwargs.setdefault("help", _("Show this message and exit."))
    kwargs.setdefault("callback", show_help)

    return option(*param_decls, **kwargs)


def config_option(
    *param_decls: str,
    format: str | None = None,
    section: str | None = None,
    merge_strategy: t.Literal["override", "preserve_existing", "replace"] = "override",
    **kwargs: t.Any,
) -> t.Callable[[FC], FC]:
    \"\"\"Pre-configured eager option that loads a JSON, TOML, or INI file into
    ``ctx.default_map`` before non-eager options and subcommands resolve defaults.
    \"\"\"
    from .exceptions import BadParameter
    from .types import Path

    def _load_config(ctx: Context, param: Parameter, value: str | None) -> None:
        if value is None or ctx.resilient_parsing:
            return
        try:
            ctx.load_default_map(
                value,
                format=format,
                section=section,
                merge_strategy=merge_strategy,
            )
        except (FileNotFoundError, ValueError, KeyError, OSError) as exc:
            raise BadParameter(str(exc), ctx=ctx, param=param) from exc

    if not param_decls:
        param_decls = ("--config",)

    kwargs.setdefault("type", Path(exists=False, dir_okay=False))
    kwargs.setdefault("expose_value", False)
    kwargs.setdefault("is_eager", True)
    kwargs.setdefault(
        "help", _("Load configuration defaults from a JSON, TOML, or INI file.")
    )
    kwargs["callback"] = _load_config
    return option(*param_decls, **kwargs)""",
    )

    # 3. Export config_option in click/__init__.py
    _replace_once(
        init_py,
        """from .decorators import command as command""",
        """from .decorators import command as command
from .decorators import config_option as config_option""",
    )


def _apply_command_cli_schema_export(worktree: Path) -> None:
    core_py = worktree / "src" / "click" / "core.py"
    decorators_py = worktree / "src" / "click" / "decorators.py"
    init_py = worktree / "src" / "click" / "__init__.py"

    # 1. Add helper & Command.to_cli_schema in core.py
    schema_helpers = '''
def _json_safe_value(value: t.Any) -> t.Any:
    if value is None or value is UNSET or callable(value):
        return None
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, enum.Enum):
        return _json_safe_value(value.value)
    if isinstance(value, (list, tuple)):
        return [_json_safe_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe_value(v) for k, v in value.items()}
    return str(value)


def _param_type_to_json_schema(param_type: types.ParamType[t.Any]) -> dict[str, t.Any]:
    if isinstance(param_type, types.Choice):
        return {
            "type": "string",
            "enum": [str(c) for c in param_type.choices],
            "x-click-case-sensitive": param_type.case_sensitive,
        }
    if isinstance(param_type, types.IntRange):
        schema: dict[str, t.Any] = {"type": "integer"}
        if param_type.min is not None:
            schema["exclusiveMinimum" if param_type.min_open else "minimum"] = (
                param_type.min
            )
        if param_type.max is not None:
            schema["exclusiveMaximum" if param_type.max_open else "maximum"] = (
                param_type.max
            )
        return schema
    if isinstance(param_type, types.FloatRange):
        schema = {"type": "number"}
        if param_type.min is not None:
            schema["exclusiveMinimum" if param_type.min_open else "minimum"] = (
                param_type.min
            )
        if param_type.max is not None:
            schema["exclusiveMaximum" if param_type.max_open else "maximum"] = (
                param_type.max
            )
        return schema
    if isinstance(param_type, types.IntParamType):
        return {"type": "integer"}
    if isinstance(param_type, types.FloatParamType):
        return {"type": "number"}
    if isinstance(param_type, types.BoolParamType):
        return {"type": "boolean"}
    if isinstance(param_type, types.UUIDParameterType):
        return {"type": "string", "format": "uuid"}
    if isinstance(param_type, types.DateTime):
        return {
            "type": "string",
            "format": "date-time",
            "x-click-formats": list(param_type.formats),
        }
    if isinstance(param_type, types.Path):
        return {
            "type": "string",
            "format": "path",
            "x-click-exists": param_type.exists,
            "x-click-file-okay": param_type.file_okay,
            "x-click-dir-okay": param_type.dir_okay,
        }
    if isinstance(param_type, types.File):
        return {
            "type": "string",
            "format": "file",
            "x-click-mode": param_type.mode,
        }
    if isinstance(param_type, types.Tuple):
        return {
            "type": "array",
            "prefixItems": [_param_type_to_json_schema(sub) for sub in param_type.types],
            "minItems": len(param_type.types),
            "maxItems": len(param_type.types),
        }
    if isinstance(param_type, (types.StringParamType, types.UnprocessedParamType)):
        return {"type": "string"}
    return {"type": "string", "x-click-type": param_type.name}


def _parameter_schema(param: Parameter) -> dict[str, t.Any]:
    if isinstance(param, Option) and param.count:
        return {"type": "integer", "minimum": 0}
    item_schema = _param_type_to_json_schema(param.type)
    if param.multiple or param.nargs == -1:
        return {"type": "array", "items": item_schema}
    if param.nargs > 1 and not isinstance(param.type, types.Tuple):
        return {
            "type": "array",
            "items": item_schema,
            "minItems": param.nargs,
            "maxItems": param.nargs,
        }
    return item_schema
'''

    _replace_once(
        core_py,
        """    def to_info_dict(self, ctx: Context) -> dict[str, t.Any]:
        return {
            "name": self.name,
            "params": [param.to_info_dict() for param in self.get_params(ctx)],
            "help": self.help,
            "epilog": self.epilog,
            "short_help": self.short_help,
            "hidden": self.hidden,
            "deprecated": self.deprecated,
        }""",
        """    def to_info_dict(self, ctx: Context) -> dict[str, t.Any]:
        return {
            "name": self.name,
            "params": [param.to_info_dict() for param in self.get_params(ctx)],
            "help": self.help,
            "epilog": self.epilog,
            "short_help": self.short_help,
            "hidden": self.hidden,
            "deprecated": self.deprecated,
        }

    def to_cli_schema(
        self,
        ctx: Context | None = None,
        *,
        include_hidden: bool = False,
        max_depth: int | None = None,
        _visited: frozenset[int] | None = None,
    ) -> dict[str, t.Any]:
        \"\"\"Return a JSON-Schema-aligned representation of this command.\"\"\"
        if max_depth is not None and max_depth < 0:
            raise ValueError("'max_depth' must be >= 0 or None.")
        if ctx is None:
            ctx = self.context_class(self, info_name=self.name, resilient_parsing=True)

        options_list: list[dict[str, t.Any]] = []
        arguments_list: list[dict[str, t.Any]] = []
        for param in self.get_params(ctx):
            if param.name == _HELP_OPTION_STORAGE_NAME:
                continue
            if isinstance(param, Option):
                if param.hidden and not include_hidden:
                    continue
                raw_default = param._resolve_lazy_default(param.default)
                options_list.append(
                    {
                        "name": param.name,
                        "opts": list(param.opts),
                        "secondary_opts": list(param.secondary_opts),
                        "required": bool(param.required),
                        "default": _json_safe_value(raw_default),
                        "envvar": (
                            list(param.envvar)
                            if isinstance(param.envvar, (list, tuple))
                            else param.envvar
                        ),
                        "is_flag": bool(param.is_flag),
                        "count": bool(param.count),
                        "multiple": bool(param.multiple),
                        "nargs": param.nargs,
                        "help": param.help,
                        "hidden": bool(param.hidden),
                        "deprecated": param.deprecated,
                        "schema": _parameter_schema(param),
                    }
                )
            elif isinstance(param, Argument):
                arguments_list.append(
                    {
                        "name": param.name,
                        "required": bool(param.required),
                        "default": _json_safe_value(param.default),
                        "nargs": param.nargs,
                        "envvar": (
                            list(param.envvar)
                            if isinstance(param.envvar, (list, tuple))
                            else param.envvar
                        ),
                        "schema": _parameter_schema(param),
                    }
                )

        return {
            "schema_version": "1.0",
            "kind": "command",
            "name": self.name,
            "help": self.help,
            "short_help": self.get_short_help_str(),
            "epilog": self.epilog,
            "deprecated": self.deprecated,
            "hidden": self.hidden,
            "options": options_list,
            "arguments": arguments_list,
        }""",
    )

    _replace_once(
        core_py,
        """class Command:""",
        schema_helpers + "\n\nclass Command:",
    )

    # 2. Override Group.to_cli_schema with recursion, max_depth & cycle protection
    _replace_once(
        core_py,
        """        info_dict.update(commands=commands, chain=self.chain)
        return info_dict""",
        """        info_dict.update(commands=commands, chain=self.chain)
        return info_dict

    def to_cli_schema(
        self,
        ctx: Context | None = None,
        *,
        include_hidden: bool = False,
        max_depth: int | None = None,
        _visited: frozenset[int] | None = None,
    ) -> dict[str, t.Any]:
        if max_depth is not None and max_depth < 0:
            raise ValueError("'max_depth' must be >= 0 or None.")
        if ctx is None:
            ctx = self.context_class(self, info_name=self.name, resilient_parsing=True)

        schema = super().to_cli_schema(
            ctx,
            include_hidden=include_hidden,
            max_depth=max_depth,
            _visited=_visited,
        )
        schema["kind"] = "group"
        schema["chain"] = self.chain

        visited = (_visited or frozenset()) | {id(self)}
        subcommands: dict[str, dict[str, t.Any]] = {}
        if max_depth is None or max_depth > 0:
            next_depth = None if max_depth is None else max_depth - 1
            for cmd_name in self.list_commands(ctx):
                cmd = self.get_command(ctx, cmd_name)
                if cmd is None:
                    continue
                if cmd.hidden and not include_hidden:
                    continue
                if id(cmd) in visited:
                    continue
                sub_ctx = ctx._make_sub_context(cmd)
                with sub_ctx.scope(cleanup=False):
                    subcommands[cmd_name] = cmd.to_cli_schema(
                        sub_ctx,
                        include_hidden=include_hidden,
                        max_depth=next_depth,
                        _visited=visited,
                    )

        schema["subcommands"] = subcommands
        return schema""",
    )

    # 3. Add click.schema_option in decorators.py
    _replace_once(
        decorators_py,
        """    kwargs.setdefault("help", _("Show this message and exit."))
    kwargs.setdefault("callback", show_help)

    return option(*param_decls, **kwargs)""",
        """    kwargs.setdefault("help", _("Show this message and exit."))
    kwargs.setdefault("callback", show_help)

    return option(*param_decls, **kwargs)


def schema_option(
    *param_decls: str,
    include_hidden: bool = False,
    max_depth: int | None = None,
    indent: int | None = 2,
    **kwargs: t.Any,
) -> t.Callable[[FC], FC]:
    \"\"\"Pre-configured eager option that prints the JSON CLI schema and exits.\"\"\"

    def show_schema(ctx: Context, param: Parameter, value: bool) -> None:
        if not value or ctx.resilient_parsing:
            return
        import json

        payload = ctx.command.to_cli_schema(
            ctx, include_hidden=include_hidden, max_depth=max_depth
        )
        echo(json.dumps(payload, indent=indent), color=ctx.color)
        ctx.exit(0)

    if not param_decls:
        param_decls = ("--schema",)

    kwargs.setdefault("is_flag", True)
    kwargs.setdefault("expose_value", False)
    kwargs.setdefault("is_eager", True)
    kwargs.setdefault("help", _("Print the CLI schema as JSON and exit."))
    kwargs["callback"] = show_schema
    return option(*param_decls, **kwargs)""",
    )

    # 4. Export schema_option in click/__init__.py
    _replace_once(
        init_py,
        """from .decorators import password_option as password_option""",
        """from .decorators import password_option as password_option
from .decorators import schema_option as schema_option""",
    )


def _apply_testing_runner_assertions_clean(worktree: Path) -> None:
    testing_py = worktree / "src" / "click" / "testing.py"

    _replace_once(
        testing_py,
        """    exit_code: int
    exception: BaseException | None
    exc_info: ExceptionInfo | None

    def __init__(
        self,
        runner: CliRunner,
        stdout_bytes: bytes,
        stderr_bytes: bytes,
        output_bytes: bytes,
        return_value: t.Any,
        exit_code: int,
        exception: BaseException | None,
        exc_info: ExceptionInfo | None = None,
    ) -> None:
        self.runner = runner
        self.stdout_bytes = stdout_bytes
        self.stderr_bytes = stderr_bytes
        self.output_bytes = output_bytes
        self.return_value = return_value
        self.exit_code = exit_code
        self.exception = exception
        self.exc_info = exc_info""",
        """    exit_code: int
    exception: BaseException | None
    exc_info: ExceptionInfo | None
    duration_ms: float
    argv: tuple[str, ...]

    def __init__(
        self,
        runner: CliRunner,
        stdout_bytes: bytes,
        stderr_bytes: bytes,
        output_bytes: bytes,
        return_value: t.Any,
        exit_code: int,
        exception: BaseException | None,
        exc_info: ExceptionInfo | None = None,
        duration_ms: float = 0.0,
        argv: tuple[str, ...] = (),
    ) -> None:
        self.runner = runner
        self.stdout_bytes = stdout_bytes
        self.stderr_bytes = stderr_bytes
        self.output_bytes = output_bytes
        self.return_value = return_value
        self.exit_code = exit_code
        self.exception = exception
        self.exc_info = exc_info
        self.duration_ms = float(duration_ms)
        self.argv = tuple(argv)""",
    )

    _replace_once(
        testing_py,
        """    def __repr__(self) -> str:
        exc_str = repr(self.exception) if self.exception else "okay"
        return f"<{type(self).__name__} {exc_str}>"

""",
        """    @property
    def plain_output(self) -> str:
        \"\"\"Terminal output with ANSI escape sequences stripped.\"\"\"
        from .termui import unstyle

        return unstyle(self.output)

    @property
    def plain_stdout(self) -> str:
        \"\"\"Standard output with ANSI escape sequences stripped.\"\"\"
        from .termui import unstyle

        return unstyle(self.stdout)

    @property
    def plain_stderr(self) -> str:
        \"\"\"Standard error with ANSI escape sequences stripped.\"\"\"
        from .termui import unstyle

        return unstyle(self.stderr)

    def json(self, *, strip_ansi: bool = False) -> t.Any:
        \"\"\"Parse captured stdout as JSON.\"\"\"
        import json

        raw = self.plain_stdout if strip_ansi else self.stdout
        if not raw.strip():
            raise ValueError("Cannot parse JSON: command stdout is empty.")
        try:
            return json.loads(raw)
        except json.JSONDecodeError as exc:
            preview = raw[:120]
            raise ValueError(
                f"Failed to parse stdout as JSON ({exc}): {preview!r}"
            ) from exc

    def assert_ok(
        self,
        *,
        expected_output: str | None = None,
        contains: str | cabc.Sequence[str] | None = None,
        not_contains: str | cabc.Sequence[str] | None = None,
        regex: str | None = None,
        strip_ansi: bool = False,
    ) -> Result:
        \"\"\"Assert exit_code == 0 and optional output predicates; returns self.\"\"\"
        if self.exit_code != 0 or self.exception is not None:
            raise AssertionError(
                f"Expected exit_code=0 with no exception, got exit_code={self.exit_code}, "
                f"exception={self.exception!r}, stdout={self.stdout!r}, stderr={self.stderr!r}"
            )
        text = self.plain_output if strip_ansi else self.output
        if expected_output is not None and text != expected_output:
            raise AssertionError(
                f"Output mismatch: expected {expected_output!r}, got {text!r}"
            )
        if contains is not None:
            needles = [contains] if isinstance(contains, str) else list(contains)
            for needle in needles:
                if needle not in text:
                    raise AssertionError(
                        f"Expected output to contain {needle!r}, got {text!r}"
                    )
        if not_contains is not None:
            forbidden = (
                [not_contains] if isinstance(not_contains, str) else list(not_contains)
            )
            for needle in forbidden:
                if needle in text:
                    raise AssertionError(
                        f"Expected output NOT to contain {needle!r}, got {text!r}"
                    )
        if regex is not None:
            import re

            if re.search(regex, text) is None:
                raise AssertionError(
                    f"Expected output to match regex {regex!r}, got {text!r}"
                )
        return self

    def assert_error(
        self,
        *,
        expected_code: int | None = None,
        contains: str | cabc.Sequence[str] | None = None,
        exception_type: type[BaseException] | None = None,
        strip_ansi: bool = False,
    ) -> Result:
        \"\"\"Assert non-zero (or exact) exit code and optional error predicates.\"\"\"
        if expected_code is not None:
            if self.exit_code != expected_code:
                raise AssertionError(
                    f"Expected exit_code={expected_code}, got {self.exit_code}; "
                    f"output={self.output!r}"
                )
        elif self.exit_code == 0:
            raise AssertionError(
                f"Expected non-zero exit_code, got 0; output={self.output!r}"
            )
        if exception_type is not None and not isinstance(self.exception, exception_type):
            raise AssertionError(
                f"Expected exception of type {exception_type.__name__}, "
                f"got {self.exception!r}"
            )
        if contains is not None:
            text = self.plain_output if strip_ansi else self.output
            needles = [contains] if isinstance(contains, str) else list(contains)
            for needle in needles:
                if needle not in text:
                    raise AssertionError(
                        f"Expected error output to contain {needle!r}, got {text!r}"
                    )
        return self

    def __repr__(self) -> str:
        exc_str = repr(self.exception) if self.exception else "okay"
        return f"<{type(self).__name__} {exc_str}>"

""",
    )

    # 2. Record duration_ms and argv in CliRunner.invoke + add invoke_many
    _replace_once(
        testing_py,
        """        exc_info = None
        if catch_exceptions is None:
            catch_exceptions = self.catch_exceptions""",
        """        import time

        start_time = time.perf_counter()
        normalized_argv: tuple[str, ...] = ()
        exc_info = None
        if catch_exceptions is None:
            catch_exceptions = self.catch_exceptions""",
    )

    _replace_once(
        testing_py,
        """            if isinstance(args, str):
                args = shlex.split(args)""",
        """            if isinstance(args, str):
                args = shlex.split(args)
            normalized_argv = tuple(args) if args is not None else ()""",
    )

    _replace_once(
        testing_py,
        """        return Result(
            runner=self,
            stdout_bytes=stdout,
            stderr_bytes=stderr,
            output_bytes=output,
            return_value=return_value,
            exit_code=exit_code,
            exception=exception,
            exc_info=exc_info,  # type: ignore
        )""",
        """        elapsed_ms = max(0.0, (time.perf_counter() - start_time) * 1000.0)
        return Result(
            runner=self,
            stdout_bytes=stdout,
            stderr_bytes=stderr,
            output_bytes=output,
            return_value=return_value,
            exit_code=exit_code,
            exception=exception,
            exc_info=exc_info,  # type: ignore
            duration_ms=elapsed_ms,
            argv=normalized_argv,
        )

    def invoke_many(
        self,
        cli: Command,
        invocations: cabc.Iterable[str | cabc.Sequence[str] | None],
        *,
        stop_on_error: bool = False,
        shared_env: cabc.Mapping[str, str | None] | None = None,
        **kwargs: t.Any,
    ) -> list[Result]:
        \"\"\"Invoke a CLI command sequentially across multiple argument lists.\"\"\"
        results: list[Result] = []
        call_kwargs = dict(kwargs)
        per_call_env = call_kwargs.pop("env", None)

        merged_env: dict[str, str | None] | None = None
        if shared_env is not None or per_call_env is not None:
            merged_env = {}
            if shared_env is not None:
                merged_env.update(shared_env)
            if per_call_env is not None:
                merged_env.update(per_call_env)

        for inv in invocations:
            env_arg = dict(merged_env) if merged_env is not None else None
            res = self.invoke(cli, args=inv, env=env_arg, **call_kwargs)
            results.append(res)
            if stop_on_error and res.exit_code != 0:
                break

        return results""",
    )


_PATCH_HANDLERS = {
    "click-option-mutex-requires": _apply_option_mutex_requires,
    "click-param-type-duration": _apply_param_type_duration,
    "click-group-command-aliases": _apply_group_command_aliases,
    "click-config-file-default-map": _apply_config_file_default_map,
    "click-command-cli-schema-export": _apply_command_cli_schema_export,
    "click-testing-runner-assertions": _apply_testing_runner_assertions_clean,
}


def synthesize_patch(
    candidate: FeatureCandidate,
    profile: RepoProfile,
    backend: LLMBackend | None = None,
) -> tuple[str, dict[str, int]]:
    """Synthesize a clean unified git patch against ``profile.base_commit``.

    Operates inside an isolated temporary clone so the source repository is never mutated.
    Validates Python AST syntax on every modified file before generating ``git diff``.
    """
    _ = backend or get_backend()
    handler = _PATCH_HANDLERS.get(candidate.task_id)
    if handler is None:
        raise ValueError(f"No patch synthesizer registered for {candidate.task_id!r}")

    with tempfile.TemporaryDirectory(prefix=f"taskforge-patch-{candidate.task_id}-") as tmp:
        worktree = Path(tmp) / "repo"
        subprocess.run(
            ["git", "clone", "--quiet", profile.local_path, str(worktree)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", profile.base_commit],
            cwd=worktree,
            check=True,
            capture_output=True,
        )

        handler(worktree)

        # AST-validate all modified Python files
        status = subprocess.run(
            ["git", "diff", "--name-only"],
            cwd=worktree,
            check=True,
            capture_output=True,
            text=True,
        )
        changed_files = [f for f in status.stdout.splitlines() if f.strip()]
        for rel in changed_files:
            if rel.endswith(".py"):
                ast.parse((worktree / rel).read_text(encoding="utf-8"))

        diff_proc = subprocess.run(
            ["git", "diff", "--no-color"],
            cwd=worktree,
            check=True,
            capture_output=True,
            text=True,
        )
        patch_text = diff_proc.stdout
        if not patch_text.strip():
            raise RuntimeError(f"Empty patch generated for {candidate.task_id}")

        # Verify patch applies cleanly to a fresh checkout
        check_tree = Path(tmp) / "verify_apply"
        shutil.copytree(worktree, check_tree)
        subprocess.run(
            ["git", "checkout", "--quiet", "--", "."],
            cwd=check_tree,
            check=True,
            capture_output=True,
        )
        apply_proc = subprocess.run(
            ["git", "apply", "--check", "-"],
            cwd=check_tree,
            input=patch_text,
            text=True,
            capture_output=True,
        )
        if apply_proc.returncode != 0:
            raise RuntimeError(
                f"Synthesized patch failed git apply --check: {apply_proc.stderr}"
            )

        lines_added = sum(
            1
            for line in patch_text.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        )
        lines_removed = sum(
            1
            for line in patch_text.splitlines()
            if line.startswith("-") and not line.startswith("---")
        )
        stats = {
            "files_changed": len(changed_files),
            "lines_added": lines_added,
            "lines_removed": lines_removed,
        }
        return patch_text, stats
