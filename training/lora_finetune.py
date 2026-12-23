"""Trains a small add-on (LoRA) for the open model on exported examples. Needs a GPU.

The part of the model that looks at pictures stays as it is: vLLM only supports add-ons for that
part as an experiment. The loss counts the answer only, not the question.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

BASE = "Qwen/Qwen3-VL-8B-Instruct"
# These names only exist in the part that handles language.
_LANGUAGE_LAYERS = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]


def split(examples: list[dict[str, Any]], every: int = 12) -> tuple[list[Any], list[Any]]:
    """Every twelfth task is kept to watch the training, whole tasks and not single steps."""
    tasks = sorted({example["task"] for example in examples})
    watched = set(tasks[every - 1 :: every])
    train = [example for example in examples if example["task"] not in watched]
    return train, [example for example in examples if example["task"] in watched]


def read_examples(path: Path) -> list[dict[str, Any]]:
    """Pictures get their full path, so the training can be started from anywhere."""
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        example = json.loads(line)
        example["images"] = [str((path.parent / name).resolve()) for name in example["images"]]
        found.append(example)
    return found


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="train.jsonl from export_trajectories")
    parser.add_argument("out", type=Path, help="folder for the add-on")
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--epochs", type=float, default=2)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--batch", type=int, default=1)
    parser.add_argument("--collect", type=int, default=8, help="batches per update")
    parser.add_argument("--max-steps", type=int, default=-1, help="stop early, for a trial")
    parser.add_argument("--full-precision", action="store_true", help="no 4-bit (over 24 GB)")
    parser.add_argument("--cpu", action="store_true", help="only to try the script on a tiny model")
    parser.add_argument("--log-to", default="mlflow", choices=["mlflow", "none"])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    # Only installed on the GPU computer, see requirements.txt.
    import torch
    from datasets import Dataset, Image, List
    from peft import LoraConfig
    from transformers import BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    if not args.cpu and not torch.cuda.is_available():
        raise SystemExit("no GPU found")

    def table(examples: list[dict[str, Any]]) -> Any:
        columns = [{k: e[k] for k in ("prompt", "completion", "images")} for e in examples]
        return Dataset.from_list(columns).cast_column("images", List(Image()))

    train, watched = split(read_examples(args.data))
    print(f"{len(train)} examples to learn from, {len(watched)} to watch the training")
    load: dict[str, Any] = {"dtype": torch.float32 if args.cpu else torch.bfloat16}
    if not (args.full_precision or args.cpu):
        load["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16,
            bnb_4bit_use_double_quant=True,
        )
    config = SFTConfig(
        output_dir=str(args.out),
        num_train_epochs=args.epochs,
        max_steps=args.max_steps,
        learning_rate=args.learning_rate,
        per_device_train_batch_size=args.batch,
        per_device_eval_batch_size=args.batch,
        gradient_accumulation_steps=args.collect,
        activation_checkpointing=True,
        max_length=None,  # cutting an example could cut the picture in half
        eval_strategy="epoch" if watched else "no",
        save_strategy="epoch",
        save_total_limit=2,
        logging_steps=5,
        bf16=not args.cpu,
        use_cpu=args.cpu,
        report_to=args.log_to,
        model_init_kwargs=load,
        seed=0,
    )
    trainer = SFTTrainer(
        model=args.base,
        args=config,
        train_dataset=table(train),
        eval_dataset=table(watched) if watched else None,
        peft_config=LoraConfig(
            r=args.rank,
            lora_alpha=2 * args.rank,
            lora_dropout=0.05,
            target_modules=_LANGUAGE_LAYERS,
            task_type="CAUSAL_LM",
        ),
    )
    trainer.train()
    trainer.save_model(str(args.out))
    about = {
        "base": args.base,
        "examples": len(train),
        "watched": len(watched),
        "teachers": sorted({example["teacher"] for example in train}),
        "websites": sorted({example["portal"] for example in train}),
        "rank": args.rank,
        "epochs": args.epochs,
        "learning_rate": args.learning_rate,
        "log": trainer.state.log_history,
    }
    (args.out / "training.json").write_text(json.dumps(about, indent=2), encoding="utf-8")
    print(f"saved in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
