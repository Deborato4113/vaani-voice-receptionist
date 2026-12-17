"""Run a Hugging Face model (optionally with a LoRA adapter) as the receptionist's brain.

It plugs into the simulator in place of the Groq/Gemini agent, so a fine-tuned model is graded on
exactly the same scenarios and rules as the models it is compared with. Needs torch + transformers
(+ peft for an adapter) and, to be quick, a GPU: use Colab or Kaggle.
"""

from __future__ import annotations

import asyncio
import json
import re
from itertools import count

from finetune.data import with_dict_arguments

TOOL_CALL = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_ids = count(1)


def parse_reply(text: str) -> dict:
    """Split a Qwen-style reply into spoken text and tool calls."""
    calls = []
    for raw in TOOL_CALL.findall(text):
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        name = obj.get("name")
        if not name:
            continue
        args = obj.get("arguments", {})
        calls.append({
            "id": f"call_{next(_ids)}",
            "type": "function",
            "function": {"name": name, "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)},
        })
    spoken = TOOL_CALL.sub("", text).replace("<|im_end|>", "").strip()
    msg: dict = {"role": "assistant", "content": spoken or None}
    if calls:
        msg["tool_calls"] = calls
    return msg


def load_agent(base: str, adapter: str | None = None, max_new_tokens: int = 300):
    """Returns the simulator's ChatFn: async (messages, tools) -> assistant message."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(base)
    model = AutoModelForCausalLM.from_pretrained(base, torch_dtype=torch.float16, device_map="auto")
    if adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, adapter)
    model.eval()

    def generate(messages: list[dict], tools: list[dict] | None) -> dict:
        prompt = tok.apply_chat_template(with_dict_arguments(messages), tools=tools, add_generation_prompt=True, tokenize=False)
        inputs = tok(prompt, return_tensors="pt").to(model.device)
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False, pad_token_id=tok.eos_token_id)
        return parse_reply(tok.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=False))

    async def chat(messages: list[dict], tools: list[dict] | None) -> dict:
        from receptionist.history import tidy

        return await asyncio.to_thread(generate, tidy(messages, 30), tools)

    return chat
