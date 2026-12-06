"""Download pinned maintainer data, preserve XLSX ratings, and audit alignment.

Offline after the first download. Never overwrites the user's score workbooks.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics
import urllib.request
import numpy as np
import openpyxl
from openpyxl.utils import get_column_letter
import pyarrow.ipc as ipc
from timbre_features import read_audio

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/evaluation"
INTEGRATED = DATA / "instrument_timbre"
RESULTS = ROOT / "analysis/ccmusic"
REPO = "https://huggingface.co/datasets/ccmusic-database/instrument_timbre"
PINNED_ARROW_SHA256 = "a2d52813f7b5e2ff97496cc7df5bf917e5e7bed707af57585a5de62a32175799"
PINNED_REVISION = "01a805f14f54f1c0a5df0db5bc7637c6d9560846"
PINNED_INFO_SHA256 = "93d92c5691ba85984791a614a871f60e7db3d3491a9e1ec63af3a4b4ddbeb11c"
WORKBOOK = DATA / "Timbre evaluation experimental results_timbre evaluation words_soft, thin, pure.xlsx"
CN = dict(zip(
    ["gao_hu", "er_hu", "zhong_hu", "ge_hu", "di_yin_ge_hu", "jing_hu", "ban_hu",
     "bang_di", "qu_di", "xin_di", "da_di", "gao_yin_sheng", "zhong_yin_sheng", "di_yin_sheng",
     "gao_yin_suo_na", "zhong_yin_suo_na", "ci_zhong_yin_suo_na", "di_yin_suo_na",
     "gao_yin_guan", "zhong_yin_guan", "di_yin_guan", "bei_di_yin_guan", "ba_wu", "xun", "xiao",
     "liu_qin", "xiao_ruan", "pi_pa", "yang_qin", "zhong_ruan", "da_ruan", "gu_zheng", "gu_qin",
     "kong_hou", "san_xian", "yun_luo", "bian_zhong"],
    ["高胡", "二胡", "中胡", "革胡", "低音革胡", "京胡", "板胡", "梆笛", "曲笛", "新笛", "大笛",
     "高音笙", "中音笙", "低音笙", "高音唢呐", "中音唢呐", "次中音唢呐", "低音唢呐", "高音管",
     "中音管", "低音管", "倍低音管", "巴乌", "埙", "箫", "柳琴", "小阮", "琵琶", "扬琴", "中阮",
     "大阮", "古筝", "古琴", "箜篌", "三弦", "云锣", "编钟"]))
WORDS = {"soft": ("柔和 ", "mellow"), "thin": ("单薄", "thin"), "pure": ("纯净", "pure")}
PLUCKED = {"liu_qin", "xiao_ruan", "pi_pa", "zhong_ruan", "da_ruan", "gu_zheng", "gu_qin", "kong_hou", "san_xian"}


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download_if_missing():
    INTEGRATED.mkdir(parents=True, exist_ok=True)
    meta_file = INTEGRATED / "repository_metadata.json"
    if meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    else:
        meta = {"download_revision": PINNED_REVISION, "source_url": REPO}
        meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    rev = meta["download_revision"]
    if rev != PINNED_REVISION:
        raise ValueError("Metadata revision differs from the audited fixed snapshot")
    for relative in ["README.md", "default/Chinese/dataset_info.json", "default/Chinese/data-00000-of-00001.arrow"]:
        dest = INTEGRATED / Path(relative).name
        if not dest.exists():
            with urllib.request.urlopen(f"{REPO}/resolve/{rev}/{relative}", timeout=60) as src, dest.open("wb") as dst:
                while block := src.read(1024*1024):
                    dst.write(block)
    if sha256(INTEGRATED / "data-00000-of-00001.arrow") != PINNED_ARROW_SHA256:
        raise ValueError("Arrow differs from audited snapshot; inspect a new version before analysis")


def prepare():
    RESULTS.mkdir(parents=True, exist_ok=True)
    arrow = INTEGRATED / "data-00000-of-00001.arrow"
    if not arrow.exists():
        raise FileNotFoundError("Run prepare_ccmusic_evaluation.py --download first")
    if sha256(arrow) != PINNED_ARROW_SHA256:
        raise ValueError("Unverified Arrow contents")
    if sha256(INTEGRATED / "dataset_info.json") != PINNED_INFO_SHA256:
        raise ValueError("Instrument label mapping differs from the audited snapshot")
    info = json.loads((INTEGRATED / "dataset_info.json").read_text(encoding="utf-8"))
    names = info["features"]["instrument"]["names"]
    table = ipc.open_stream(str(arrow)).read_all().to_pylist()
    w = openpyxl.load_workbook(WORKBOOK, read_only=True, data_only=False)
    sd = openpyxl.load_workbook(DATA / "Timbre evaluation experimental results_standard deviation.xlsx", read_only=True, data_only=True).active
    columns = {str(sd.cell(1, c).value).strip(): c for c in range(2, 39)}
    audio_dir = INTEGRATED / "audio"
    audio_dir.mkdir(exist_ok=True)
    stimuli, long_scores, alignment, issues = [], [], [], []
    for row in sorted(table, key=lambda r: r["instrument"]):
        key = names[row["instrument"]]
        name = CN[key]
        col = columns[name]
        dest = audio_dir / Path(row["audio"]["path"]).name
        content = row["audio"]["bytes"]
        if not dest.exists():
            dest.write_bytes(content)
        if sha256(dest) != hashlib.sha256(content).hexdigest():
            raise ValueError(f"Extracted audio changed: {dest}")
        _, metadata = read_audio(dest)
        family = ("plucked" if key in PLUCKED else "struck_string" if key == "yang_qin"
                  else "percussion" if key in {"yun_luo", "bian_zhong"}
                  else "bowed" if row["instrument"] <= 6 else "wind")
        # The two releases disagree markedly for these names, including opposite ordering.
        # Do not silently swap user labels based on which assignment improves correlation.
        ambiguous = key in {"kong_hou", "san_xian"}
        record = {"stimulus_id": int(row["instrument"])+1, "instrument": key, "cname": name,
                  "family": family, "strict_plucked": key in PLUCKED,
                  "audio_path": dest.relative_to(ROOT).as_posix(), "sha256": sha256(dest),
                  "xlsx_primary_include": not ambiguous,
                  "alignment_status": "cross_release_name_score_conflict" if ambiguous else "maintainer_name_mapping_provisional",
                  **metadata}
        for word, (sheet, hf_column) in WORDS.items():
            values = []
            for r in range(3, 17):
                cell = w[sheet].cell(r, col)
                address = f"{get_column_letter(col)}{r}"
                value = cell.value
                valid = isinstance(value, (int, float)) and 1 <= value <= 9
                long_scores.append({"instrument": key, "cname": name, "word": word,
                                    "listener_id": r-2, "raw_value": value,
                                    "score": value if valid else "", "valid_numeric_score": valid,
                                    "sheet": sheet, "cell": address})
                if valid:
                    values.append(float(value))
                else:
                    issues.append({"type": "invalid_or_missing_rating", "sheet": sheet,
                                   "cell": address, "raw_value": value})
            record[f"xlsx_{word}"] = statistics.mean(values)
            record[f"xlsx_{word}_sd"] = statistics.stdev(values)
            record[f"xlsx_{word}_n"] = len(values)
            record[f"integrated_{word}"] = float(row[hf_column])
            alignment.append({"instrument": key, "cname": name, "word": word,
                              "xlsx_mean": record[f"xlsx_{word}"], "xlsx_n": len(values),
                              "integrated_mean": float(row[hf_column]),
                              "difference": float(row[hf_column])-record[f"xlsx_{word}"],
                              "primary_include": not ambiguous})
        stimuli.append(record)
    # The advertised summary column contains constants, not formulas, and must be checked independently.
    for r in range(2, 18):
        actual = statistics.mean(sd.cell(r, c).value for c in range(2, 39))
        stored = sd.cell(r, 40).value
        if stored is None or abs(stored-actual) > 1e-5:
            issues.append({"type": "incorrect_sd_summary", "sheet": sd.title,
                           "cell": sd.cell(r, 40).coordinate, "word": sd.cell(r, 1).value,
                           "stored": stored, "recomputed": actual})
    write_csv(RESULTS / "stimuli.csv", stimuli)
    write_csv(RESULTS / "ratings_long.csv", long_scores)
    write_csv(RESULTS / "rating_version_comparison.csv", alignment)
    meta = json.loads((INTEGRATED / "repository_metadata.json").read_text(encoding="utf-8"))
    audit = {"revision": meta["download_revision"], "arrow_sha256": sha256(arrow),
             "xlsx_sha256": sha256(WORKBOOK), "audio_count": len(stimuli),
             "primary_count": sum(r["xlsx_primary_include"] for r in stimuli),
             "issues": issues,
             "alignment_caveat": "Names map between releases, but raw XLSX audio provenance is not independently established for all 37. Primary XLSX results are provisional cross-release analyses, not confirmed original-stimulus validation.",
             "excluded_names": ["kong_hou", "san_xian"],
             "demo_caveat": "Old 1-37 WAV is 187.168 s and contains spoken sequence numbers 1 through 24 only. Not used for feature extraction.",
             "integrated_labels": "Paired maintainer labels, separate version; never substituted for individual XLSX scores."}
    (RESULTS / "data_audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return stimuli


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download:
        download_if_missing()
    result = prepare()
    print(f"Prepared {len(result)} stimuli; 35 provisional XLSX mappings, 37 paired integrated labels.")
