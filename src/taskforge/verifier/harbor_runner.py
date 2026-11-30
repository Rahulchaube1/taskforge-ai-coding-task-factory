"""Harbor v0.25.x lint & Docker trial execution wrapper."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from taskforge.models import HarborTrialResult


def _find_harbor_bin() -> str:
    """Locate the Harbor CLI binary in the current Python environment or PATH."""
    venv_harbor = Path(sys.executable).parent / "harbor"
    if venv_harbor.exists():
        return str(venv_harbor)
    found = shutil.which("harbor")
    if found:
        return found
    raise FileNotFoundError(
        "Harbor CLI ('harbor') not found on PATH. Install with: pip install 'harbor==0.25.*'"
    )


def run_harbor_lint(task_dir: str | Path) -> tuple[bool, list[str]]:
    """Run ``harbor lint <task_dir> --json`` and return (is_clean, findings)."""
    harbor_bin = _find_harbor_bin()
    proc = subprocess.run(
        [harbor_bin, "lint", str(task_dir), "--json"],
        capture_output=True,
        text=True,
    )
    findings: list[str] = []
    stdout = proc.stdout.strip()
    if stdout:
        try:
            data = json.loads(stdout)
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict):
                        rule = item.get("rule", "unknown")
                        msg = item.get("message", "")
                        path = item.get("path", "")
                        findings.append(f"[{rule}] {path}: {msg}")
                    else:
                        findings.append(str(item))
        except json.JSONDecodeError:
            if proc.returncode != 0:
                findings.append(stdout)

    if proc.returncode != 0 and not findings:
        findings.append(proc.stderr.strip() or f"harbor lint exited with {proc.returncode}")

    return len(findings) == 0 and proc.returncode == 0, findings


def _discover_trial_artifacts(out_dir: Path) -> tuple[float | None, dict | None]:
    """Locate reward.txt and report.json inside a Harbor job output directory."""
    reward: float | None = None
    report: dict | None = None

    reward_files = sorted(out_dir.rglob("reward.txt"))
    if reward_files:
        raw = reward_files[-1].read_text(encoding="utf-8").strip()
        try:
            reward = float(raw)
        except ValueError:
            reward = None

    report_files = sorted(out_dir.rglob("report.json"))
    if report_files:
        try:
            report = json.loads(report_files[-1].read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            report = None

    # Fallback: inspect Harbor's result.json if reward.txt wasn't downloaded separately
    if reward is None:
        for res_file in sorted(out_dir.rglob("result.json")):
            try:
                data = json.loads(res_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            vr = data.get("verifier_result") or {}
            rewards = vr.get("rewards") or {}
            if "reward" in rewards and rewards["reward"] is not None:
                reward = float(rewards["reward"])
                break

    return reward, report


def run_harbor_trial(
    task_dir: str | Path,
    agent: str,
    jobs_root: str | Path,
    *,
    job_name: str | None = None,
    timeout_sec: int = 600,
) -> HarborTrialResult:
    """Execute the exact Track 1 Harbor validation command for ``nop`` or ``oracle``."""
    harbor_bin = _find_harbor_bin()
    task_path = Path(task_dir).resolve()
    jobs_dir = Path(jobs_root).resolve()
    jobs_dir.mkdir(parents=True, exist_ok=True)
    resolved_job_name = job_name or f"{task_path.name}-{agent}"
    job_out_dir = jobs_dir / resolved_job_name
    if job_out_dir.exists():
        shutil.rmtree(job_out_dir)

    cmd = [
        harbor_bin,
        "run",
        "-p",
        str(task_path),
        "-a",
        agent,
        "-k",
        "1",
        "-o",
        str(jobs_dir),
        "--job-name",
        resolved_job_name,
        "--no-delete",
        "-y",
    ]
    cmd_str = " ".join(cmd)

    start = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        duration = round(time.perf_counter() - start, 2)
        reward, report = _discover_trial_artifacts(job_out_dir)

        feat = (report or {}).get("feature", {})
        reg = (report or {}).get("regression", {})
        combined = (proc.stdout + "\n" + proc.stderr).strip()
        tail = "\n".join(combined.splitlines()[-25:])

        return HarborTrialResult(
            agent=agent,
            command=cmd_str,
            exit_code=proc.returncode,
            reward=reward,
            duration_sec=duration,
            job_dir=str(job_out_dir),
            feature_passed=int(feat.get("passed", 0)),
            feature_total=int(feat.get("total", 0)),
            regression_passed=int(reg.get("passed", 0)),
            regression_failed=int(reg.get("failed", 0)),
            stdout_tail=tail,
            error=None if proc.returncode == 0 else f"harbor exited with {proc.returncode}",
        )
    except subprocess.TimeoutExpired:
        duration = round(time.perf_counter() - start, 2)
        return HarborTrialResult(
            agent=agent,
            command=cmd_str,
            exit_code=124,
            reward=None,
            duration_sec=duration,
            job_dir=str(job_out_dir),
            error=f"Timed out after {timeout_sec}s",
        )
