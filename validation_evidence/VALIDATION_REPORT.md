# TaskForge AI — Validation Evidence & Certification Report

- **Target Repository:** `pallets/click` (https://github.com/pallets/click)
- **Pinned Base Commit:** `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (tag `8.5.1`)
- **Repository Footprint:** 17 Python modules, 12,706 LOC, 43 test files, 60 internal dependency edges
- **Detected Import Guard (`test_imports.py`):** 26 allowlisted stdlib modules
- **Generated At (UTC):** 2026-11-30T20:25:08.918954+00:00

## Executive Metrics

| Metric | Value |
|---|---:|
| Tasks Generated | 6 |
| Tasks Certified (All Gates Passed) | 6 / 6 |
| Harbor Lint Pass Rate | 100.0% |
| Baseline (`nop`) Pass Rate (Reward = 0.0) | 100.0% |
| Reference (`oracle`) Pass Rate (Reward = 1.0) | 100.0% |
| Mean Mutation Kill Rate | 99.0% (85/86 mutants) |
| Automatically Rejected Candidates | 2 |

## Track 1 Harbor v0.25.x Validation Matrix

| Task ID | Subsystem | Difficulty | F2P Tests | P2P Regressions | `harbor lint` | `nop` Reward | `oracle` Reward | Mutation Kill Rate | Certificate |
|---|---|---|---:|---:|:---:|---:|---:|---:|:---:|
| `click-option-mutex-requires` | Parameter Validation & Help Metadata | Hard | 13 | 2434 | PASS | 0.00 | 1.00 | 100.0% (12/12) | **CERTIFIED** |
| `click-param-type-duration` | Type System & Shell Completion | Hard | 12 | 2434 | PASS | 0.00 | 1.00 | 100.0% (12/12) | **CERTIFIED** |
| `click-group-command-aliases` | Group Command Routing & Completion | Hard | 11 | 2434 | PASS | 0.00 | 1.00 | 93.8% (15/16) | **CERTIFIED** |
| `click-config-file-default-map` | Context Lifecycle & Config Precedence | Hard | 8 | 2434 | PASS | 0.00 | 1.00 | 100.0% (15/15) | **CERTIFIED** |
| `click-command-cli-schema-export` | CLI Introspection & Schema Serialization | Hard | 6 | 2434 | PASS | 0.00 | 1.00 | 100.0% (15/15) | **CERTIFIED** |
| `click-testing-runner-assertions` | Testing Harness & Stream Assertions | Medium | 7 | 2434 | PASS | 0.00 | 1.00 | 100.0% (16/16) | **CERTIFIED** |

## Adversarial Mutation Testing Breakdown

### `click-option-mutex-requires` — 12/12 Killed (100.0%)

| Mutant ID | File:Line | Operator | Status | Killing Test |
|---|---|---|---|---|
| `M01-core-L1387-BranchDisable` | `src/click/core.py:1387` | `BranchDisable` | KILLED | `test_feature.py::test_exclusive_group_rejects_conflicting_cli_options` |
| `M02-core-L3322-BranchDisable` | `src/click/core.py:3322` | `BranchDisable` | KILLED | `test_feature.py::test_to_info_dict_exposes_constraints_only_when_set` |
| `M03-core-L3617-BranchDisable` | `src/click/core.py:3617` | `BranchDisable` | KILLED | `test_feature.py::test_help_formatting_shows_mutex_and_requires_metadata` |
| `M04-core-L1426-BoolReturnFlip` | `src/click/core.py:1426` | `BoolReturnFlip` | KILLED | `test_feature.py::test_requires_enforces_companion_options` |
| `M05-core-L3131-CompareOpFlip` | `src/click/core.py:3131` | `CompareOpFlip` | KILLED | `test_feature.py::test_option_stores_exclusive_group_and_requires_attributes` |
| `M06-core-L3322-CompareOpFlip` | `src/click/core.py:3322` | `CompareOpFlip` | KILLED | `test_feature.py::test_to_info_dict_exposes_constraints_only_when_set` |
| `M07-core-L1421-CompareOpFlip` | `src/click/core.py:1421` | `CompareOpFlip` | KILLED | `test_feature.py::test_requires_enforces_companion_options` |
| `M08-core-L1435-CompareOpFlip` | `src/click/core.py:1435` | `CompareOpFlip` | KILLED | `test_feature.py::test_exclusive_group_allows_zero_or_single_option` |
| `M09-core-L3141-BranchDisable` | `src/click/core.py:3141` | `BranchDisable` | KILLED | `test_feature.py::test_option_rejects_invalid_exclusive_group_and_requires` |
| `M10-core-L1431-CompareOpFlip` | `src/click/core.py:1431` | `CompareOpFlip` | KILLED | `test_feature.py::test_exclusive_group_rejects_conflicting_cli_options` |
| `M11-core-L3141-UnaryNotDrop` | `src/click/core.py:3141` | `UnaryNotDrop` | KILLED | `test_feature.py::test_option_stores_exclusive_group_and_requires_attributes` |
| `M12-core-L3150-CompareOpFlip` | `src/click/core.py:3150` | `CompareOpFlip` | KILLED | `test_feature.py::test_option_stores_exclusive_group_and_requires_attributes` |

### `click-param-type-duration` — 12/12 Killed (100.0%)

| Mutant ID | File:Line | Operator | Status | Killing Test |
|---|---|---|---|---|
| `M01-types-L1481-BranchDisable` | `src/click/types.py:1481` | `BranchDisable` | KILLED | `test_feature.py::test_duration_constructor_validation` |
| `M02-types-L1523-BranchDisable` | `src/click/types.py:1523` | `BranchDisable` | KILLED | `test_feature.py::test_duration_parses_single_and_compound_units` |
| `M03-types-L1590-ReturnNone` | `src/click/types.py:1590` | `ReturnNone` | KILLED | `test_feature.py::test_duration_to_info_dict` |
| `M04-types-L1648-BranchDisable` | `src/click/types.py:1648` | `BranchDisable` | KILLED | `test_feature.py::test_duration_shell_complete_filters_by_bounds` |
| `M05-types-L1503-CompareOpFlip` | `src/click/types.py:1503` | `CompareOpFlip` | KILLED | `pytest-error` |
| `M06-types-L1538-ReturnNone` | `src/click/types.py:1538` | `ReturnNone` | KILLED | `test_feature.py::test_duration_bare_number_uses_default_unit` |
| `M07-types-L1575-ReturnNone` | `src/click/types.py:1575` | `ReturnNone` | KILLED | `test_feature.py::test_duration_range_bounds_and_clamping` |
| `M08-types-L1633-BranchDisable` | `src/click/types.py:1633` | `BranchDisable` | KILLED | `test_feature.py::test_duration_range_bounds_and_clamping` |
| `M09-types-L1481-UnaryNotDrop` | `src/click/types.py:1481` | `UnaryNotDrop` | KILLED | `pytest-error` |
| `M10-types-L1535-UnaryNotDrop` | `src/click/types.py:1535` | `UnaryNotDrop` | KILLED | `test_feature.py::test_duration_bare_number_uses_default_unit` |
| `M11-types-L1614-UnaryNotDrop` | `src/click/types.py:1614` | `UnaryNotDrop` | KILLED | `test_feature.py::test_duration_passthrough_timedelta_validates_sign_and_bounds` |
| `M12-types-L1669-ReturnNone` | `src/click/types.py:1669` | `ReturnNone` | KILLED | `test_feature.py::test_duration_shell_complete_filters_by_bounds` |

### `click-group-command-aliases` — 15/16 Killed (93.8%)

| Mutant ID | File:Line | Operator | Status | Killing Test |
|---|---|---|---|---|
| `M01-core-L1810-BranchDisable` | `src/click/core.py:1810` | `BranchDisable` | KILLED | `test_feature.py::test_to_info_dict_backward_compat_and_aliases_exposure` |
| `M02-core-L1835-BranchDisable` | `src/click/core.py:1835` | `BranchDisable` | KILLED | `test_feature.py::test_command_and_group_decorator_register_aliases` |
| `M03-core-L1868-BranchDisable` | `src/click/core.py:1868` | `BranchDisable` | KILLED | `test_feature.py::test_resolve_alias_respects_token_normalize_func` |
| `M04-core-L2034-BranchDisable` | `src/click/core.py:2034` | `BranchDisable` | KILLED | `test_feature.py::test_command_and_group_decorator_register_aliases` |
| `M05-core-L2310-ReturnNone` | `src/click/core.py:2310` | `ReturnNone` | SURVIVED | - |
| `M06-core-L1835-CompareOpFlip` | `src/click/core.py:1835` | `CompareOpFlip` | KILLED | `test_feature.py::test_command_and_group_decorator_register_aliases` |
| `M07-core-L1868-CompareOpFlip` | `src/click/core.py:1868` | `CompareOpFlip` | KILLED | `test_feature.py::test_command_and_group_decorator_register_aliases` |
| `M08-core-L2037-CompareOpFlip` | `src/click/core.py:2037` | `CompareOpFlip` | KILLED | `test_feature.py::test_resolve_alias_respects_token_normalize_func` |
| `M09-core-L1837-BranchDisable` | `src/click/core.py:1837` | `BranchDisable` | KILLED | `test_feature.py::test_alias_collision_and_validation_errors` |
| `M10-core-L1848-BranchDisable` | `src/click/core.py:1848` | `BranchDisable` | KILLED | `test_feature.py::test_alias_collision_and_validation_errors` |
| `M11-core-L1871-BranchDisable` | `src/click/core.py:1871` | `BranchDisable` | KILLED | `test_feature.py::test_resolve_alias_respects_token_normalize_func` |
| `M12-core-L2234-BranchDisable` | `src/click/core.py:2234` | `BranchDisable` | KILLED | `test_feature.py::test_shell_complete_includes_matching_visible_aliases` |
| `M13-core-L1843-CompareOpFlip` | `src/click/core.py:1843` | `CompareOpFlip` | KILLED | `test_feature.py::test_command_and_group_decorator_register_aliases` |
| `M14-core-L1861-CompareOpFlip` | `src/click/core.py:1861` | `CompareOpFlip` | KILLED | `test_feature.py::test_command_and_group_decorator_register_aliases` |
| `M15-core-L2210-CompareOpFlip` | `src/click/core.py:2210` | `CompareOpFlip` | KILLED | `test_feature.py::test_fuzzy_no_such_command_suggests_aliases` |
| `M16-core-L2316-CompareOpFlip` | `src/click/core.py:2316` | `CompareOpFlip` | KILLED | `test_feature.py::test_command_collection_supports_source_aliases` |

### `click-config-file-default-map` — 15/15 Killed (100.0%)

| Mutant ID | File:Line | Operator | Status | Killing Test |
|---|---|---|---|---|
| `M01-core-L801-BranchDisable` | `src/click/core.py:801` | `BranchDisable` | KILLED | `test_feature.py::test_load_default_map_error_handling` |
| `M02-core-L885-BranchDisable` | `src/click/core.py:885` | `BranchDisable` | KILLED | `test_feature.py::test_load_default_map_dotted_section_extraction` |
| `M03-core-L812-CompareOpFlip` | `src/click/core.py:812` | `CompareOpFlip` | KILLED | `test_feature.py::test_load_default_map_json_toml_ini_and_normalization` |
| `M04-core-L877-BranchDisable` | `src/click/core.py:877` | `BranchDisable` | KILLED | `test_feature.py::test_load_default_map_json_toml_ini_and_normalization` |
| `M05-core-L916-CompareOpFlip` | `src/click/core.py:916` | `CompareOpFlip` | KILLED | `test_feature.py::test_load_default_map_merge_strategies` |
| `M06-core-L847-BranchDisable` | `src/click/core.py:847` | `BranchDisable` | KILLED | `test_feature.py::test_load_default_map_json_toml_ini_and_normalization` |
| `M07-core-L915-CompareOpFlip` | `src/click/core.py:915` | `CompareOpFlip` | KILLED | `test_feature.py::test_load_default_map_json_toml_ini_and_normalization` |
| `M08-core-L889-BoolOpFlip` | `src/click/core.py:889` | `BoolOpFlip` | KILLED | `test_feature.py::test_load_default_map_dotted_section_extraction` |
| `M09-core-L889-CompareOpFlip` | `src/click/core.py:889` | `CompareOpFlip` | KILLED | `test_feature.py::test_load_default_map_dotted_section_extraction` |
| `M10-decorators-L654-BranchDisable` | `src/click/decorators.py:654` | `BranchDisable` | KILLED | `test_feature.py::test_config_option_precedence_cli_over_env_over_config_over_default` |
| `M11-decorators-L664-ReturnNone` | `src/click/decorators.py:664` | `ReturnNone` | KILLED | `test_feature.py::test_config_option_precedence_cli_over_env_over_config_over_default` |
| `M12-decorators-L642-BranchDisable` | `src/click/decorators.py:642` | `BranchDisable` | KILLED | `test_feature.py::test_config_option_surfaces_clean_bad_parameter_on_errors` |
| `M13-decorators-L654-UnaryNotDrop` | `src/click/decorators.py:654` | `UnaryNotDrop` | KILLED | `test_feature.py::test_config_option_precedence_cli_over_env_over_config_over_default` |
| `M14-decorators-L642-BoolOpFlip` | `src/click/decorators.py:642` | `BoolOpFlip` | KILLED | `test_feature.py::test_config_option_surfaces_clean_bad_parameter_on_errors` |
| `M15-decorators-L642-CompareOpFlip` | `src/click/decorators.py:642` | `CompareOpFlip` | KILLED | `test_feature.py::test_config_option_precedence_cli_over_env_over_config_over_default` |

### `click-command-cli-schema-export` — 15/15 Killed (100.0%)

| Mutant ID | File:Line | Operator | Status | Killing Test |
|---|---|---|---|---|
| `M01-core-L962-BranchDisable` | `src/click/core.py:962` | `BranchDisable` | KILLED | `test_feature.py::test_to_cli_schema_handles_non_json_defaults_and_custom_types` |
| `M02-core-L1006-BranchDisable` | `src/click/core.py:1006` | `BranchDisable` | KILLED | `test_feature.py::test_command_to_cli_schema_maps_all_builtin_param_types` |
| `M03-core-L1048-BranchDisable` | `src/click/core.py:1048` | `BranchDisable` | KILLED | `test_feature.py::test_command_to_cli_schema_maps_all_builtin_param_types` |
| `M04-core-L988-BranchDisable` | `src/click/core.py:988` | `BranchDisable` | KILLED | `test_feature.py::test_command_to_cli_schema_maps_all_builtin_param_types` |
| `M05-core-L1019-ReturnNone` | `src/click/core.py:1019` | `ReturnNone` | KILLED | `test_feature.py::test_command_to_cli_schema_maps_all_builtin_param_types` |
| `M06-core-L1200-BranchDisable` | `src/click/core.py:1200` | `BranchDisable` | KILLED | `test_feature.py::test_group_to_cli_schema_hidden_and_max_depth_and_cycles` |
| `M07-core-L995-CompareOpFlip` | `src/click/core.py:995` | `CompareOpFlip` | KILLED | `test_feature.py::test_command_to_cli_schema_maps_all_builtin_param_types` |
| `M08-core-L1987-CompareOpFlip` | `src/click/core.py:1987` | `CompareOpFlip` | KILLED | `test_feature.py::test_group_to_cli_schema_hidden_and_max_depth_and_cycles` |
| `M09-core-L2007-BranchDisable` | `src/click/core.py:2007` | `BranchDisable` | KILLED | `test_feature.py::test_group_to_cli_schema_hidden_and_max_depth_and_cycles` |
| `M10-decorators-L648-BranchDisable` | `src/click/decorators.py:648` | `BranchDisable` | KILLED | `test_feature.py::test_schema_option_eager_cli_output` |
| `M11-decorators-L656-ReturnNone` | `src/click/decorators.py:656` | `ReturnNone` | KILLED | `test_feature.py::test_schema_option_eager_cli_output` |
| `M12-decorators-L638-BranchDisable` | `src/click/decorators.py:638` | `BranchDisable` | KILLED | `test_feature.py::test_schema_option_eager_cli_output` |
| `M13-decorators-L648-UnaryNotDrop` | `src/click/decorators.py:648` | `UnaryNotDrop` | KILLED | `test_feature.py::test_schema_option_eager_cli_output` |
| `M14-decorators-L638-BoolOpFlip` | `src/click/decorators.py:638` | `BoolOpFlip` | KILLED | `test_feature.py::test_schema_option_eager_cli_output` |
| `M15-decorators-L638-UnaryNotDrop` | `src/click/decorators.py:638` | `UnaryNotDrop` | KILLED | `test_feature.py::test_schema_option_eager_cli_output` |

### `click-testing-runner-assertions` — 16/16 Killed (100.0%)

| Mutant ID | File:Line | Operator | Status | Killing Test |
|---|---|---|---|---|
| `M01-testing-L323-ReturnNone` | `src/click/testing.py:323` | `ReturnNone` | KILLED | `test_feature.py::test_result_plain_output_stdout_stderr_strip_ansi` |
| `M02-testing-L337-ReturnNone` | `src/click/testing.py:337` | `ReturnNone` | KILLED | `test_feature.py::test_result_plain_output_stdout_stderr_strip_ansi` |
| `M03-testing-L370-BranchDisable` | `src/click/testing.py:370` | `BranchDisable` | KILLED | `test_feature.py::test_result_assert_ok_predicates_and_chaining` |
| `M04-testing-L390-BranchDisable` | `src/click/testing.py:390` | `BranchDisable` | KILLED | `test_feature.py::test_result_assert_ok_predicates_and_chaining` |
| `M05-testing-L431-ReturnNone` | `src/click/testing.py:431` | `ReturnNone` | KILLED | `test_feature.py::test_result_assert_error_predicates` |
| `M06-testing-L344-UnaryNotDrop` | `src/click/testing.py:344` | `UnaryNotDrop` | KILLED | `test_feature.py::test_result_json_parsing_and_error_diagnostics` |
| `M07-testing-L364-BoolOpFlip` | `src/click/testing.py:364` | `BoolOpFlip` | KILLED | `test_feature.py::test_result_records_duration_ms_and_normalized_argv` |
| `M08-testing-L381-CompareOpFlip` | `src/click/testing.py:381` | `CompareOpFlip` | KILLED | `test_feature.py::test_result_assert_ok_predicates_and_chaining` |
| `M09-testing-L418-BoolOpFlip` | `src/click/testing.py:418` | `BoolOpFlip` | KILLED | `test_feature.py::test_result_assert_error_predicates` |
| `M10-testing-L884-BoolOpFlip` | `src/click/testing.py:884` | `BoolOpFlip` | KILLED | `test_feature.py::test_invoke_many_sequence_stop_on_error_and_shared_env` |
| `M11-testing-L895-BranchDisable` | `src/click/testing.py:895` | `BranchDisable` | KILLED | `test_feature.py::test_invoke_many_sequence_stop_on_error_and_shared_env` |
| `M12-testing-L377-BranchDisable` | `src/click/testing.py:377` | `BranchDisable` | KILLED | `test_feature.py::test_result_assert_ok_predicates_and_chaining` |
| `M13-testing-L418-CompareOpFlip` | `src/click/testing.py:418` | `CompareOpFlip` | KILLED | `test_feature.py::test_result_assert_error_predicates` |
| `M14-testing-L855-BinOpFlip` | `src/click/testing.py:855` | `BinOpFlip` | KILLED | `test_feature.py::test_result_records_duration_ms_and_normalized_argv` |
| `M15-testing-L886-CompareOpFlip` | `src/click/testing.py:886` | `CompareOpFlip` | KILLED | `test_feature.py::test_invoke_many_sequence_stop_on_error_and_shared_env` |
| `M16-testing-L377-CompareOpFlip` | `src/click/testing.py:377` | `CompareOpFlip` | KILLED | `test_feature.py::test_result_assert_ok_predicates_and_chaining` |

## Automated Failure & Rejection Audit Log

The following candidates were automatically rejected by TaskForge AI's discovery & novelty gates before packaging:

| Candidate ID | Subsystem | Gate Failure Reason |
|---|---|---|
| `click-choice-case-insensitive` | Type System & Shell Completion | Upstream non-existence gate failed: symbol(s) ['case_sensitive'] already exist in pallets/click@cf19179e8e2f. |
| `click-option-mutex-v2-reworded` | Parameter Validation & Help Metadata | Variation diversity gate failed: subsystem 'Parameter Validation & Help Metadata' is already covered by an accepted task. |
