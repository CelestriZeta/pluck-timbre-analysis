"""Explicitly post-hoc candidate motivated by the first six candidates' results.

This output must not be reported as pre-specified or independent confirmation.
"""
import json
import numpy as np
from threadpoolctl import threadpool_limits
from timbre_features import read_audio, exploratory_low_harmonic_persistence, Settings
from prepare_ccmusic_evaluation import ROOT, RESULTS, write_csv
from analyze_ccmusic import (load_csv, association_statistics, nested_predict, model_metrics,
                            CONTROLS, partial_rank_correlation, correlation)
from dataclasses import replace


def main():
    stimuli = load_csv(RESULTS / "stimuli.csv")
    baseline = load_csv(RESULTS / "features.csv")
    metadata = json.loads((RESULTS / "run_metadata.json").read_text())
    strong = metadata["strong_baseline_features"]
    rows = []
    for s in stimuli:
        x, _ = read_audio(ROOT / s["audio_path"])
        rows.append({"instrument": s["instrument"], "cname": s["cname"],
                     **exploratory_low_harmonic_persistence(x)})
    write_csv(RESULTS / "exploratory_soft_persistence.csv", rows)
    associations, performance = [], []
    for version in ["xlsx", "integrated"]:
        use = [i for i, s in enumerate(stimuli) if version == "integrated" or s["xlsx_primary_include"] == "True"]
        x = np.array([[float(baseline[i][k]) for k in strong] for i in use])
        y = np.array([float(stimuli[i][version+"_soft"]) for i in use])
        v = np.array([rows[i]["soft_low_harmonic_persistence_exploratory"] for i in use])
        families = [stimuli[i]["family"] for i in use]
        rho, _, low, high = association_statistics(v, y, 20261108)
        associations.append({"version": version, "n": len(use), "spearman": rho,
                             "descriptive_bootstrap_low": low, "descriptive_bootstrap_high": high,
                             "partial_rank_r": partial_rank_correlation(v, y, np.array([[float(baseline[i][k]) for k in CONTROLS] for i in use]), families),
                             "plucked_n": sum(stimuli[i]["strict_plucked"] == "True" for i in use),
                             "plucked_spearman": correlation(v[np.array([stimuli[i]["strict_plucked"] == "True" for i in use])], y[np.array([stimuli[i]["strict_plucked"] == "True" for i in use])]),
                             "status": "Post-hoc discovery; no confirmatory p-value or independent validation"})
        for scheme in ["leave_stimulus_out", "leave_family_out"]:
            for model, matrix in [("strong_baseline", x), ("strong_plus_exploratory", np.column_stack([x, v]))]:
                with threadpool_limits(limits=1):
                    pred, _, _ = nested_predict(matrix, y, families, scheme)
                performance.append({"version": version, "scheme": scheme, "model": model,
                                    **model_metrics(y, pred), "status": "Data-informed feature; CV is exploratory"})
    write_csv(RESULTS / "exploratory_soft_association.csv", associations)
    write_csv(RESULTS / "exploratory_soft_models.csv", performance)
    robustness = []
    for label, cfg in [("persistence_50ms", replace(Settings(), persistence_s=.05)),
                       ("persistence_150ms", replace(Settings(), persistence_s=.15)),
                       ("harmonic_window_2048", replace(Settings(), harmonic_window=2048))]:
        for s in stimuli:
            x, _ = read_audio(ROOT / s["audio_path"])
            robustness.append({"setting": label, "instrument": s["instrument"],
                               **exploratory_low_harmonic_persistence(x, cfg)})
    write_csv(RESULTS / "exploratory_soft_robustness.csv", robustness)
    print(json.dumps(associations, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
