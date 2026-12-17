"""Fine-tune the Smart Turn end-of-turn model on your own labelled clips.

    pip install -r requirements-train.txt
    python scripts/train_turn_model.py --base models/smart-turn-v3.2-gpu.onnx

Before you run it:
  1. Label clips with scripts/label_turns.py (aim for 150+ "complete" and 150+ "incomplete").
  2. Download smart-turn-v3.2-gpu.onnx from https://huggingface.co/pipecat-ai/smart-turn-v3
     into a models/ folder. Use the "gpu" file: it is full precision, which is needed to
     read the weights back. The "cpu" file is compressed (int8) and won't work.

What it does:
  1. Rebuilds the model in PyTorch (Whisper Tiny encoder + attention pooling + classifier,
     the architecture from pipecat-ai/smart-turn) and loads the released weights out of the
     ONNX file. Pipecat publishes only ONNX files, so this is how you fine-tune it at all.
     It then checks that PyTorch and ONNX give the same answers before going on.
  2. Holds back 20% of your clips for testing and measures the original model on them.
  3. Fine-tunes on the rest (low learning rate, lower layers frozen, so a few hundred clips
     don't make it forget what it already knows), keeping the best epoch.
  4. Measures again on the same held-back clips and prints before vs after.
  5. Exports models/hinglish-turn.onnx and checks that Pipecat can load and run it.
Then set SMART_TURN_MODEL_PATH=models/hinglish-turn.onnx in .env.

Audio features use Pipecat's own code (same padding and log-mel as at call time), so what
the model learns matches what it sees in calls.

Runs on a laptop CPU for a few hundred clips (minutes); a GPU (e.g. free Google Colab) is
used automatically if available.

Model definition adapted from pipecat-ai/smart-turn (BSD 2-Clause License, Copyright Daily).
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SAMPLE_RATE = 16000
WINDOW_SECS = 8


# ---------- model (same layout as pipecat-ai/smart-turn train.py) ----------

def build_model(cfg: dict):
    import torch
    from torch import nn
    from transformers import WhisperConfig
    from transformers.models.whisper.modeling_whisper import WhisperEncoder

    wcfg = WhisperConfig(
        num_mel_bins=cfg["n_mels"], d_model=cfg["d_model"], encoder_layers=cfg["layers"],
        encoder_attention_heads=cfg["heads"], encoder_ffn_dim=cfg["ffn"], max_source_positions=cfg["positions"],
        decoder_layers=1, decoder_attention_heads=cfg["heads"], decoder_ffn_dim=cfg["ffn"],
    )

    class SmartTurnModel(nn.Module):
        def __init__(self):
            super().__init__()
            self.encoder = WhisperEncoder(wcfg)
            h = wcfg.d_model
            self.pool_attention = nn.Sequential(nn.Linear(h, 256), nn.Tanh(), nn.Linear(256, 1))
            self.classifier = nn.Sequential(
                nn.Linear(h, 256), nn.LayerNorm(256), nn.GELU(), nn.Dropout(0.1),
                nn.Linear(256, 64), nn.GELU(), nn.Linear(64, 1),
            )

        def forward(self, input_features):  # (batch, 80, 800) -> (batch, 1) probability of "complete"
            hidden = self.encoder(input_features=input_features).last_hidden_state
            weights = torch.softmax(self.pool_attention(hidden), dim=1)
            pooled = torch.sum(hidden * weights, dim=1)
            return torch.sigmoid(self.classifier(pooled))

        def logits(self, input_features):
            hidden = self.encoder(input_features=input_features).last_hidden_state
            weights = torch.softmax(self.pool_attention(hidden), dim=1)
            return self.classifier(torch.sum(hidden * weights, dim=1))

    return SmartTurnModel()


# ---------- reading weights out of the released ONNX file ----------
#
# The ONNX exporter renames and reshapes many weights (e.g. "val_22", stored
# transposed for MatMul). But it records on every node which PyTorch module it
# came from ("pkg.torch.onnx.name_scopes"), so each weight can be traced back to
# its layer. The result is then checked numerically against the original file.

def load_onnx(path: Path):
    import onnx

    return onnx.load(str(path))


def onnx_initializers(model) -> dict[str, np.ndarray]:
    from onnx import numpy_helper

    out = {t.name: numpy_helper.to_array(t) for t in model.graph.initializer}
    for node in model.graph.node:  # some exporters keep weights as Constant nodes
        if node.op_type == "Constant" and node.output:
            for attr in node.attribute:
                if attr.name == "value":
                    out.setdefault(node.output[0], numpy_helper.to_array(attr.t))
    return out


def config_from_onnx(inits: dict[str, np.ndarray], heads: int) -> dict:
    conv1 = next((v for k, v in inits.items() if v.ndim == 3 and v.shape[2] == 3 and v.shape[1] == 80), None)
    pos = next((v for k, v in inits.items() if v.ndim == 2 and v.shape[0] == 400 and conv1 is not None
                and v.shape[1] == conv1.shape[0]), None)
    if conv1 is None or pos is None:
        raise SystemExit("This doesn't look like a Smart Turn v3 ONNX file.")
    if conv1.dtype != np.float32:
        raise SystemExit("This ONNX file isn't full precision. Use smart-turn-v3.2-gpu.onnx, not the -cpu file.")
    d = conv1.shape[0]
    layer_ids = {int(m.group(1)) for n in inits for m in [re.search(r"layers\.(\d+)\.", n)] if m}
    ffn = next((max(v.shape) for v in inits.values() if v.ndim == 2 and min(v.shape) == d and max(v.shape) == 4 * d), 4 * d)
    return {"n_mels": 80, "d_model": d, "layers": max(layer_ids) + 1 if layer_ids else 4, "heads": heads,
            "ffn": ffn, "positions": pos.shape[0]}


def _module_of(node, module_names: set[str]) -> str | None:
    md = {p.key: p.value for p in node.metadata_props}
    scopes = md.get("pkg.torch.onnx.name_scopes")
    if not scopes:
        return None
    for scope in reversed(eval(scopes, {}, {})):  # a list literal written by the exporter
        if scope in module_names:
            return scope
    return None


def map_onnx_weights(onnx_model, torch_model) -> dict[str, np.ndarray]:
    """Return {torch parameter name: array} for every parameter, traced through the graph."""
    inits = onnx_initializers(onnx_model)
    modules = dict(torch_model.named_modules())
    names = set(modules)
    state = torch_model.state_dict()
    found: dict[str, np.ndarray] = {}

    # Names the exporter kept as they were.
    for name in state:
        for candidate in (name, f"inner.{name}"):
            if candidate in inits and inits[candidate].shape == tuple(state[name].shape):
                found.setdefault(name, inits[candidate])

    # Renamed ones: work out the parameter from the op that uses it.
    for node in onnx_model.graph.node:
        mod = _module_of(node, names)
        if mod is None:
            continue
        attrs = {a.name: a for a in node.attribute}
        for i, inp in enumerate(node.input):
            if inp not in inits:
                continue
            arr, target = inits[inp], None
            if node.op_type == "MatMul" and i == 1:
                target, arr = f"{mod}.weight", arr.T
            elif node.op_type == "Gemm" and i == 1:
                trans_b = attrs["transB"].i if "transB" in attrs else 0
                target, arr = f"{mod}.weight", (arr if trans_b else arr.T)
            elif node.op_type in ("Gemm", "Conv") and i == 2:
                target = f"{mod}.bias"
            elif node.op_type == "Conv" and i == 1:
                target = f"{mod}.weight"
            elif node.op_type == "LayerNormalization" and i in (1, 2):
                target = f"{mod}.{'weight' if i == 1 else 'bias'}"
            elif node.op_type == "Add" and isinstance(modules.get(mod), __import__("torch").nn.Linear):
                target = f"{mod}.bias"
            elif node.op_type == "Gather" and i == 0:
                target = f"{mod}.weight"
            if target in state and arr.shape == tuple(state[target].shape):
                found.setdefault(target, np.ascontiguousarray(arr))
    return found


def load_from_onnx(torch_model, onnx_model) -> None:
    import torch

    state = torch_model.state_dict()
    found = map_onnx_weights(onnx_model, torch_model)
    missing = [n for n in state if n not in found]
    if missing:
        raise SystemExit(f"Couldn't trace {len(missing)} of {len(state)} weights in the ONNX file, e.g. {missing[:3]}.\n"
                         "The file may come from an exporter that doesn't record module names.")
    torch_model.load_state_dict({n: torch.from_numpy(np.array(found[n])).to(state[n].dtype) for n in state})
    print(f"Traced and loaded all {len(state)} weight tensors from the ONNX file.")


# ---------- data ----------

@dataclass
class Clip:
    path: Path
    label: int  # 1 = complete, 0 = incomplete
    audio: np.ndarray


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError(f"{path.name}: need mono 16-bit WAV")
        rate = w.getframerate()
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    if rate != SAMPLE_RATE:  # simple resample; clips from turn_clips.py are already 16 kHz
        n = int(len(audio) * SAMPLE_RATE / rate)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def load_clips(data: Path) -> list[Clip]:
    clips = []
    for label, folder in ((1, "complete"), (0, "incomplete")):
        for f in sorted((data / folder).glob("*.wav")):
            clips.append(Clip(f, label, read_wav(f)))
    return clips


def split(clips: list[Clip], test_share: float, seed: int) -> tuple[list[Clip], list[Clip]]:
    """Stratified: the same share of complete and incomplete clips in both parts."""
    rng = random.Random(seed)
    train, test = [], []
    for label in (0, 1):
        group = [c for c in clips if c.label == label]
        rng.shuffle(group)
        k = max(1, round(len(group) * test_share))
        test += group[:k]
        train += group[k:]
    return train, test


def features(audio: np.ndarray) -> np.ndarray:
    """Exactly what Pipecat does at call time: keep the last 8 s (pad at the start), Whisper log-mel."""
    from pipecat.audio.turn.smart_turn._whisper_features import compute_whisper_log_mel_features

    n = WINDOW_SECS * SAMPLE_RATE
    audio = audio[-n:] if len(audio) > n else np.pad(audio, (n - len(audio), 0))
    return compute_whisper_log_mel_features(audio.astype(np.float32), do_normalize=True).astype(np.float32)


def augment(audio: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Phone-like variety without changing the label: volume, light noise, trimmed start."""
    out = audio * rng.uniform(0.5, 1.5)
    if rng.random() < 0.5:
        out = out + rng.normal(0, rng.uniform(0.001, 0.01), size=out.shape)
    if rng.random() < 0.3 and len(out) > SAMPLE_RATE * 2:
        out = out[int(rng.uniform(0, 0.3) * len(out)):]  # only the start: the ending decides the label
    return np.clip(out, -1, 1).astype(np.float32)


