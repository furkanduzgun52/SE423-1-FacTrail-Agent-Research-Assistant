"""CLI entry point. Example: python main.py "How does RAG work?"""
from __future__ import annotations

import argparse
import json

from agents import research
from storage import save_run


def main() -> None:
    parser = argparse.ArgumentParser(description="FacTrail evidence-first research assistant")
    parser.add_argument("question", nargs="+", help="Research question")
    args = parser.parse_args()
    question = " ".join(args.question)
    result = research(question, log=print)
    path = save_run(result)
    print("\n" + "=" * 72 + "\n" + result["report"])
    print("\nMechanical audit:", json.dumps(result["validation"], ensure_ascii=False, indent=2))
    print(f"\nSaved run: {path}")


if __name__ == "__main__":
    main()
