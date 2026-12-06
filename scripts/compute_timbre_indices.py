"""Compute physical candidate values for a WAV; this is not a trained rating scale."""
import argparse
import json
from pathlib import Path
import numpy as np
from timbre_features import (Settings, CANDIDATES, read_audio, extract_features,
                             exploratory_low_harmonic_persistence, configuration)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("wav", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    x, metadata = read_audio(args.wav)
    features = extract_features(x)
    indices = {k: features[k] for names in CANDIDATES.values() for k in names}
    indices.update(exploratory_low_harmonic_persistence(x))
    result = {"audio": str(args.wav.resolve()), "metadata": metadata,
              "indices": {k: v if np.isfinite(v) else None for k, v in indices.items()},
              "qc": {k: features[k] for k in ["voiced_fraction", "candidate_onset_pairs", "candidate_support_pairs", "candidate_harmonic_frames"]},
              "definition": configuration(),
              "interpretation": "Candidate measurements, not validated adjective scores. The exploratory persistence index was designed after examining round-1 associations."}
    content = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content+"\n", encoding="utf-8")
    else:
        print(content)


if __name__ == "__main__":
    main()
