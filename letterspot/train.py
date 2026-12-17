"""Train the letter model.

    python -m letterspot.train                      # test set = every recorded person
    python -m letterspot.train --test-speakers akash  # others you recorded are used for training
    python -m letterspot.train --final                 # after measuring: learn from everyone, for Vaani

Saves the best epoch (by the held-out TTS voices) to letterspot/out/letterspot.pt.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from letterspot.audio import CLIP_SECS, N_MELS
from letterspot.data import LetterSet, find_clips, split
from letterspot.labels import LETTERS
from letterspot.model import LetterNet

OUT = Path(__file__).resolve().parent / "out"


def accuracy(model, loader) -> float:
    model.eval()
    right = total = 0
    with torch.no_grad():
        for x, y in loader:
            right += (model(x).argmax(1) == y).sum().item()
            total += len(y)
    return right / max(1, total)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-speakers", nargs="*", default=None)
    ap.add_argument("--final", action="store_true",
                    help="train on every recorded person too (no test set): the model Vaani uses, after you have measured")
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--repeat", type=int, default=4, help="augmented copies of each training clip per epoch")
    ap.add_argument("--width", type=int, default=32)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--data", default=None)
    args = ap.parse_args()
    torch.manual_seed(0)

    clips = find_clips(Path(args.data)) if args.data else find_clips()
    tr, va, te = split(clips, [] if args.final else args.test_speakers)
    def who(cs):
        return sorted({c.speaker for c in cs})
    print(f"train {len(tr)} clips from {len(who(tr))} speakers | val {len(va)} {who(va)} | test {len(te)} {who(te)}")
    if not tr or not va:
        raise SystemExit("Not enough data: run letterspot.synth (and letterspot.record) first.")

    train_dl = DataLoader(LetterSet(tr, True, args.repeat), args.batch, shuffle=True, num_workers=args.workers)
    val_dl = DataLoader(LetterSet(va, False), args.batch)
    test_dl = DataLoader(LetterSet(te, False), args.batch) if te else None

    model = LetterNet(len(LETTERS), args.width)
    print(f"{sum(p.numel() for p in model.parameters()):,} parameters")
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-3)
    steps = args.epochs * len(train_dl)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=args.lr, total_steps=steps)
    loss_fn = nn.CrossEntropyLoss(label_smoothing=0.1)

    OUT.mkdir(exist_ok=True)
    best, history = -1.0, []
    for epoch in range(1, args.epochs + 1):
        model.train()
        t0, losses = time.time(), []
        for x, y in train_dl:
            opt.zero_grad()
            loss = loss_fn(model(x), y)
            loss.backward()
            opt.step()
            sched.step()
            losses.append(loss.item())
        va_acc = accuracy(model, val_dl)
        history.append({"epoch": epoch, "loss": float(np.mean(losses)), "val": va_acc})
        mark = ""
        if va_acc > best:
            best = va_acc
            torch.save({"state": model.state_dict(), "letters": LETTERS, "width": args.width,
                        "n_mels": N_MELS, "clip_secs": CLIP_SECS}, OUT / "letterspot.pt")
            mark = "  saved"
        print(f"epoch {epoch:2d}  loss {np.mean(losses):.3f}  val {va_acc:.1%}  ({time.time() - t0:.0f}s){mark}", flush=True)

    model.load_state_dict(torch.load(OUT / "letterspot.pt")["state"])
    result = {"best_val": best, "history": history}
    if test_dl:
        result["test"] = accuracy(model, test_dl)
        print(f"\nTest (people never heard in training): {result['test']:.1%} on {len(te)} clips")
    else:
        print("\nNo test speakers yet: record some with letterspot.record for an honest number.")
    (OUT / "train_result.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
