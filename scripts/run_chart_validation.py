"""Offline A/B replay only. No broker imports, credentials, network or live state."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

FILES = ("history.json.gz", "tape-all.json", "tape.json")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(evidence, output, expected_manifest=None):
    evidence, output = evidence.resolve(), output.resolve()
    if evidence == output or evidence in output.parents or output in evidence.parents:
        raise ValueError("Evidence and results must be separate directories")
    if expected_manifest is not None and sha(evidence / 'manifest.json') != expected_manifest:
        raise ValueError('Unexpected manifest seal')
    manifest = json.loads((evidence / "manifest.json").read_text(encoding="utf-8"))
    if set(manifest) != set(FILES):
        raise ValueError("Unexpected evidence manifest members")
    for name in FILES:
        if sha(evidence / name) != manifest[name]:
            raise ValueError("Evidence integrity mismatch: " + name)
    identities = []
    for name, expected in (("tape-all.json", []), ("tape.json", ["symmetrical_triangle"])):
        tape = json.loads((evidence / name).read_text(encoding="utf-8"))
        if tape.get("authority") != "research_only" or tape.get("orders_authorized") is not False:
            raise ValueError("Tape is not explicitly research-only")
        if tape["policy"]["excluded_kinds"] != expected or tape["input_sha256"] != manifest["history.json.gz"]:
            raise ValueError("Wrong history or exclusion policy")
        identities.append({k: tape[k] for k in ("input_sha256", "builder_sha256", "policy_module_sha256", "detector_sha256", "detector_dependencies", "start", "cutoff")})
        if expected and any(s["kind"] in expected for rows in tape["frames"].values() for f in rows for s in f["signals"]):
            raise ValueError("Excluded pattern survived in candidate tape")
        del tape
    if identities[0] != identities[1]:
        raise ValueError("A/B source identities differ")
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("Results directory must be empty; do not overwrite an earlier run")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    manifest = verify(args.input, args.output, args.manifest_sha256)
    # Exclusive claim closes the race between two runners checking an empty bind.
    with (args.output / 'run.claim').open('x', encoding='utf-8') as claim:
        claim.write(args.manifest_sha256)
    simulator = Path(__file__).with_name("simulate_chart_regime.py")
    results = {}
    for variant, tape in (("all", "tape-all.json"), ("no-symmetric", "tape.json")):
        target = args.output / (variant + ".json")
        subprocess.run([sys.executable, str(simulator), "--history", str(args.input / "history.json.gz"),
                        "--tape", str(args.input / tape), "--output", str(target)], check=True)
        results[variant] = sha(target)
    receipt = {"status": "complete", "authority": "research_only", "orders_authorized": False,
               "manifest_sha256": args.manifest_sha256,
               "evidence_sha256": manifest, "simulator_sha256": sha(simulator),
               "runner_sha256": sha(Path(__file__)), "result_sha256": results,
               "note": "Replay completion only; container isolation requires Docker inspection receipts."}
    (args.output / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
