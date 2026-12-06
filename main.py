"""Usage: python main.py "your research question" """
import json
import sys

from agents import research

if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "What are the main approaches to evaluating LLM agents?"
    res = research(q, log=print)
    print("\n" + "=" * 70 + "\n" + res["report"])
    print("\nValidation:", json.dumps(res["validation"]))
    with open("last_run.json", "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
