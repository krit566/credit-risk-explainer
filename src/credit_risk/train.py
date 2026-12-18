"""Train the models the dashboard needs and save them to models/.

Run from the repo root:  python -m credit_risk.train
"""
from sklearn.model_selection import cross_val_predict

from . import models
from .data import FEATURES, TARGET, load_clean, split
from .early_warning import EW_FEATURES, add_trend_features


def main():
    df = load_clean()
    train, test = split(df)

    gbm = models.make_gbm()
    # Pick the threshold on out-of-fold predictions from TRAIN, so the test set stays untouched
    oof = cross_val_predict(gbm, train[FEATURES], train[TARGET], cv=5, method="predict_proba")[:, 1]
    threshold = models.best_threshold(train[TARGET], oof)
    models.fit(gbm, train)
    p_test = models.predict_proba(gbm, test)
    print("GBM test:", {k: round(v, 3) for k, v in models.evaluate(test[TARGET], p_test).items()},
          "threshold:", threshold)
    models.save({"model": gbm, "threshold": threshold, "features": FEATURES}, "gbm")

    ew = models.make_gbm(EW_FEATURES)
    ew_train = add_trend_features(train)
    ew.fit(ew_train[EW_FEATURES], ew_train[TARGET])
    models.save({"model": ew, "features": EW_FEATURES}, "early_warning")
    print("Saved models to", models.MODEL_DIR)


if __name__ == "__main__":
    main()
