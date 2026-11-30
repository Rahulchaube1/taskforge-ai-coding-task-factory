"""Build the static workbench using the published TaskForge benchmark release."""
import gzip
import io
import json
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dashboard"
REPOSITORY = "Rahulchaube1/taskforge-ai-coding-task-factory"
REVISION = "23f755db79ffc978554e283af4dcffddbde6b66b"
SOURCE = f"https://github.com/{REPOSITORY}/tree/{REVISION}"
PACKAGE_FILES = (
    "instruction.md", "task.toml", "environment/Dockerfile",
    "solution/feature.patch", "solution/solve.sh", "tests/Dockerfile",
    "tests/fail_to_pass.json", "tests/pass_to_pass.json", "tests/run_verifier.py",
    "tests/test.sh", "tests/test_feature.py",
)


def fields(obj, keys):
    return {key: obj[key] for key in keys.split()}


def certificate(raw):
    cert = fields(raw, "task_id title subsystem base_commit patch_lines_added patch_lines_removed fail_to_pass_count")
    for trial in ("nop_trial", "oracle_trial"):
        cert[trial] = fields(raw[trial], "reward duration_sec feature_passed feature_total regression_passed regression_failed")
    cert["quality_gate"] = fields(raw["quality_gate"], "passed harbor_lint_clean")
    mutation = raw["mutation_report"]
    cert["mutation_report"] = fields(mutation, "total_mutants killed_mutants survived_mutants kill_rate")
    cert["mutation_report"]["outcomes"] = [
        fields(m, "mutant_id file_path line_no operator original_snippet mutated_snippet killed killing_test duration_sec")
        for m in mutation["outcomes"]
    ]
    return cert


def public_summary(raw):
    result = fields(raw, "pipeline_version completed_at")
    result["source"] = SOURCE
    result["metrics"] = fields(raw["metrics"], "tasks_generated tasks_certified total_mutants_tested total_mutants_killed mean_mutation_kill_rate")
    repo = raw["repo_profile"]
    result["repo_profile"] = fields(repo, "repo_name repo_url base_commit git_tag total_loc dependency_edges allowed_stdlib_imports")
    result["repo_profile"]["modules"] = [
        fields(m, "module_name rel_path line_count classes functions") for m in repo["modules"]
    ]
    result["repo_profile"]["extension_points"] = [
        fields(e, "module symbol subsystem rationale") for e in repo["extension_points"]
    ]
    result["rejected_candidates"] = [
        fields(c, "task_id subsystem upstream_exists rejection_reason") for c in raw["rejected_candidates"]
    ]
    result["certificates"] = [certificate(c) for c in raw["certificates"]]
    return result


def _safe_public_value(val):
    if isinstance(val, (int, float, bool)):
        return val
    if isinstance(val, str):
        if "/home/" in val or "/tmp/" in val or val.startswith("/"):
            return None
        return val
    if isinstance(val, list) and all(isinstance(x, (str, int, float, bool)) for x in val):
        return val
    return None


def public_spans(spans):
    result = []
    for span in spans:
        item = fields(span, "id parent name kind start_ms duration_ms status")
        for key in ("inputs", "outputs", "scores"):
            cleaned = {}
            for k, v in span[key].items():
                sv = _safe_public_value(v)
                if sv is not None:
                    cleaned[k] = sv
            item[key] = cleaned
        result.append(item)
    return result


def write_package(task_id, content):
    path = OUT / "packages" / f"{task_id}.tar.gz"
    path.parent.mkdir(exist_ok=True)
    with path.open("wb") as dest, gzip.GzipFile(fileobj=dest, filename="", mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as archive:
            for name, code in content.items():
                data = code.encode()
                info = tarfile.TarInfo(f"{task_id}/{name}")
                info.size = len(data)
                info.mode = 0o755 if name.endswith(".sh") else 0o644
                archive.addfile(info, io.BytesIO(data))


def main():
    # Read only an immutable, public GitHub revision. No workspace logs or credentials are used.
    source_url = f"https://codeload.github.com/{REPOSITORY}/tar.gz/{REVISION}"
    prefix = f"{REPOSITORY.split('/')[1]}-{REVISION}"
    with urlopen(source_url, timeout=60) as response:
        release = response.read()
    with tarfile.open(fileobj=io.BytesIO(release), mode="r:gz") as archive:
        def read(name):
            member = archive.getmember(f"{prefix}/{name}")
            if not member.isfile():
                raise ValueError(f"Expected a regular file at {name}")
            return archive.extractfile(member).read().decode()

        html = read("validation_evidence/dashboard.html")
        data = json.loads(re.search(r"^const DATA = (.*);$", html, re.MULTILINE)[1])
        summary = public_summary(data["summary"])
        result = {"summary": summary, "probes": {}, "files": {}, "hunks": {}, "traces": {}}
        lines = ["Published benchmark results", SOURCE, ""]
        for cert in summary["certificates"]:
            tid = cert["task_id"]
            if not re.fullmatch(r"[a-z0-9-]+", tid):
                raise ValueError(f"Invalid task identifier: {tid}")
            files = {name: read(f"generated_tasks/{tid}/{name}") for name in PACKAGE_FILES}
            write_package(tid, files)
            result["files"][tid] = files
            result["hunks"][tid] = data["hunks"][tid]
            result["probes"][tid] = fields(data["probes"][tid], "sabotage_reward partial_reward")
            result["traces"][tid] = public_spans(data["traces"][tid])
            ora, mut = cert["oracle_trial"], cert["mutation_report"]
            lines.append(f"{tid}: {ora['feature_passed']}/{ora['feature_total']} feature tests, "
                         f"{ora['regression_passed']} regressions passed, "
                         f"{mut['killed_mutants']}/{mut['total_mutants']} mutants detected")
    (OUT / "report.json").write_text(json.dumps(summary, indent=2) + "\n")
    payload = json.dumps(result, separators=(",", ":"))
    (OUT / "run-data.js").write_text(f"const DATA = {payload};\nconst RUN_LOG = {json.dumps(chr(10).join(lines))};\n")
    print(f"Built {len(summary['certificates'])} public task packages from {REVISION[:12]}")


if __name__ == "__main__":
    main()