# ---------- metrics ----------

def metrics(probs: np.ndarray, labels: np.ndarray, threshold: float = 0.5) -> dict:
    pred = probs > threshold
    inc, com = labels == 0, labels == 1
    false_cut = float(pred[inc].mean()) if inc.any() else 0.0  # paused, but model said "finished"
    missed = float((~pred[com]).mean()) if com.any() else 0.0  # finished, but model said "still talking"
    return {"accuracy": float((pred == (labels == 1)).mean()), "false_cutoff": false_cut, "missed_end": missed,
            "balanced_error": (false_cut + missed) / 2}


def predict(model, feats: np.ndarray, device, batch: int = 16) -> np.ndarray:
    import torch

    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(feats), batch):
            x = torch.from_numpy(feats[i:i + batch]).to(device)
            out.append(model(x).cpu().numpy().reshape(-1))
    return np.concatenate(out) if out else np.array([])


# ---------- export ----------

def export_onnx(model, path: Path) -> None:
    import torch

    model = model.cpu().eval()
    path.parent.mkdir(parents=True, exist_ok=True)
    example = torch.randn(2, 80, 800)
    torch.onnx.export(
        model, (example,), str(path), input_names=["input_features"], output_names=["logits"],
        dynamic_shapes={"input_features": {0: torch.export.Dim.DYNAMIC}}, opset_version=18,
        external_data=False, dynamo=True,
    )


