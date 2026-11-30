"""TaskForge AI CLI — end-to-end automated Coding Task Factory for Harbor v0.25.x."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from taskforge.analyzer import analyze_repository
from taskforge.discovery import discover_features, get_backend
from taskforge.models import (
    PipelineRunSummary,
    SynthesizedArtifact,
    TaskCertificate,
)
from taskforge.packager import package_harbor_task
from taskforge.reporting import write_evidence_bundle
from taskforge.synthesizer import (
    autonomous_discover_candidates,
    autonomous_harden_tests_from_mutants,
    autonomous_synthesize_task,
    build_instruction_md,
    synthesize_patch,
    synthesize_tests,
)
from taskforge.verifier import (
    evaluate_quality_gate,
    run_adversarial_probes,
    run_harbor_lint,
    run_harbor_trial,
    run_mutation_testing,
)
from taskforge.web import build_workbench_html, serve_workbench

console = Console()


def _compute_metrics(certificates: list[TaskCertificate]) -> dict[str, float | int]:
    n = len(certificates)
    if n == 0:
        return {
            "tasks_generated": 0,
            "tasks_certified": 0,
            "harbor_lint_pass_rate": 0.0,
            "nop_valid_rate": 0.0,
            "oracle_valid_rate": 0.0,
            "mean_mutation_kill_rate": 0.0,
            "total_mutants_tested": 0,
            "total_mutants_killed": 0,
        }
    certified = sum(1 for c in certificates if c.quality_gate and c.quality_gate.passed)
    lint_ok = sum(
        1 for c in certificates if c.quality_gate and c.quality_gate.harbor_lint_clean
    )
    nop_ok = sum(
        1 for c in certificates if c.quality_gate and c.quality_gate.nop_reward_valid
    )
    ora_ok = sum(
        1 for c in certificates if c.quality_gate and c.quality_gate.oracle_reward_valid
    )
    mut_reports = [c.mutation_report for c in certificates if c.mutation_report]
    total_muts = sum(r.total_mutants for r in mut_reports)
    killed_muts = sum(r.killed_mutants for r in mut_reports)
    mean_kill = (
        round(sum(r.kill_rate for r in mut_reports) / len(mut_reports), 2)
        if mut_reports
        else 0.0
    )
    return {
        "tasks_generated": n,
        "tasks_certified": certified,
        "harbor_lint_pass_rate": round(100.0 * lint_ok / n, 2),
        "nop_valid_rate": round(100.0 * nop_ok / n, 2),
        "oracle_valid_rate": round(100.0 * ora_ok / n, 2),
        "mean_mutation_kill_rate": mean_kill,
        "total_mutants_tested": total_muts,
        "total_mutants_killed": killed_muts,
    }


def run_pipeline(
    *,
    repo_path: Path,
    repo_url: str,
    output_dir: Path,
    evidence_dir: Path,
    max_tasks: int = 6,
    max_mutants: int = 16,
    backend_mode: str = "auto",
    run_docker_validation: bool = True,
    run_mutation: bool = True,
    run_probes: bool = False,
    only_tasks: list[str] | None = None,
) -> PipelineRunSummary:
    """Run the full 6-stage TaskForge AI pipeline end-to-end."""
    console.print(
        Panel.fit(
            "[bold cyan]TaskForge AI[/bold cyan] — 100% Original Autonomous Coding Task Factory (Harbor v0.25.x)",
            border_style="cyan",
        )
    )

    # Stage 1: AST & Dependency Graph Analysis
    console.print(f"[bold]Stage 1/6:[/bold] Analyzing repository AST at [cyan]{repo_path}[/cyan]...")
    t_s1 = time.perf_counter()
    profile = analyze_repository(repo_path, repo_url=repo_url)
    ast_analysis_ms = round((time.perf_counter() - t_s1) * 1000.0, 2)
    console.print(
        f"  ✓ Profiled [bold]{profile.repo_name}[/bold] @ [green]{profile.base_commit[:12]}[/green] "
        f"(tag={profile.git_tag}) | {len(profile.modules)} modules, {profile.total_loc:,} LOC, "
        f"{len(profile.extension_points)} extension points, {len(profile.test_files)} test files"
    )

    # Stage 2: Feature Discovery & Variation Gating
    backend = get_backend(backend_mode)
    console.print(
        f"[bold]Stage 2/6:[/bold] Discovering novel features (backend=[magenta]{backend.mode}[/magenta])..."
    )
    t_s2 = time.perf_counter()
    if backend.is_live_llm:
        accepted, rejected = autonomous_discover_candidates(
            profile, backend, count=max_tasks
        )
    else:
        accepted, rejected = discover_features(profile, max_tasks=max_tasks, backend=backend)
    discovery_ms = round((time.perf_counter() - t_s2) * 1000.0, 2)

    if only_tasks:
        wanted = set(only_tasks)
        accepted = [c for c in accepted if c.task_id in wanted]
    console.print(
        f"  ✓ Accepted [green]{len(accepted)}[/green] distinct feature candidates | "
        f"Auto-rejected [yellow]{len(rejected)}[/yellow] invalid/duplicate candidates"
    )
    for rej in rejected:
        console.print(f"    • [yellow]REJECTED[/yellow] {rej.task_id}: {rej.rejection_reason}")

    # Stages 3-5: Synthesize -> Package -> Validate -> Mutate
    output_dir.mkdir(parents=True, exist_ok=True)
    jobs_dir = evidence_dir / "harbor_jobs"
    certificates: list[TaskCertificate] = []
    probe_results: list[dict] = []

    for idx, cand in enumerate(accepted, start=1):
        stage_timings: dict[str, float] = {
            "ast_analysis_ms": ast_analysis_ms,
            "discovery_ms": discovery_ms,
        }
        console.print(
            f"\n[bold cyan][{idx}/{len(accepted)}] Processing {cand.task_id}[/bold cyan] ({cand.subsystem})"
        )
        console.print("  [bold]Stage 3/6:[/bold] Synthesizing black-box spec, reference patch, and independent tests...")
        t_s3 = time.perf_counter()
        if backend.is_live_llm:
            artifact, trace = autonomous_synthesize_task(cand, profile, backend)
            patch_stats = artifact.patch_stats
            f2p = artifact.fail_to_pass
            p2p = artifact.pass_to_pass
            stage_timings["synthesis_ms"] = round((time.perf_counter() - t_s3) * 1000.0, 2)
            console.print(
                f"    ✓ Autonomous LLM synthesis succeeded ({len(trace.repairs)} closed-loop repair steps)"
            )
        else:
            t_spec = time.perf_counter()
            instr_md = build_instruction_md(cand, profile)
            stage_timings["spec_ms"] = round((time.perf_counter() - t_spec) * 1000.0, 2)
            t_patch = time.perf_counter()
            patch_diff, patch_stats = synthesize_patch(cand, profile, backend=backend)
            stage_timings["patch_ms"] = round((time.perf_counter() - t_patch) * 1000.0, 2)
            t_test = time.perf_counter()
            test_code, f2p, p2p = synthesize_tests(cand, profile, backend=backend)
            stage_timings["tests_ms"] = round((time.perf_counter() - t_test) * 1000.0, 2)
            stage_timings["synthesis_ms"] = round((time.perf_counter() - t_s3) * 1000.0, 2)
            artifact = SynthesizedArtifact(
                candidate=cand,
                instruction_md=instr_md,
                patch_diff=patch_diff,
                feature_test_code=test_code,
                fail_to_pass=f2p,
                pass_to_pass=p2p,
                patch_stats=patch_stats,
            )

        console.print("  [bold]Stage 4/6:[/bold] Packaging Harbor v0.25.x task bundle...")
        t_s4 = time.perf_counter()
        task_dir = package_harbor_task(artifact, profile, output_dir)
        stage_timings["packaging_ms"] = round((time.perf_counter() - t_s4) * 1000.0, 2)
        console.print(
            f"    ✓ Packaged {task_dir.name} (+{patch_stats['lines_added']}/-{patch_stats['lines_removed']} lines, "
            f"{len(f2p)} F2P tests, {len(p2p)} P2P regression suites)"
        )

        console.print("  [bold]Stage 5/6:[/bold] Running Harbor lint, Docker nop/oracle matrix & AST mutation testing...")
        t_lint = time.perf_counter()
        lint_clean, lint_findings = run_harbor_lint(task_dir)
        stage_timings["lint_ms"] = round((time.perf_counter() - t_lint) * 1000.0, 2)
        lint_tag = "[green]CLEAN[/green]" if lint_clean else f"[red]{len(lint_findings)} findings[/red]"
        console.print(f"    • harbor lint: {lint_tag}")
        for finding in lint_findings:
            console.print(f"      - [red]{finding}[/red]")

        nop_res = None
        ora_res = None
        if run_docker_validation:
            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(max_workers=2) as pool:
                fut_nop = pool.submit(run_harbor_trial, task_dir, "nop", jobs_dir)
                fut_ora = pool.submit(run_harbor_trial, task_dir, "oracle", jobs_dir)
                nop_res = fut_nop.result()
                ora_res = fut_ora.result()
            stage_timings["docker_nop_ms"] = round(nop_res.duration_sec * 1000.0, 2)
            stage_timings["docker_oracle_ms"] = round(ora_res.duration_sec * 1000.0, 2)
            console.print(
                f"    • harbor nop:    reward={nop_res.reward} "
                f"(feature={nop_res.feature_passed}/{nop_res.feature_total}, "
                f"reg_pass={nop_res.regression_passed}, reg_fail={nop_res.regression_failed}, "
                f"{nop_res.duration_sec}s)"
            )
            console.print(
                f"    • harbor oracle: reward={ora_res.reward} "
                f"(feature={ora_res.feature_passed}/{ora_res.feature_total}, "
                f"reg_pass={ora_res.regression_passed}, reg_fail={ora_res.regression_failed}, "
                f"{ora_res.duration_sec}s)"
            )

        mut_report = None
        if run_mutation:
            t_mut = time.perf_counter()
            mut_report = run_mutation_testing(task_dir, profile, max_mutants=max_mutants)
            stage_timings["mutation_ms"] = round((time.perf_counter() - t_mut) * 1000.0, 2)
            console.print(
                f"    • AST mutation:  [magenta]{mut_report.killed_mutants}/{mut_report.total_mutants} killed "
                f"({mut_report.kill_rate:.1f}%)[/magenta]"
            )
            if (
                backend.is_live_llm
                and mut_report.survived_mutants > 0
                and mut_report.kill_rate < 85.0
            ):
                surviving_ops = [o.operator for o in mut_report.outcomes if not o.killed]
                console.print(
                    f"    • Closed-loop mutation hardening triggered for surviving fault classes: {sorted(set(surviving_ops))}"
                )
                try:
                    import ast as _ast

                    hardened_code = autonomous_harden_tests_from_mutants(
                        artifact.instruction_md,
                        artifact.feature_test_code,
                        surviving_ops,
                        backend,
                    )
                    if hardened_code != artifact.feature_test_code:
                        h_tree = _ast.parse(hardened_code)
                        h_f2p = [
                            f"test_feature.py::{n.name}"
                            for n in h_tree.body
                            if isinstance(n, _ast.FunctionDef) and n.name.startswith("test_")
                        ]
                        if len(h_f2p) >= len(f2p):
                            (task_dir / "tests" / "test_feature.py").write_text(
                                hardened_code, encoding="utf-8"
                            )
                            (task_dir / "tests" / "fail_to_pass.json").write_text(
                                json.dumps(h_f2p, indent=2) + "\n", encoding="utf-8"
                            )
                            f2p = h_f2p
                            t_mut2 = time.perf_counter()
                            mut_report = run_mutation_testing(
                                task_dir, profile, max_mutants=max_mutants
                            )
                            stage_timings["mutation_ms"] = round(
                                (time.perf_counter() - t_mut2) * 1000.0, 2
                            )
                            console.print(
                                f"    • Post-hardening AST mutation: [magenta]{mut_report.killed_mutants}/"
                                f"{mut_report.total_mutants} killed ({mut_report.kill_rate:.1f}%)[/magenta]"
                            )
                except Exception as exc:
                    console.print(f"    • [yellow]Hardening pass skipped ({exc})[/yellow]")

        if run_probes:
            t_prb = time.perf_counter()
            pr = run_adversarial_probes(task_dir, profile)
            stage_timings["probes_ms"] = round((time.perf_counter() - t_prb) * 1000.0, 2)
            probe_results.append(pr.model_dump())
            console.print(
                f"    • 5-Way Probes:  sabotage={pr.sabotage_reward} ({pr.sabotage_probe_passed}) | "
                f"partial={pr.partial_reward} ({pr.partial_probe_passed})"
            )

        qgate = evaluate_quality_gate(
            task_dir,
            upstream_non_existent=not cand.upstream_exists,
            harbor_lint_clean=lint_clean,
            harbor_lint_findings=lint_findings,
            nop_trial=nop_res,
            oracle_trial=ora_res,
            mutation_report=mut_report,
        )
        cert_tag = "[bold green]CERTIFIED[/bold green]" if qgate.passed else "[bold red]FAILED GATE[/bold red]"
        console.print(f"    • Quality Gate:  {cert_tag}")

        certificates.append(
            TaskCertificate(
                task_id=cand.task_id,
                title=cand.title,
                subsystem=cand.subsystem,
                difficulty=cand.difficulty,
                variation_dimension=cand.variation_dimension,
                repo_url=profile.repo_url,
                base_commit=profile.base_commit,
                task_dir=str(task_dir),
                fail_to_pass_count=len(f2p),
                pass_to_pass_count=len(p2p),
                patch_lines_added=patch_stats["lines_added"],
                patch_lines_removed=patch_stats["lines_removed"],
                nop_trial=nop_res,
                oracle_trial=ora_res,
                mutation_report=mut_report,
                quality_gate=qgate,
                stage_timings_ms=stage_timings,
            )
        )

    # Stage 6: Evidence Bundle & Studio Developer Workbench
    console.print("\n[bold]Stage 6/6:[/bold] Generating certification bundle & Developer Workbench...")
    final_certs = certificates
    existing_summary_path = evidence_dir / "summary.json"
    if only_tasks and existing_summary_path.exists():
        try:
            prev = PipelineRunSummary.model_validate_json(
                existing_summary_path.read_text(encoding="utf-8")
            )
            updated_by_id = {c.task_id: c for c in certificates}
            merged: list[TaskCertificate] = []
            seen_ids: set[str] = set()
            for old_c in prev.certificates:
                merged.append(updated_by_id.get(old_c.task_id, old_c))
                seen_ids.add(old_c.task_id)
            for new_c in certificates:
                if new_c.task_id not in seen_ids:
                    merged.append(new_c)
            final_certs = merged
        except Exception:
            final_certs = certificates

    if probe_results:
        probes_path = evidence_dir / "adversarial_probes.json"
        final_probes = probe_results
        if only_tasks and probes_path.exists():
            try:
                prev_probes = json.loads(probes_path.read_text(encoding="utf-8"))
                by_id = {p["task_id"]: p for p in probe_results}
                merged_p = [by_id.get(p["task_id"], p) for p in prev_probes]
                seen_p = {p["task_id"] for p in merged_p}
                for p in probe_results:
                    if p["task_id"] not in seen_p:
                        merged_p.append(p)
                final_probes = merged_p
            except Exception:
                final_probes = probe_results
        probes_path.write_text(
            json.dumps(final_probes, indent=2) + "\n", encoding="utf-8"
        )

    summary = PipelineRunSummary(
        repo_profile=profile,
        certificates=final_certs,
        rejected_candidates=rejected,
        metrics=_compute_metrics(final_certs),
    )
    outputs = write_evidence_bundle(summary, evidence_dir)
    # Upgrade dashboard.html with the full Developer Workbench (real code/diffs/AST graph/probes)
    wb_html = build_workbench_html(output_dir, evidence_dir, for_artifact_embed=False)
    outputs["dashboard_html"].write_text(wb_html, encoding="utf-8")
    for k, path in outputs.items():
        console.print(f"  ✓ Wrote {k}: [cyan]{path}[/cyan]")

    # Summary Table
    table = Table(title="TaskForge AI — Final Track 1 Certification Matrix")
    table.add_column("Task ID", style="cyan")
    table.add_column("Subsystem")
    table.add_column("Lint", justify="center")
    table.add_column("nop", justify="right")
    table.add_column("oracle", justify="right")
    table.add_column("Mutation Kill", justify="right")
    table.add_column("Status", justify="center")

    for c in final_certs:
        qg = c.quality_gate
        lint_s = "[green]OK[/green]" if (qg and qg.harbor_lint_clean) else "[red]ERR[/red]"
        nop_s = f"{c.nop_trial.reward:.2f}" if (c.nop_trial and c.nop_trial.reward is not None) else "-"
        ora_s = f"{c.oracle_trial.reward:.2f}" if (c.oracle_trial and c.oracle_trial.reward is not None) else "-"
        mut_s = f"{c.mutation_report.kill_rate:.1f}%" if c.mutation_report else "-"
        stat_s = "[bold green]CERTIFIED[/bold green]" if (qg and qg.passed) else "[bold red]FAIL[/bold red]"
        table.add_row(c.task_id, c.subsystem, lint_s, nop_s, ora_s, mut_s, stat_s)

    console.print(table)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="taskforge",
        description="TaskForge AI — 100% Original Autonomous Coding Task Factory (Harbor v0.25.x)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_an = sub.add_parser("analyze", help="Analyze target repository AST & dependency graph")
    p_an.add_argument("--repo", required=True, type=Path)
    p_an.add_argument("--repo-url", default="https://github.com/pallets/click")
    p_an.add_argument("--out", type=Path, default=None)

    p_run = sub.add_parser("run-all", help="Execute full 6-stage TaskForge AI pipeline")
    p_run.add_argument("--repo", required=True, type=Path)
    p_run.add_argument("--repo-url", default="https://github.com/pallets/click")
    p_run.add_argument("--output-dir", type=Path, default=Path("generated_tasks"))
    p_run.add_argument("--evidence-dir", type=Path, default=Path("validation_evidence"))
    p_run.add_argument("--max-tasks", type=int, default=6)
    p_run.add_argument("--max-mutants", type=int, default=16)
    p_run.add_argument("--backend", choices=["auto", "ast-deterministic", "litellm"], default="auto")
    p_run.add_argument("--skip-docker", action="store_true")
    p_run.add_argument("--skip-mutation", action="store_true")
    p_run.add_argument("--with-probes", action="store_true", help="Also run 5-way Sabotage & Partial-Credit proofs")
    p_run.add_argument("--only", nargs="*", default=None)

    p_probe = sub.add_parser("probe", help="Run 5-way Regression-Sabotage & Partial-Credit verifier probes")
    p_probe.add_argument("--repo", required=True, type=Path)
    p_probe.add_argument("--tasks-dir", type=Path, default=Path("generated_tasks"))
    p_probe.add_argument("--evidence-dir", type=Path, default=Path("validation_evidence"))

    p_ui = sub.add_parser("ui", help="Launch live Developer Workbench web app locally")
    p_ui.add_argument("--tasks-dir", type=Path, default=Path("generated_tasks"))
    p_ui.add_argument("--evidence-dir", type=Path, default=Path("validation_evidence"))
    p_ui.add_argument("--host", default="127.0.0.1")
    p_ui.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)

    if args.command == "analyze":
        profile = analyze_repository(args.repo, repo_url=args.repo_url)
        payload = profile.model_dump_json(indent=2)
        if args.out:
            args.out.write_text(payload + "\n", encoding="utf-8")
            console.print(f"Wrote AST profile to {args.out}")
        else:
            print(payload)
        return 0

    if args.command == "probe":
        profile = analyze_repository(args.repo)
        results = []
        for task_dir in sorted(args.tasks_dir.iterdir()):
            if not task_dir.is_dir():
                continue
            r = run_adversarial_probes(task_dir, profile)
            results.append(r.model_dump())
            console.print(
                f"  • [cyan]{r.task_id}[/cyan]: sabotage={r.sabotage_reward} ({r.sabotage_probe_passed}) | "
                f"partial={r.partial_reward} ({r.partial_probe_passed})"
            )
        out_path = args.evidence_dir / "adversarial_probes.json"
        out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
        console.print(f"✓ Saved 5-way probe results to {out_path}")
        return 0 if all(r["sabotage_probe_passed"] and r["partial_probe_passed"] for r in results) else 1

    if args.command == "ui":
        serve_workbench(args.tasks_dir, args.evidence_dir, host=args.host, port=args.port)
        return 0

    if args.command == "run-all":
        summary = run_pipeline(
            repo_path=args.repo,
            repo_url=args.repo_url,
            output_dir=args.output_dir,
            evidence_dir=args.evidence_dir,
            max_tasks=args.max_tasks,
            max_mutants=args.max_mutants,
            backend_mode=args.backend,
            run_docker_validation=not args.skip_docker,
            run_mutation=not args.skip_mutation,
            run_probes=args.with_probes,
            only_tasks=args.only,
        )
        if not args.skip_docker and not args.skip_mutation:
            all_ok = all(
                c.quality_gate and c.quality_gate.passed for c in summary.certificates
            )
            return 0 if all_ok and len(summary.certificates) > 0 else 1
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
