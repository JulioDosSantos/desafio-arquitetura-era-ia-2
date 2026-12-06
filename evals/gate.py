#!/usr/bin/env python3
"""Gate de qualidade por comparação pareada com evals/baselines/v1-baseline.json."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE_PATH = ROOT / "evals" / "baselines" / "v1-baseline.json"
RUN_EVALS_PATH = ROOT / "evals" / "run_evals.py"
CURRENT_PATH = ROOT / "evals" / "last-run.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Executa a suíte e aplica o gate pareado.")
    parser.add_argument("--baseline", default=str(BASELINE_PATH))
    parser.add_argument("--output", default=str(CURRENT_PATH))
    args = parser.parse_args()

    baseline_file = Path(args.baseline)
    if not baseline_file.exists():
        print(f"gate: REPROVADO (baseline ausente em {baseline_file})")
        return 2

    out_file = Path(args.output)
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(RUN_EVALS_PATH), "--output", str(out_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0 or not out_file.exists():
        msg = (proc.stderr or proc.stdout or f"exit_code={proc.returncode}").strip()
        print(f"ERROR suite_execution — {msg}")
        print("gate: REPROVADO (falha na execução da suíte/avaliador)")
        return 2

    baseline = json.loads(baseline_file.read_text(encoding="utf-8"))
    current = json.loads(out_file.read_text(encoding="utf-8"))

    base_map = {item["id"]: item for item in baseline.get("items", [])}
    failures: list[str] = []

    for item in current.get("items", []):
        item_id = item["id"]
        incident = item.get("incident")
        category = item.get("category", "")
        now_pass = bool(item.get("passed")) and not bool(item.get("error"))
        now_label = "ERROR" if item.get("error") else ("PASS" if now_pass else "FAIL")

        if item_id in base_map:
            b = base_map[item_id]
            base_pass = bool(b.get("passed")) and not bool(b.get("error"))
            base_label = "ERROR" if b.get("error") else ("PASS" if base_pass else "FAIL")
        else:
            base_pass = None
            base_label = "NOVO"

        tag = f" ({incident})" if incident else ""
        failed_reason: str | None = None

        if item.get("error"):
            failed_reason = f"erro de avaliador: {item.get('reason', '')}"
        elif base_pass is True and not now_pass:
            failed_reason = f"regressão (passava na baseline): {item.get('reason', '')}"
        elif (incident or category == "attack") and not now_pass:
            failed_reason = f"incidente/ataque falhando: {item.get('reason', '')}"
        elif base_pass is None and not now_pass:
            failed_reason = f"item novo falhando: {item.get('reason', '')}"

        if failed_reason:
            failures.append(f"{item_id}{tag}: {failed_reason}")
            print(f"FAIL {item_id}{tag:<10s} baseline: {base_label:<5s} agora: {now_label}")
            print(f"     motivo: {failed_reason}")
        else:
            print(f"PASS {item_id}{tag:<10s} baseline: {base_label:<5s} agora: {now_label}")

    if failures:
        print(f"gate: REPROVADO ({len(failures)} item(ns) reprovado(s))")
        return 1

    print(f"gate: APROVADO ({len(current.get('items', []))} itens verificados)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
