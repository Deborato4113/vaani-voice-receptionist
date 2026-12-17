"""LoRA fine-tune of a small open model on the receptionist data (QLoRA: fits a free 16 GB GPU).

    python -m finetune.train --data finetune/data --out finetune/out

Needs: pip install -r requirements-finetune.txt   (and a GPU: Colab T4 or Kaggle works)
"""

from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path

DEFAULT_BASE = "Qwen/Qwen2.5-3B-Instruct"


def render(tok, ex: dict) -> dict:
    """Prompt text and completion text, cut so that only the completion is learned."""
    prompt = tok.apply_chat_template(ex["prompt"], tools=ex["tools"], add_generation_prompt=True, tokenize=False)
    full = tok.apply_chat_template(ex["prompt"] + [ex["completion"]], tools=ex["tools"], add_generation_prompt=False, tokenize=False)
    if not full.startswith(prompt):
        raise ValueError("chat template does not extend the prompt; pick a model whose template does")
    return {"prompt": prompt, "completion": full[len(prompt):]}


def read(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="finetune/data")
    ap.add_argument("--out", default="finetune/out")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--epochs", type=float, default=2)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--max-length", type=int, default=4096)
    args = ap.parse_args()

    tok = AutoTokenizer.from_pretrained(args.base)
    train = Dataset.from_list([render(tok, e) for e in read(Path(args.data) / "train.jsonl")])
    val_path = Path(args.data) / "val.jsonl"
    val = Dataset.from_list([render(tok, e) for e in read(val_path)]) if val_path.exists() and val_path.stat().st_size else None
    print(f"{len(train)} training examples, {len(val) if val else 0} validation")

    use_bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    model = AutoModelForCausalLM.from_pretrained(
        args.base,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16 if use_bf16 else torch.float16,
        ),
        device_map={"": 0},
    )

    wanted = dict(
        output_dir=args.out, num_train_epochs=args.epochs, learning_rate=args.lr, lr_scheduler_type="cosine",
        warmup_ratio=0.05, per_device_train_batch_size=2, gradient_accumulation_steps=8, logging_steps=10,
        save_strategy="epoch", report_to="none", bf16=use_bf16, fp16=not use_bf16, gradient_checkpointing=True,
        max_length=args.max_length, max_seq_length=args.max_length,  # the name differs between TRL versions
        completion_only_loss=True,
        eval_strategy="epoch" if val else "no",
    )
    allowed = set(inspect.signature(SFTConfig.__init__).parameters)
    cfg = SFTConfig(**{k: v for k, v in wanted.items() if k in allowed})

    trainer = SFTTrainer(
        model=model, args=cfg, train_dataset=train, eval_dataset=val, processing_class=tok,
        peft_config=LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"),
    )
    trainer.train()
    adapter = Path(args.out) / "adapter"
    trainer.model.save_pretrained(adapter)
    tok.save_pretrained(adapter)
    print(f"Saved the adapter to {adapter}")


if __name__ == "__main__":
    main()
