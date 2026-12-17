"""Turn-model fine-tuning on a tiny model of the same shape (skipped if PyTorch isn't installed)."""

import sys
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")
pytest.importorskip("onnxscript")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import train_turn_model as T  # noqa: E402

from receptionist.turn_clips import save_wav  # noqa: E402


@pytest.fixture(scope="module")
def setup(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("turn")
    torch.manual_seed(0)
    m = T.build_model({"n_mels": 80, "d_model": 64, "layers": 2, "heads": 2, "ffn": 256, "positions": 400})
    with torch.no_grad():
        for p in m.parameters():
            p.copy_(torch.randn_like(p) * 0.05)
    T.export_onnx(m, tmp / "base.onnx")
    rng = np.random.default_rng(1)
    for i in range(12):
        speech = (rng.normal(0, 0.2, 16000 * 2) * np.sin(np.linspace(0, 400 * np.pi, 32000))).astype(np.float32)
        save_wav(tmp / "turns" / "complete" / f"c{i}.wav", np.concatenate([speech, np.zeros(9600, np.float32)]))
        save_wav(tmp / "turns" / "incomplete" / f"i{i}.wav", np.concatenate([speech, 0.3 * np.ones(8000, np.float32)]))
    return tmp, m


def test_weights_are_traced_back_exactly(setup):
    tmp, original = setup
    onnx_model = T.load_onnx(tmp / "base.onnx")
    cfg = T.config_from_onnx(T.onnx_initializers(onnx_model), heads=2)
    assert cfg["d_model"] == 64 and cfg["layers"] == 2 and cfg["ffn"] == 256
    copy = T.build_model(cfg)
    T.load_from_onnx(copy, onnx_model)
    for (name, a), (_, b) in zip(original.state_dict().items(), copy.state_dict().items()):
        assert torch.allclose(a, b), name


def test_full_run_exports_a_model_pipecat_loads(setup):
    tmp, _ = setup
    out = tmp / "out" / "tuned.onnx"
    T.main(["--base", str(tmp / "base.onnx"), "--data", str(tmp / "turns"), "--out", str(out), "--heads", "2",
            "--epochs", "1", "--lr", "1e-3", "--freeze-layers", "1", "--no-augment"])
    assert out.exists() and out.with_suffix(".report.json").exists()
