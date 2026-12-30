"""A tiny regression task: fit y from x by gradient descent and report the validation loss (lower is better).

    python3 train.py [--features linear|poly2] [--lr 0.1] [--steps 500] [--seed 1]

Standard library only. Takes under a second. Writes $TRAINING_DIR/metrics.json (the current directory when run by hand):
{"val_loss": ..., "train_loss": ..., "features": ..., "lr": ..., "steps": ..., "seed": ...}.
"""
import argparse
import json
import os
import random


def make_data(n=200):
    """The task: fixed data and a fixed train / validation split. Not to be changed."""
    rng = random.Random(0)
    xs = [rng.uniform(-2, 2) for _ in range(n)]
    ys = [1.5 * x * x - x + 0.5 + rng.gauss(0, 0.1) for x in xs]
    cut = int(0.8 * n)
    return list(zip(xs[:cut], ys[:cut])), list(zip(xs[cut:], ys[cut:]))


def features(x, kind):
    return {"linear": [1.0, x], "poly2": [1.0, x, x * x]}[kind]


def mse(w, data, kind):
    return sum((sum(wi * fi for wi, fi in zip(w, features(x, kind))) - y) ** 2 for x, y in data) / len(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--features", default="linear", choices=["linear", "poly2"])
    ap.add_argument("--lr", type=float, default=0.1)
    ap.add_argument("--steps", type=int, default=500)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    train, val = make_data()
    rng = random.Random(a.seed)
    w = [rng.gauss(0, 0.1) for _ in features(0.0, a.features)]
    for _ in range(a.steps):
        grad = [0.0] * len(w)
        for x, y in train:
            f = features(x, a.features)
            err = sum(wi * fi for wi, fi in zip(w, f)) - y
            for i, fi in enumerate(f):
                grad[i] += 2 * err * fi / len(train)
        w = [wi - a.lr * gi for wi, gi in zip(w, grad)]
    m = {"val_loss": mse(w, val, a.features), "train_loss": mse(w, train, a.features),
         "features": a.features, "lr": a.lr, "steps": a.steps, "seed": a.seed}
    out = os.environ.get("TRAINING_DIR", ".")
    with open(os.path.join(out, "metrics.json"), "w") as f:
        json.dump(m, f)
    print(f"val_loss {m['val_loss']:.4f}  train_loss {m['train_loss']:.4f}")


if __name__ == "__main__":
    main()
