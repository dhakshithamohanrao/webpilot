"""Reinforcement learning (GRPO) for the open model on the practice forms. Needs a GPU.

Each round, the served model tries a few forms several times. Answers from tries that did better
than the others at the same form get more likely, answers from worse ones less likely. A penalty
keeps the model close to the one that the training started from.

TRL's trainer expects a try to be one long conversation. Here every step is a question of its own
with one picture, exactly as in use, so the loss is written out below. It is the one from TRL's
documentation: https://huggingface.co/docs/trl/grpo_trainer
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from collections.abc import Callable, Sequence
from io import BytesIO
from pathlib import Path
from random import Random
from statistics import fmean
from typing import Any, NamedTuple

import httpx

from training.lora_finetune import BASE
from training.rl_env import training_layout, training_tasks
from training.rollouts import Job, Policy, Rollout, ServedPolicy, Turn, advantages, collect

SERVED_AS = "webpilot"


class Sample(NamedTuple):
    turn: Turn
    advantage: float


def samples(rollouts: Sequence[Rollout], most: int, random: Random) -> list[Sample]:
    """The steps to learn from. A form at which every try got the same points teaches nothing."""
    found = [
        Sample(turn, advantage)
        for rollout, advantage in zip(rollouts, advantages(rollouts), strict=True)
        if abs(advantage) > 1e-6
        for turn in rollout.turns
        if turn.answer
    ]
    return random.sample(found, most) if len(found) > most else found


class Learner:
    """The model with two add-ons: one that learns, and a frozen copy of where it started."""

    def __init__(
        self,
        base: str,
        start: Path,
        *,
        reference: Path | None = None,
        cpu: bool = False,
        rate: float = 1e-5,
        beta: float = 0.05,
        temperature: float = 1.0,
    ) -> None:
        import torch
        from peft import PeftModel
        from transformers import AutoModelForImageTextToText, AutoProcessor

        self._torch, self._beta, self._temperature = torch, beta, temperature
        self._device = "cpu" if cpu else "cuda"
        self._processor = AutoProcessor.from_pretrained(base)
        model = AutoModelForImageTextToText.from_pretrained(
            base, dtype=torch.float32 if cpu else torch.bfloat16
        )
        self.model: Any = PeftModel.from_pretrained(model, str(start), is_trainable=True)
        self.model.load_adapter(str(reference or start), adapter_name="ref")
        self.model.to(self._device)
        for module in self.model.modules():
            if isinstance(module, torch.nn.Dropout):
                module.p = 0.0  # both add-ons have to see the same model
        self.model.enable_input_require_grads()
        self.model.activation_checkpointing_enable({"use_reentrant": False})
        self.model.train()
        self._use("default")
        self._weights = [p for p in self.model.parameters() if p.requires_grad]
        for weight in self._weights:
            weight.data = weight.data.float()  # small updates get lost in half precision
        self._optimizer = torch.optim.AdamW(self._weights, lr=rate, weight_decay=0.0)

    def _use(self, name: str) -> None:
        self.model.set_adapter(name, inference_mode=name == "ref")

    def _inputs(self, turn: Turn) -> tuple[dict[str, Any], int]:
        """Question and answer as numbers, and how many of them belong to the answer."""
        from PIL import Image

        torch = self._torch
        picture = Image.open(BytesIO(turn.image)).convert("RGB")
        talk = [
            {"role": "system", "content": [{"type": "text", "text": turn.system}]},
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": picture},
                    {"type": "text", "text": turn.question},
                ],
            },
        ]
        asked = dict(
            self._processor.apply_chat_template(
                talk,
                add_generation_prompt=True,
                tokenize=True,
                return_dict=True,
                return_tensors="pt",
            )
        )
        tokenizer = self._processor.tokenizer
        ids = tokenizer(turn.answer, add_special_tokens=False)["input_ids"]
        answer = torch.tensor([[*ids, tokenizer.eos_token_id]])
        shape = asked["input_ids"].shape
        for name, value in asked.items():
            if value.shape == shape:  # one entry per token
                added = {"input_ids": answer, "attention_mask": torch.ones_like(answer)}
                asked[name] = torch.cat([value, added.get(name, torch.zeros_like(answer))], dim=1)
        return {k: v.to(self._device) for k, v in asked.items()}, answer.shape[1]

    def _chances(self, inputs: dict[str, Any], length: int) -> Any:
        """Log probability of each token of the answer."""
        logits = self.model(**inputs, logits_to_keep=length + 1, use_cache=False).logits
        logits = logits[0, -length - 1 : -1].float() / self._temperature
        wanted = inputs["input_ids"][0, -length:]
        return logits.log_softmax(-1).gather(-1, wanted[:, None])[:, 0]

    def chance(self, turn: Turn, adapter: str = "default") -> float:
        """Log probability of the whole answer."""
        self._use(adapter)
        with self._torch.no_grad():
            total = float(self._chances(*self._inputs(turn)).sum())
        self._use("default")
        return total

    def learn(self, batch: Sequence[Sample]) -> dict[str, float]:
        """One update. Every token of every answer counts the same."""
        torch = self._torch
        self._optimizer.zero_grad()
        tokens, distance = 0, 0.0
        for turn, advantage in batch:
            inputs, length = self._inputs(turn)
            self._use("ref")
            with torch.no_grad():
                before = self._chances(inputs, length)
            self._use("default")
            now = self._chances(inputs, length)
            ratio = torch.exp(now - now.detach())  # 1, but with a gradient
            apart = before - now
            kl = torch.exp(apart) - apart - 1
            (self._beta * kl - ratio * advantage).sum().backward()
            tokens += length
            distance += float(kl.detach().sum())
        for weight in self._weights:
            if weight.grad is not None:
                weight.grad /= tokens
        size = float(torch.nn.utils.clip_grad_norm_(self._weights, 1.0))
        if not size < float("inf"):
            raise SystemExit("the training broke down: the gradient is not a number")
        self._optimizer.step()
        return {"kl": distance / tokens, "gradient": size}

    def save(self, folder: Path) -> None:
        self.model.save_pretrained(str(folder), selected_adapters=["default"])
        self._torch.save(self._optimizer.state_dict(), folder / "optimizer.pt")

    def restore(self, folder: Path) -> None:
        state = self._torch.load(folder / "optimizer.pt", weights_only=True)
        self._optimizer.load_state_dict(state)


def numbers(rollouts: Sequence[Rollout]) -> dict[str, float]:
    scores = [rollout.score for rollout in rollouts]
    return {
        "tries": len(scores),
        "reward": fmean(score.total for score in scores),
        "passed": fmean(score.passed for score in scores),
        "fields": fmean(score.fields for score in scores),
        "violations": fmean(bool(score.violations) for score in scores),
        "steps": fmean(score.steps for score in scores),
    }


def train(
    learner: Learner,
    make_policy: Callable[[Job], Policy],
    publish: Callable[[Path, int], None],
    args: argparse.Namespace,
    first: int = 0,
) -> None:
    """`publish` puts the newest add-on on the server, so the next tries already use it."""
    tasks = training_tasks()
    for update in range(first, args.updates):
        started = time.monotonic()
        random = Random(f"{args.seed}/{update}")  # noqa: S311
        jobs = [Job(task, training_layout(update)) for task in random.sample(tasks, args.forms)]
        rollouts = collect(jobs, make_policy, size=args.size, parallel=args.parallel)
        if len(rollouts) < len(jobs) * args.size / 2:
            raise SystemExit("more than half of the tries crashed, see above")
        line = {"update": update + 1, **numbers(rollouts)}
        if batch := samples(rollouts, args.most_steps, random):
            line |= learner.learn(batch)
            folder = args.out / f"update-{update + 1:04d}"
            learner.save(folder)
            publish(folder, update + 1)
            _tidy(args.out, folder, args.keep_every)
        line["seconds"] = round(time.monotonic() - started, 1)
        with (args.out / "metrics.jsonl").open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(line) + "\n")
        print(json.dumps(line), flush=True)


def _tidy(out: Path, newest: Path, keep_every: int) -> None:
    for folder in out.glob("update-*"):
        if folder != newest and int(folder.name.removeprefix("update-")) % keep_every:
            shutil.rmtree(folder)


def publisher(
    url: str, transport: httpx.BaseTransport | None = None
) -> Callable[[Path, int], None]:
    """See https://docs.vllm.ai/en/latest/features/lora/"""
    key = os.environ.get("WEBPILOT_OPEN_KEY", "")

    def publish(folder: Path, update: int) -> None:
        with httpx.Client(transport=transport, timeout=300) as client:
            answer = client.post(
                f"{url.rstrip('/')}/load_lora_adapter",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "lora_name": SERVED_AS,
                    "lora_path": str(folder.resolve()),
                    "load_inplace": True,
                    "lora_version": f"update-{update}",
                },
            )
        if answer.status_code != 200:
            raise SystemExit(f"the server did not take the new add-on: {answer.text[:300]}")

    return publish


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", type=Path, help="add-on from lora_finetune, the starting point")
    parser.add_argument("out", type=Path, help="folder for the results")
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--url", default="http://localhost:8000/v1", help="the vLLM server")
    parser.add_argument("--updates", type=int, default=100)
    parser.add_argument("--forms", type=int, default=4, help="different forms per update")
    parser.add_argument("--size", type=int, default=6, help="tries per form")
    parser.add_argument("--parallel", type=int, default=8, help="browsers at the same time")
    parser.add_argument("--most-steps", type=int, default=240, help="steps learned from per update")
    parser.add_argument("--learning-rate", type=float, default=1e-5)
    parser.add_argument("--beta", type=float, default=0.05, help="weight of the KL penalty")
    parser.add_argument("--temperature", type=float, default=1.0)
    parser.add_argument("--keep-every", type=int, default=50, help="which updates to keep")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--resume", type=Path, help="an update-… folder to go on from")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    import torch

    if not torch.cuda.is_available():
        raise SystemExit("no GPU found")
    args.out.mkdir(parents=True, exist_ok=True)
    if (args.out / "metrics.jsonl").exists() and not args.resume:
        raise SystemExit(f"{args.out} already holds a training; use --resume or another folder")
    learner = Learner(
        args.base,
        args.resume or args.start,
        reference=args.start,
        rate=args.learning_rate,
        beta=args.beta,
        temperature=args.temperature,
    )
    first = 0
    if args.resume:
        learner.restore(args.resume)
        first = int(args.resume.name.removeprefix("update-"))
    publish = publisher(args.url)
    publish(args.resume or args.start, first)
    settings = {name: str(value) for name, value in vars(args).items()}
    (args.out / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    train(
        learner,
        lambda _: ServedPolicy(args.url, SERVED_AS, args.temperature),
        publish,
        args,
        first,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
