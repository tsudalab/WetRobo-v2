"""Upload, submit, inspect and retrieve one fresh ER route GPU job.

Last checked 2026-10-10. Uses the existing approved cluster account/environment.
Stages are explicit, submission is single-use per run folder, and Slurm releases
the GPU when the inference process exits. No robot access or route edits.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess

from infer_fresh_route import validate_manifest
from infer_saved import load_cases

ROOT = Path(__file__).resolve().parents[2]
TASK = ROOT / "experiments/molmo2_er_offline"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["submit", "status", "collect", "cancel"])
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--node", help="Optional Slurm node selected after a successful environment probe")
    parser.add_argument("--reason", help="Required explanation when interrupting this run's recorded job")
    parser.add_argument("--batch", action="store_true", help="Submit a validated same-observation variant batch with one model load")
    parser.add_argument("--adapted-prompt", action="store_true", help="Primary image-sketch prompt and conditional fallback")
    parser.add_argument("--exact-ab-controls", action="store_true", help="Original A/B prompt on current and archived positive-control images")
    parser.add_argument("--sam-ab-control", action="store_true", help="One original A/B prompt on the recorded SAM visual-format control")
    args = parser.parse_args()
    run_dir = args.run_dir.resolve()
    config = json.loads((TASK / "cluster_jobs.json").read_text())
    host = f"{config['cluster_user']}@{config['login_host']}"
    remote_root = config["remote_workspace"]
    remote_run = remote_root + "/" + str(run_dir.relative_to(ROOT))
    env = {**os.environ, "SSH_AUTH_SOCK": config["ssh_agent_socket"]}
    record_path = run_dir / "er_cluster_job.json"

    def call(argv):
        output = subprocess.check_output(argv, env=env, text=True)
        print(output, end="", flush=True)
        return output

    def ssh(argv):
        return call(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, shlex.join(argv)])

    if args.stage == "submit":
        if record_path.exists():
            raise RuntimeError("A job record already exists; inspect it instead of submitting twice")
        extra_uploads = []
        extra_manifests = []
        if args.exact_ab_controls or args.sam_ab_control:
            from build_exact_ab_controls import validate_controls
            validation, image_paths = validate_controls(run_dir, expected_count=1 if args.sam_ab_control else 2)
            script_name = "cluster_fresh_variants.sh"
        elif args.adapted_prompt:
            from infer_image_sketch_adaptation import validate_inputs
            validation, image_paths = validate_inputs(run_dir)
            image_paths = list(dict.fromkeys(image_paths))
            extra_manifests = [run_dir / "fallback_manifest.json"]
            extra_uploads = ["infer_image_sketch_adaptation.py", "render_routes.py"]
            extra_manifests.append(ROOT / "experiments/molmoact_offline/report.py")
            script_name = "cluster_image_sketch_adaptation.sh"
        elif args.batch:
            batch = json.loads((run_dir / "manifest.json").read_text())
            selected = load_cases(run_dir / "manifest.json", False, "explicit_route")
            validation = []
            image_paths = []
            for case, chosen in zip(batch["cases"], selected):
                checked, checked_provenance = validate_manifest(ROOT / case["variant_manifest"])
                if case["input"]["question"] != checked["input"]["question"] or case["input"]["images"][0]["sha256"] != checked_provenance["image_sha256"]:
                    raise ValueError("Combined variant manifest differs from its checked source")
                validation.append(checked_provenance)
                image_paths.extend(chosen["images"])
            script_name = "cluster_fresh_variants.sh"
        else:
            case, validation = validate_manifest(run_dir / "manifest.json")
            image_paths = [run_dir / case["input"]["images"][0]["path"]]
            script_name = "cluster_fresh_route.sh"
        ssh(["mkdir", "-p", remote_run])
        for name in ["infer_fresh_route.py", "infer_saved.py", script_name, *extra_uploads]:
            call(["scp", "-q", "-o", "BatchMode=yes", str(TASK / name), f"{host}:{remote_root}/experiments/molmo2_er_offline/{name}"])
        for path in [run_dir / "manifest.json", *extra_manifests, *image_paths]:
            destination = remote_root + "/" + str(path.resolve().relative_to(ROOT))
            ssh(["mkdir", "-p", str(Path(destination).parent)])
            call(["scp", "-q", "-o", "BatchMode=yes", str(path), f"{host}:{destination}"])
        command = ["sbatch", "--parsable", "--job-name=molmo-er-fresh", "--partition=all",
                   "--gres=gpu:A100:1", "--cpus-per-task=4", "--mem=48G", "--time=00:20:00",
                   f"--chdir={remote_root}", f"--output={remote_run}/er-%j.log",
                   f"{remote_root}/experiments/molmo2_er_offline/{script_name}",
                   remote_root, remote_run + "/manifest.json", remote_run + "/results"]
        if args.node:
            command.insert(2, "--nodelist=" + args.node)
        job_id = ssh(command).strip().split(";")[0]
        if not job_id.isdigit():
            raise RuntimeError(f"Unexpected sbatch output {job_id!r}; inspect cluster before any retry")
        record = {"job_id": job_id, "remote_workspace": remote_root, "remote_run": remote_run,
                  "resources": {"gpu": "A100:1", "cpus": 4, "memory": "48G", "time_limit": "00:20:00"},
                  "input_validation": validation, "submitted_command": command, "robot_actions": False}
        record_path.write_text(json.dumps(record, indent=2) + "\n")
    else:
        record = json.loads(record_path.read_text())
        job_id = record["job_id"]
        queue = ssh(["squeue", "-h", "-j", job_id, "-o", "%i %T %M %R"])
        if args.stage == "cancel":
            if not args.reason:
                raise ValueError("Cancellation requires --reason")
            if not queue.strip():
                raise RuntimeError("Job is already absent; inspect/collect instead of labeling it interrupted")
            ssh(["scancel", job_id])
            record["status"] = "interrupted"
            record["interruption_reason"] = args.reason
            record["interruption_is_model_abstention"] = False
            record_path.write_text(json.dumps(record, indent=2) + "\n")
            call(["scp", "-q", "-o", "BatchMode=yes", f"{host}:{remote_run}/er-{job_id}.log", str(run_dir)])
        elif args.stage == "status":
            if "PENDING" not in queue:
                ssh(["tail", "-n", "8", f"{remote_run}/er-{job_id}.log"])
        elif queue.strip():
            raise RuntimeError("Job is still present in the queue; collect after it finishes")
        else:
            call(["scp", "-q", "-r", "-o", "BatchMode=yes", f"{host}:{remote_run}/results", str(run_dir)])
            call(["scp", "-q", "-o", "BatchMode=yes", f"{host}:{remote_run}/er-{job_id}.log", str(run_dir)])
            record["collected"] = True
            record["not_in_slurm_queue_at_collection"] = True
            record_path.write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
