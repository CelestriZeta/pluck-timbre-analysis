"""Compute descriptors, rating associations and nested out-of-sample comparisons.

Run: python scripts/analyze_ccmusic.py
The default is fully offline after prepare_ccmusic_evaluation.py --download.
"""
import argparse
import csv
from dataclasses import replace
import importlib.metadata
import json
from pathlib import Path
import warnings
import numpy as np
from scipy.stats import spearmanr, rankdata
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import Ridge
from sklearn.model_selection import GridSearchCV, KFold, LeaveOneOut, LeaveOneGroupOut
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from threadpoolctl import threadpool_limits
from timbre_features import Settings, CANDIDATES, extract_features, read_audio, configuration
from prepare_ccmusic_evaluation import prepare, ROOT, RESULTS, write_csv, WORDS

SEED = 20261108
CONTROLS = ["pitch_median", "pitch_iqr", "voiced_fraction", "rms_dbfs", "duration_s", "onset_rate"]
COMPACT = CONTROLS + ["log_attack_time", "temporal_centroid", "centroid_median", "centroid_iqr",
                       "spread_median", "rolloff_median", "high_fraction_median", "flatness_median",
                       "flux_median", "residual_median", "low_harmonic_fraction_median"]
QC_FIELDS = {"onset_count", "candidate_onset_pairs", "candidate_support_pairs",
             "candidate_harmonic_frames", "candidate_persistence_frames", "harmonic_body_fraction"}


def load_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def correlation(x, y):
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 4 or np.std(x[ok]) < 1e-10 or np.std(y[ok]) < 1e-10:
        return np.nan
    return float(spearmanr(x[ok], y[ok]).statistic)


def partial_rank_correlation(x, y, controls, families):
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 12:
        return np.nan
    c = controls[ok].copy()
    for j in range(c.shape[1]):
        valid = np.isfinite(c[:, j])
        c[~valid, j] = np.median(c[valid, j]) if valid.any() else 0
        c[:, j] = rankdata(c[:, j])
    # A descriptive adjustment, not a causal estimate or independent confirmatory test.
    fam = np.asarray(families)[ok]
    dummy = np.array([fam == f for f in sorted(set(fam))[1:]], dtype=float).T
    design = np.column_stack([np.ones(ok.sum()), c, dummy])
    rx, ry = rankdata(x[ok]), rankdata(y[ok])
    rx -= design @ np.linalg.lstsq(design, rx, rcond=None)[0]
    ry -= design @ np.linalg.lstsq(design, ry, rcond=None)[0]
    return float(np.corrcoef(rx, ry)[0, 1]) if min(np.std(rx), np.std(ry)) > 1e-8 else np.nan


def association_statistics(x, y, seed, n_perm=9999, n_boot=2000):
    ok = np.isfinite(x) & np.isfinite(y)
    a, b = x[ok], y[ok]
    rho = correlation(a, b)
    if not np.isfinite(rho):
        return rho, np.nan, np.nan, np.nan
    rng = np.random.default_rng(seed)
    ar, br = rankdata(a), rankdata(b)
    ar = (ar-ar.mean()) / np.linalg.norm(ar-ar.mean())
    br = (br-br.mean()) / np.linalg.norm(br-br.mean())
    shuffled = np.array([rng.permutation(br) for _ in range(n_perm)])
    p = (1+np.sum(np.abs(shuffled @ ar) >= abs(rho)-1e-12))/(n_perm+1)
    bootstrap = []
    for indices in rng.integers(0, len(a), size=(n_boot, len(a))):
        value = correlation(a[indices], b[indices])
        if np.isfinite(value):
            bootstrap.append(value)
    lo, hi = np.percentile(bootstrap, [2.5, 97.5])
    return rho, float(p), float(lo), float(hi)


def bh_adjust(pvalues):
    p = np.asarray(pvalues, dtype=float)
    valid = np.flatnonzero(np.isfinite(p))
    result = np.full(len(p), np.nan)
    if len(valid):
        order = valid[np.argsort(p[valid])]
        adjusted = p[order]*len(order)/np.arange(1, len(order)+1)
        result[order] = np.minimum(1, np.minimum.accumulate(adjusted[::-1])[::-1])
    return result


def nested_predict(x, y, families, scheme):
    outer = LeaveOneOut() if scheme == "leave_stimulus_out" else LeaveOneGroupOut()
    groups = None if scheme == "leave_stimulus_out" else np.asarray(families)
    predicted, mean_baseline = np.zeros(len(y)), np.zeros(len(y))
    alphas = np.zeros(len(y))
    for train, test in outer.split(x, y, groups):
        pipe = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True, add_indicator=True),
                             StandardScaler(), Ridge())
        # All preprocessing is refit inside every inner split; outer labels are never consulted.
        inner = KFold(n_splits=3, shuffle=True, random_state=SEED)
        search = GridSearchCV(pipe, {"ridge__alpha": [.1, 1, 10, 100, 1000]},
                              scoring="neg_mean_absolute_error", cv=inner, n_jobs=1)
        search.fit(x[train], y[train])
        predicted[test] = search.predict(x[test])
        mean_baseline[test] = y[train].mean()
        alphas[test] = search.best_params_["ridge__alpha"]
    return predicted, mean_baseline, alphas


