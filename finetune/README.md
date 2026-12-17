# Fine-tune your own receptionist model

Goal: teach a small open model (Qwen2.5-3B-Instruct) to run the booking conversation and call the
tools correctly, then grade it on the same simulator as the Groq models.

This is a comparison and portfolio piece. A 3B model needs a GPU to answer fast, so the live bot
keeps using Groq/Gemini unless you host the model yourself.

## Steps
1. **Collect good calls** (teacher = Groq/Gemini). Each run saves the full conversation:
   `python -m sim.simulate --n 100 --seed 1 --asr-noise 0.03` (new seed each day).
2. **Build the data**: `python -m finetune.make_dataset results/` writes `finetune/data/train.jsonl` and `val.jsonl`.
   Only calls graded as a success are used, and replies with stage directions, "...", or several questions are dropped.
3. **Train** on a free GPU: open `Vaani_finetune.ipynb` in Colab/Kaggle (or `python -m finetune.train`).
4. **Grade**: `python -m finetune.eval_model --base Qwen/Qwen2.5-3B-Instruct --adapter finetune/out/adapter --seed 999`
   Use a seed that was not used for training; run the base model with the same seed to see the gain.

## Honest notes
- Aim for 1,000+ examples (150+ successful calls). Older results saved before this feature have no conversation in them and are skipped.
- The data builder, tool-call parser and trainer's text split are unit-tested. The GPU training and the local-model grading have not been run by me (no GPU or Hugging Face access in my workspace), so expect to fix small version issues in `train.py` on first run.
- Don't claim a number on your resume until `eval_model` shows it on a fresh seed.
