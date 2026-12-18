"""Thin-file scoring: people with no credit history but a UPI payments trail.

Millions of first-time borrowers in India have no bureau record, so a classic model
has nothing to score and the bank says no. Their UPI history (salary credits, bill
payments, recharges, merchant spends) can say a lot about how they handle money.

There is no public dataset of this (it is private bank and app data), so this module
GENERATES a synthetic one. The data is invented; the point is the method:
which signals to build, how to validate, and how many good customers a bank could
approve that it rejects today. Say this clearly in interviews.
"""
import numpy as np
import pandas as pd

THIN_FEATURES = [
    "months_active",          # how long they have used UPI
    "avg_monthly_inflow",     # money coming in (INR)
    "inflow_regularity",      # 0-1: does money arrive on the same days each month (salary-like)?
    "bill_on_time_rate",      # 0-1: utility, rent, phone bills paid by the due date
    "recharge_regularity",    # 0-1: steady prepaid recharges
    "merchant_diversity",     # number of different merchants paid per month
    "p2p_share",              # 0-1: share of outflow that is person-to-person transfers
    "low_balance_days",       # days per month the balance was near zero
    "bounce_count",           # failed autopay/mandates in the last 6 months
    "spend_to_inflow",        # outflow / inflow
]


def generate(n: int = 20000, seed: int = 7) -> pd.DataFrame:
    """Simulate thin-file applicants. A hidden 'financial discipline' trait drives both
    their UPI behaviour and whether they would repay a small loan."""
    rng = np.random.default_rng(seed)
    discipline = rng.normal(0, 1, n)                     # hidden: never given to the model
    income_level = rng.normal(0, 1, n)                   # hidden: log-income, loosely tied to discipline
    income_level = 0.3 * discipline + np.sqrt(1 - 0.09) * income_level

    def unit(x):  # squash to 0-1
        return 1 / (1 + np.exp(-x))

    df = pd.DataFrame({
        "months_active": np.clip(rng.gamma(3, 6, n) + 2 * discipline, 1, 60).round(),
        "avg_monthly_inflow": np.round(np.exp(10.0 + 0.5 * income_level + rng.normal(0, 0.25, n)), -2),
        "inflow_regularity": unit(0.6 + 0.9 * discipline + 0.4 * income_level + rng.normal(0, 0.8, n)),
        "bill_on_time_rate": unit(1.2 + 1.3 * discipline + rng.normal(0, 0.9, n)),
        "recharge_regularity": unit(0.5 + 0.6 * discipline + rng.normal(0, 1.0, n)),
        "merchant_diversity": np.clip(rng.poisson(np.exp(2.2 + 0.2 * income_level + 0.1 * discipline)), 0, 80),
        "p2p_share": unit(-0.5 - 0.3 * discipline + rng.normal(0, 0.9, n)),
        "low_balance_days": np.clip(rng.poisson(np.exp(1.6 - 0.6 * discipline - 0.3 * income_level)), 0, 30),
        "bounce_count": rng.poisson(np.exp(-1.0 - 0.9 * discipline)),
        "spend_to_inflow": np.clip(rng.normal(0.85 - 0.08 * discipline, 0.15, n), 0.2, 1.8),
    })
    # Who would default on a small loan: mostly discipline, a little income, plus luck
    logit = -1.9 - 1.2 * discipline - 0.4 * income_level + rng.normal(0, 0.7, n)
    df["default"] = (rng.random(n) < unit(logit)).astype(int)
    return df


def approvals_at_risk_budget(y_true, p, max_default_rate: float) -> dict:
    """Approve people from safest to riskiest until the approved group's default rate
    reaches the bank's tolerance. How many can we approve?"""
    order = np.argsort(np.asarray(p))
    y_sorted = np.asarray(y_true)[order]
    running = np.cumsum(y_sorted) / np.arange(1, len(y_sorted) + 1)
    ok = np.where(running <= max_default_rate)[0]
    n_ok = int(ok.max() + 1) if len(ok) else 0
    return {
        "approved": n_ok,
        "approval_rate": n_ok / len(y_sorted),
        "default_rate_of_approved": float(running[n_ok - 1]) if n_ok else np.nan,
        "good_customers_found": int(n_ok - np.sum(y_sorted[:n_ok])),
    }
