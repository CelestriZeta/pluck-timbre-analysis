"""Summarize CTIS metadata and export the first listening-screening candidate pool.

This is a metadata audit, not an acoustic analysis or a single-note annotation.
Run from any directory: python scripts/audit_experiment_readiness.py
"""

import collections
import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "ctis_plucked"
OUTPUT = ROOT / "analysis"
TARGET_CODES = ("T0262", "T0260", "T0238", "T0171", "T0159", "T0318", "T0323")


def summarize(rows):
    formats = collections.Counter(
        (r["sample_rate_hz"], r["channels"], r["bits_per_sample"]) for r in rows
    )
    decay = [r for r in rows if r["has_decay_keyword"]]
    return {
        "recording_count": len(rows),
        "duration_hours": sum(r["duration_s"] for r in rows) / 3600,
        "filename_repeat_group_count": len(
            {r["suggested_repeat_group"] for r in rows}
        ),
        "decay_keyword_recording_count": len(decay),
        "decay_keyword_duration_minutes": sum(r["duration_s"] for r in decay) / 60,
        "decay_filename_repeat_group_count": len(
            {r["suggested_repeat_group"] for r in decay}
        ),
        "formats": [
            {"sample_rate_hz": rate, "channels": channels,
             "bits_per_sample": bits, "recording_count": count}
            for (rate, channels, bits), count in sorted(formats.items())
        ],
    }


def main():
    rows = [json.loads(line) for line in
            (DATA / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    core = [r for r in rows if r["subset"] == "core_plucked"]
    target = [r for r in core if r["code"] in TARGET_CODES]
    candidates = [r for r in target if r["has_decay_keyword"]]
    code_summary = []
    for code in TARGET_CODES:
        selected = [r for r in target if r["code"] == code]
        if not selected:
            raise ValueError(f"Missing expected instrument code: {code}")
        code_summary.append({"code": code, "cname": selected[0]["cname"],
                             **summarize(selected)})
    summary = {
        "basis": "Local manifest fields and file existence only; no listening or feature extraction.",
        "caveat": "Filename groups are not verified performer, physical instrument or session IDs.",
        "all_local": summarize(rows),
        "existing_audio_count": sum((DATA / r["relative_path"]).is_file() for r in rows),
        "strict_plucked": summarize(core),
        "target_instruments": summarize(target),
        "by_target_code": code_summary,
        "candidate_definition": "core_plucked AND code in TARGET_CODES AND has_decay_keyword",
        "candidate_count": len(candidates),
        "missing_requested_instrument": "秦琴：本地官方标签未检出独立类别。",
    }
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "experiment_readiness.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    fields = ["recording_id", "code", "cname", "relative_path", "duration_s",
              "sample_rate_hz", "channels", "dynamics_from_filename",
              "repeat_from_filename", "suggested_repeat_group", "review_status"]
    with (OUTPUT / "target_decay_candidates.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in sorted(candidates, key=lambda r: (TARGET_CODES.index(r["code"]), r["filename"])):
            item = {field: r.get(field, "") for field in fields}
            item["recording_id"] = r["id"]
            item["review_status"] = "未听审；不是单音事件标签"
            writer.writerow(item)
    print(json.dumps({"recordings": len(rows), "strict_plucked": len(core),
                      "target_recordings": len(target), "candidates": len(candidates),
                      "candidate_repeat_groups": len({r["suggested_repeat_group"] for r in candidates})},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
