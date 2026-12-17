"""Fine-tuning data: only clean, successful calls become training examples."""

import json

from finetune.data import build, examples_from_call, good_reply, with_dict_arguments
from finetune.hf_agent import parse_reply
from finetune.train import render


def tool_call(i, name, args):
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def make_call(outcome="success", sid="001-exact"):
    return {"sid": sid, "outcome": outcome, "messages": [
        {"role": "system", "content": "You are Priya."},
        {"role": "assistant", "content": "Namaste! Sunrise Dental Clinic."},
        {"role": "user", "content": "kal cleaning chahiye"},
        tool_call("c1", "check_availability", {"service": "cleaning", "date": "kal"}),
        {"role": "tool", "tool_call_id": "c1", "content": '{"ok": true, "free_times": ["10 AM"]}'},
        {"role": "assistant", "content": "Kal 10 AM free hai. Chalega?"},
        {"role": "user", "content": "haan"},
        {"role": "assistant", "content": "Aapka naam?"},
    ]}


def test_one_example_per_assistant_turn_after_the_greeting():
    exs = examples_from_call(make_call())
    assert len(exs) == 3  # the tool call, the offer, the name question
    first = exs[0]
    assert first["prompt"][-1]["role"] == "user" and first["completion"]["tool_calls"][0]["function"]["name"] == "check_availability"
    assert first["tools"] and first["tools"][0]["type"] == "function"


def test_tool_arguments_become_dicts_and_ids_are_dropped():
    ex = examples_from_call(make_call())[1]
    call = [m for m in ex["prompt"] if m.get("tool_calls")][0]["tool_calls"][0]
    assert call["function"]["arguments"] == {"service": "cleaning", "date": "kal"}
    assert all("tool_call_id" not in m for m in ex["prompt"])


def test_only_successful_calls_are_used():
    assert examples_from_call(make_call("failed")) == [] and examples_from_call(make_call("wrong_booking")) == []


def test_replies_that_break_the_voice_rules_are_dropped():
    assert good_reply({"role": "assistant", "content": "Kal 10 AM free hai. Chalega?"})
    assert not good_reply({"role": "assistant", "content": "Okay... one moment"})
    assert not good_reply({"role": "assistant", "content": "(waiting) Which day?"})
    assert not good_reply({"role": "assistant", "content": "Which day? And your name?"})
    assert not good_reply({"role": "assistant", "content": "x" * 400})
    assert not good_reply({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": ""}}]})


def test_build_splits_and_dedupes(tmp_path):
    f = tmp_path / "calls.jsonl"
    calls = [make_call(sid=f"{i:03d}-exact") for i in range(40)] + [make_call("failed", "x")]
    f.write_text("\n".join(json.dumps(c) for c in calls), encoding="utf-8")
    train, val, stats = build([tmp_path], val_frac=0.25)
    assert stats["calls_read"] == 41 and stats["calls_used"] == 40
    assert len(train) + len(val) == 3  # all 40 calls are identical, so duplicates collapse
    train2, val2, _ = build([tmp_path], val_frac=0.25)
    assert (len(train), len(val)) == (len(train2), len(val2))  # the split is stable


class StubTokenizer:
    """Mimics Qwen's chat template: every message is <|im_start|>role\ncontent<|im_end|>."""

    def apply_chat_template(self, messages, tools=None, add_generation_prompt=False, tokenize=False):
        text = "".join(f"<|im_start|>{m['role']}\n{m.get('content') or ''}<|im_end|>\n" for m in messages)
        return text + ("<|im_start|>assistant\n" if add_generation_prompt else "")


def test_render_learns_only_the_completion():
    ex = examples_from_call(make_call())[1]  # the offer "Kal 10 AM free hai. Chalega?"
    out = render(StubTokenizer(), ex)
    assert out["prompt"].endswith("<|im_start|>assistant\n")
    assert out["completion"] == "Kal 10 AM free hai. Chalega?<|im_end|>\n"


def test_parse_reply_reads_qwen_tool_calls_and_text():
    msg = parse_reply('Ek second.<tool_call>\n{"name": "check_availability", "arguments": {"service": "cleaning", "date": "kal"}}\n</tool_call><|im_end|>')
    assert msg["content"] == "Ek second."
    fn = msg["tool_calls"][0]["function"]
    assert fn["name"] == "check_availability" and json.loads(fn["arguments"]) == {"service": "cleaning", "date": "kal"}
    plain = parse_reply("Aapka naam?<|im_end|>")
    assert plain == {"role": "assistant", "content": "Aapka naam?"}
    assert "tool_calls" not in parse_reply('<tool_call>{broken</tool_call>')


def test_with_dict_arguments_handles_bad_json():
    out = with_dict_arguments([{"role": "assistant", "tool_calls": [{"id": "1", "function": {"name": "t", "arguments": "{oops"}}]}])
    assert out[0]["tool_calls"][0]["function"]["arguments"] == {}
