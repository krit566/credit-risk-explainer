"""Does the laptop GPU help? Time the same XGBoost model on CPU and GPU, at the real size and at larger sizes.

Run from the repo root:  python scripts/gpu_benchmark.py      (about a minute; needs an NVIDIA GPU)

The larger sets are the real training rows repeated with 1% noise. They are only for timing:
repeating rows adds no information, so accuracy is reported on the real data only.
"""
import json
import time

import numpy as np
from xgboost import XGBClassifier

from credit_risk import models
from credit_risk.data import FEATURES, ROOT, SEED, TARGET, load_clean, split

SIZES = [None, 200_000, 1_000_000]      # None = the real training set
REPEATS = 3


def make_xgb(device: str) -> XGBClassifier:
    return XGBClassifier(device=device, tree_method="hist", n_estimators=400, learning_rate=0.03, max_depth=4,
                         min_child_weight=10, subsample=0.8, colsample_bytree=0.8, reg_lambda=1.0,
                         monotone_constraints=tuple(models.monotone_for(FEATURES)), random_state=SEED)


def enlarge(X, y, n, rng):
    idx = rng.integers(0, len(X), n)
    big = X[idx]
    return big + rng.normal(0, 0.01, big.shape).astype(np.float32) * X.std(axis=0), y[idx]


def fit_seconds(device, X, y, repeats):
    times = []
    for _ in range(repeats):
        start = time.perf_counter()
        make_xgb(device).fit(X, y)
        times.append(time.perf_counter() - start)
    return float(np.median(times))


def main():
    train, test = split(load_clean())
    X, y = train[FEATURES].to_numpy(np.float32), train[TARGET].to_numpy()
    X_test, y_test = test[FEATURES].to_numpy(np.float32), test[TARGET].to_numpy()
    rng = np.random.default_rng(SEED)

    make_xgb("cuda").fit(X[:2000], y[:2000])      # warm up, so GPU start-up is not counted
    out = {"timing": [], "auc": {}}
    for n in SIZES:
        Xn, yn = (X, y) if n is None else enlarge(X, y, n, rng)
        repeats = REPEATS if len(Xn) < 500_000 else 1
        cpu, gpu = (fit_seconds(d, Xn, yn, repeats) for d in ("cpu", "cuda"))
        out["timing"].append({"rows": len(Xn), "cpu_s": round(cpu, 2), "gpu_s": round(gpu, 2),
                              "gpu_speedup": round(cpu / gpu, 2)})
        print(out["timing"][-1], flush=True)

    for name, m in {"xgboost_cpu": make_xgb("cpu"), "xgboost_gpu": make_xgb("cuda")}.items():
        out["auc"][name] = round(models.evaluate(y_test, m.fit(X, y).predict_proba(X_test)[:, 1])["ROC-AUC"], 4)
    lgbm = models.fit(models.make_gbm(), train)
    out["auc"]["lightgbm_current"] = round(models.evaluate(y_test, models.predict_proba(lgbm, test))["ROC-AUC"], 4)
    print(out["auc"])

    path = ROOT / "docs" / "gpu_benchmark.json"
    path.write_text(json.dumps(out, indent=2) + "\n")
    print("Saved", path)


if __name__ == "__main__":
    main()