def model_metrics(y, pred):
    return {"mae": float(mean_absolute_error(y, pred)),
            "rmse": float(np.sqrt(mean_squared_error(y, pred))),
            "r2": float(r2_score(y, pred)), "spearman": correlation(y, pred)}


def icc_absolute_agreement(matrix):
    """Balanced two-way absolute-agreement ICC(A,1) and ICC(A,k)."""
    a = matrix[np.all(np.isfinite(matrix), axis=1)]
    n, k = a.shape
    mean = a.mean()
    ms_rows = k*np.sum((a.mean(axis=1)-mean)**2)/(n-1)
    ms_cols = n*np.sum((a.mean(axis=0)-mean)**2)/(k-1)
    err = a-a.mean(axis=1, keepdims=True)-a.mean(axis=0, keepdims=True)+mean
    ms_err = np.sum(err**2)/((n-1)*(k-1))
    return {"complete_stimuli": n, "raters": k,
            "icc_A1": float((ms_rows-ms_err)/(ms_rows+(k-1)*ms_err+k*(ms_cols-ms_err)/n)),
            "icc_Ak": float((ms_rows-ms_err)/(ms_rows+(ms_cols-ms_err)/n))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--features-only", action="store_true")
    parser.add_argument("--reuse-features", action="store_true")
    parser.add_argument("--sensitivity", action="store_true", help="Recompute features under 3 fixed alternative settings")
    args = parser.parse_args()
    stimuli = prepare()
    # Written before extraction/association: fixes mechanisms and settings without label tuning.
    (RESULTS / "feature_specification.json").write_text(json.dumps(configuration(), indent=2), encoding="utf-8")
    feature_path = RESULTS / "features.csv"
    if args.reuse_features and feature_path.exists():
        cached = load_csv(feature_path)
        feature_names = [k for k in cached[0] if k not in {"instrument", "cname", "stimulus_id"}]
        features = [{k: float(row[k]) for k in feature_names} for row in cached]
        if [r["instrument"] for r in cached] != [r["instrument"] for r in stimuli]:
            raise ValueError("Feature and stimulus order mismatch")
    else:
        features = []
        for s in stimuli:
            x, _ = read_audio(ROOT / s["audio_path"])
            features.append(extract_features(x))
            print(f"features {s['stimulus_id']:02d} {s['cname']}", flush=True)
        write_csv(feature_path, [{"stimulus_id": s["stimulus_id"], "instrument": s["instrument"],
                                  "cname": s["cname"], **f} for s, f in zip(stimuli, features)])
        feature_names = list(features[0])
    candidates = [k for values in CANDIDATES.values() for k in values]
    strong = [k for k in feature_names if k not in set(candidates) | QC_FIELDS]
    x = np.array([[f[k] for k in feature_names] for f in features])
    indices = {k: i for i, k in enumerate(feature_names)}
    output_candidates = []
    for s, f in zip(stimuli, features):
        output_candidates.append({"instrument": s["instrument"], "cname": s["cname"],
                                  **{k: f[k] for k in candidates},
                                  **{f"xlsx_{w}": s[f"xlsx_{w}"] for w in WORDS},
                                  "xlsx_primary_include": s["xlsx_primary_include"]})
    write_csv(RESULTS / "candidate_indices.csv", output_candidates)
    matrix_by_word = {}
    for word in WORDS:
        a = np.full((37, 14), np.nan)
        name_to_i = {s["instrument"]: i for i, s in enumerate(stimuli)}
        for row in load_csv(RESULTS / "ratings_long.csv"):
            if row["word"] == word and row["valid_numeric_score"] == "True":
                a[name_to_i[row["instrument"]], int(row["listener_id"])-1] = float(row["score"])
        matrix_by_word[word] = a
    reliability = {w: icc_absolute_agreement(a) for w, a in matrix_by_word.items()}
    (RESULTS / "rating_reliability.json").write_text(json.dumps(reliability, indent=2), encoding="utf-8")
    if args.sensitivity:
        settings = {"high_band_2500": replace(Settings(), high_band_hz=2500),
                    "high_band_4000": replace(Settings(), high_band_hz=4000),
                    "shorter_harmonic_window": replace(Settings(), harmonic_window=2048)}
        rows = []
        for setting, cfg in settings.items():
            for s in stimuli:
                audio, _ = read_audio(ROOT / s["audio_path"])
                f = extract_features(audio, cfg)
                rows.append({"setting": setting, "instrument": s["instrument"], **{k: f[k] for k in candidates}})
        write_csv(RESULTS / "parameter_sensitivity.csv", rows)
    if args.features_only:
        return

    associations, metrics, predictions, contrasts = [], [], [], []
    for version in ["xlsx", "integrated"]:
        include = np.array([bool(s["xlsx_primary_include"]) if version == "xlsx" else True for s in stimuli])
        selected = [s for s, keep in zip(stimuli, include) if keep]
        xx = x[include]
        families = [s["family"] for s in selected]
        plucked = np.array([s["strict_plucked"] for s in selected])
        for wi, word in enumerate(WORDS):
            y = np.array([s[f"{version}_{word}"] for s in selected])
            for ci, feature in enumerate(candidates):
                v = xx[:, indices[feature]]
                rho, p, lo, hi = association_statistics(v, y, SEED+wi*50+ci)
                associations.append({"version": version, "word": word, "feature": feature,
                                     "intended_attribute": feature in CANDIDATES[word],
                                     "n": int(np.sum(np.isfinite(v))), "spearman": rho,
                                     "permutation_p": p, "bootstrap_ci_low": lo, "bootstrap_ci_high": hi,
                                     "partial_rank_r": partial_rank_correlation(v, y, xx[:, [indices[k] for k in CONTROLS]], families),
                                     "plucked_n": int(np.sum(plucked & np.isfinite(v))),
                                     "plucked_spearman": correlation(v[plucked], y[plucked])})
            models = {"controls": CONTROLS, "compact_baseline": COMPACT,
                      "strong_baseline": strong, "candidates_with_controls": CONTROLS+CANDIDATES[word],
                      "strong_plus_target_candidates": strong+CANDIDATES[word]}
            for scheme in ["leave_stimulus_out", "leave_family_out"]:
                model_preds = {}
                for model, columns in models.items():
                    design = xx[:, [indices[k] for k in columns]]
                    with threadpool_limits(limits=1):
                        pred, mean, alpha = nested_predict(design, y, families, scheme)
                    model_preds[model] = pred
                    metrics.append({"version": version, "word": word, "scheme": scheme,
                                    "model": model, "n": len(y), "features": len(columns), **model_metrics(y, pred)})
                    for s, truth, estimate, a in zip(selected, y, pred, alpha):
                        predictions.append({"version": version, "word": word, "scheme": scheme, "model": model,
                                            "instrument": s["instrument"], "family": s["family"],
                                            "observed": truth, "predicted": float(estimate), "alpha": a})
                    print(f"{version} {word} {scheme} {model} MAE={mean_absolute_error(y,pred):.3f}", flush=True)
                metrics.append({"version": version, "word": word, "scheme": scheme,
                                "model": "training_mean", "n": len(y), "features": 0, **model_metrics(y, mean)})
                delta = np.abs(y-model_preds["strong_baseline"])-np.abs(y-model_preds["strong_plus_target_candidates"])
                rng = np.random.default_rng(SEED+wi)
                bootstrap = delta[rng.integers(0, len(delta), size=(5000, len(delta)))].mean(axis=1)
                contrasts.append({"version": version, "word": word, "scheme": scheme,
                                  "delta_mae_positive_is_better": float(delta.mean()),
                                  "conditional_bootstrap_low": float(np.percentile(bootstrap, 2.5)),
                                  "conditional_bootstrap_high": float(np.percentile(bootstrap, 97.5)),
                                  "ci_caveat": "Conditional resampling of fixed CV predictions, not model-refit or population-level confidence."})
    # Six intended comparisons per release; cross-attribute associations remain exploratory.
    for version in ["xlsx", "integrated"]:
        relevant = [r for r in associations if r["version"] == version and r["intended_attribute"]]
        for r, q in zip(relevant, bh_adjust([r["permutation_p"] for r in relevant])):
            r["intended_tests_bh_q"] = q
    for r in associations:
        r.setdefault("intended_tests_bh_q", "")
    write_csv(RESULTS / "associations.csv", associations)
    write_csv(RESULTS / "model_comparison.csv", metrics)
    write_csv(RESULTS / "out_of_fold_predictions.csv", predictions)
    write_csv(RESULTS / "incremental_value.csv", contrasts)
    environment = {k: importlib.metadata.version(k) for k in ["numpy", "scipy", "scikit-learn", "pyarrow", "openpyxl"]}
    (RESULTS / "run_metadata.json").write_text(json.dumps({"seed": SEED, "packages": environment,
        "strong_baseline_features": strong, "controls": CONTROLS,
        "inner_folds": 3, "alpha_grid": [.1, 1, 10, 100, 1000],
        "primary": "XLSX 14-rater scores, 35 provisional cross-release mappings",
        "secondary": "Maintainer paired integrated labels, 37 recordings; same sources, not independent replication",
        "novelty": "New candidate constructions in this project, not proven literature-first descriptors"}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        main()