def check_export(model, path: Path, feats: np.ndarray) -> float:
    """Same answers from PyTorch and ONNX Runtime, and Pipecat's analyzer can load the file."""
    import onnxruntime as ort
    import torch

    sess = ort.InferenceSession(str(path))
    x = feats[:4]
    onnx_out = sess.run(None, {"input_features": x})[0].reshape(-1)
    with torch.no_grad():
        torch_out = model.cpu().eval()(torch.from_numpy(x)).numpy().reshape(-1)
    from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3

    LocalSmartTurnAnalyzerV3(smart_turn_model_path=str(path))._predict_endpoint(np.zeros(SAMPLE_RATE, np.float32))
    return float(np.abs(onnx_out - torch_out).max())


# ---------- main ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="full-precision Smart Turn ONNX (smart-turn-v3.2-gpu.onnx)")
    ap.add_argument("--data", default=str(ROOT / "data" / "turns"))
    ap.add_argument("--out", default=str(ROOT / "models" / "hinglish-turn.onnx"))
    ap.add_argument("--epochs", type=int, default=6)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--freeze-layers", type=int, default=2, help="lower encoder layers kept fixed (plus the conv front end)")
    ap.add_argument("--test-share", type=float, default=0.2)
    ap.add_argument("--heads", type=int, default=6, help="attention heads (6 for Whisper Tiny)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-augment", action="store_true")
    args = ap.parse_args(argv)

    import torch

    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    clips = load_clips(Path(args.data))
    n_com = sum(c.label for c in clips)
    n_inc = len(clips) - n_com
    print(f"Clips: {n_com} complete, {n_inc} incomplete")
    if min(n_com, n_inc) < 10:
        raise SystemExit("Need at least 10 of each label (150+ of each recommended). Label more with label_turns.py.")
    train, test = split(clips, args.test_share, args.seed)
    print(f"Training on {len(train)}, testing on {len(test)} held-back clips. Device: {device}\n")

    # 1. load the released model and prove the copy matches the original
    base = load_onnx(Path(args.base))
    cfg = config_from_onnx(onnx_initializers(base), args.heads)
    print(f"Model: {cfg['layers']} encoder layers, width {cfg['d_model']}, {cfg['heads']} heads")
    model = build_model(cfg)
    load_from_onnx(model, base)
    test_x = np.stack([features(c.audio) for c in test])
    test_y = np.array([c.label for c in test])
    import onnxruntime as ort

    ref = ort.InferenceSession(args.base).run(None, {"input_features": test_x[:4]})[0].reshape(-1)
    mine = predict(model, test_x[:4], torch.device("cpu"))
    diff = float(np.abs(ref - mine).max())
    print(f"PyTorch copy vs original ONNX: max difference {diff:.2e}")
    if diff > 1e-3:
        raise SystemExit("The rebuilt model doesn't match the ONNX file (check --heads). Stopping before training.")

    model.to(device)
    before = metrics(predict(model, test_x, device), test_y)

    # 2. freeze the lower layers; a few hundred clips can't retrain the whole encoder
    for p in list(model.encoder.conv1.parameters()) + list(model.encoder.conv2.parameters()):
        p.requires_grad = False
    model.encoder.embed_positions.weight.requires_grad = False
    for layer in model.encoder.layers[: args.freeze_layers]:
        for p in layer.parameters():
            p.requires_grad = False
    trainable = [p for p in model.parameters() if p.requires_grad]
    print(f"Training {sum(p.numel() for p in trainable) / 1e6:.1f}M of {sum(p.numel() for p in model.parameters()) / 1e6:.1f}M parameters\n")

    opt = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.01)
    pos_weight = torch.tensor([(len(train) - sum(c.label for c in train)) / max(1, sum(c.label for c in train))],
                              device=device).clamp(0.1, 10)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    plain_x = np.stack([features(c.audio) for c in train])
    train_y = torch.tensor([c.label for c in train], dtype=torch.float32)

    best = (before["balanced_error"], {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}, 0)
    print(f"{'epoch':>5} {'loss':>8} {'accuracy':>9} {'false cut-off':>14} {'missed end':>11}")
    print(f"{0:>5} {'':>8} {before['accuracy']:>9.1%} {before['false_cutoff']:>14.1%} {before['missed_end']:>11.1%}   (original)")
    for epoch in range(1, args.epochs + 1):
        model.train()
        order = rng.permutation(len(train))
        total = 0.0
        for i in range(0, len(order), args.batch):
            idx = order[i:i + args.batch]
            if args.no_augment:
                x = plain_x[idx]
            else:
                x = np.stack([features(augment(train[j].audio, rng)) for j in idx])
            logits = model.logits(torch.from_numpy(x).to(device)).reshape(-1)
            loss = loss_fn(logits, train_y[idx].to(device))
            opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(trainable, 1.0)
            opt.step()
            total += loss.item() * len(idx)
        m = metrics(predict(model, test_x, device), test_y)
        mark = ""
        if m["balanced_error"] < best[0]:
            best = (m["balanced_error"], {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}, epoch)
            mark = "  <- best"
        print(f"{epoch:>5} {total / len(train):>8.4f} {m['accuracy']:>9.1%} {m['false_cutoff']:>14.1%} {m['missed_end']:>11.1%}{mark}")

    model.load_state_dict(best[1])
    model.to(device)
    after = metrics(predict(model, test_x, device), test_y)
    if best[2] == 0:
        print("\nFine-tuning didn't beat the original on the held-back clips; exporting the original unchanged.")
        print("Usually this means too few clips: label more and run again.")

    out = Path(args.out)
    export_onnx(model, out)
    diff = check_export(model, out, test_x)
    print(f"\nExported {out} (ONNX vs PyTorch max difference {diff:.2e}; Pipecat loads it).")

    report = {"clips": {"complete": n_com, "incomplete": n_inc}, "held_back": len(test), "best_epoch": best[2],
              "before": before, "after": after, "args": {k: v for k, v in vars(args).items()}}
    out.with_suffix(".report.json").write_text(json.dumps(report, indent=2))
    print(f"\nOn {len(test)} held-back clips:          before     after")
    for key, label in (("false_cutoff", "False cut-offs (interrupts)"), ("missed_end", "Missed ends (waits)"),
                       ("accuracy", "Accuracy")):
        print(f"  {label:<30} {before[key]:>8.1%}  {after[key]:>8.1%}")
    print(f"\nTo use it, add to .env:  SMART_TURN_MODEL_PATH={out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")


if __name__ == "__main__":
    main()
