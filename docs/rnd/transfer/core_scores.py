import numpy as np
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def features(*, row: dict) -> list:
    return [
        row[k]
        for k in ("density", "intact", "replacement", "diversity", "weight")
    ]


def fit(*, authors: list, grades: dict) -> tuple:
    samples = []
    labels = []

    for a, rows in enumerate(authors):
        for core, row in rows.items():
            if (a, core) in grades:
                samples.append(features(row=row))
                labels.append(int(grades[a, core] == "T"))

    model = make_pipeline(StandardScaler(), LogisticRegression(alpha=1.0))
    model.fit(samples, labels)

    return model, {"graded": len(samples), "topics": sum(labels)}


def select(*, rows: dict, model) -> dict:
    cores = list(rows)
    scores = {
        k: [row[k] for row in rows.values()]
        for k in ("base", "density", "replacement")
    }
    samples = [features(row=row) for row in rows.values()]
    scores["mix"] = rankdata(samples, axis=0).mean(axis=1) if cores else []
    scores["logistic"] = model.predict_proba(samples)[:, 1] if cores else []
    rankings = {
        name: [cores[i] for i in np.argsort(-np.asarray(values), kind="stable")]
        for name, values in scores.items()
    }

    fixed = [c for c in cores if rows[c]["base"] >= 0.25]
    stable = [c for c in fixed if rows[c]["intact"] >= 0.75]
    choices = {"all": cores, "fixed": fixed, "stable": stable}

    for name, order in rankings.items():
        for k in (1, 3, 6):
            choices[f"{name}_{k}"] = order[:k]

        choices[name + "_matched"] = order[: len(stable)]

    choices["logistic_half"] = [
        c for c, p in zip(cores, scores["logistic"], strict=True) if p >= 0.5
    ]

    return choices


def calibration(*, authors: list, grades: dict, model, counts: dict) -> dict:
    samples = [features(row=row) for rows in authors for row in rows.values()]
    truth = np.array(
        [
            int(grades[a, c] == "T")
            for a, rows in enumerate(authors)
            for c in rows
        ]
    )
    probabilities = model.predict_proba(samples)[:, 1]
    prior = counts["topics"] / counts["graded"]

    return {
        "mean_prediction": round(float(probabilities.mean()), 5),
        "brier": round(float(np.mean((probabilities - truth) ** 2)), 5),
        "prior_brier": round(float(np.mean((prior - truth) ** 2)), 5),
    }
