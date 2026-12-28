"""Does the real model sort made-up reports sensibly?

`uv run python -m evaluation.triage [cases.json]` (needs GEMINI_API_KEY). A busy model is waited
out. The harder set is `evaluation/hard_triage.json`.
"""

import asyncio
import json
import sys
from pathlib import Path

from app.adapters.drafter import GeminiDrafter
from app.config import get_settings
from app.domain import triage
from app.domain.errors import ProviderBusy

ATTEMPTS = 10
WAIT = 20  # seconds


async def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("triage_cases.json")
    cases = json.loads(path.read_text("utf-8"))
    cfg = get_settings()
    print("model:", cfg.gemini_draft_model)
    model = GeminiDrafter(cfg.gemini_api_key, model=cfg.gemini_draft_model)
    right = {"department": 0, "urgency": 0, "routine": 0}
    asked = 0
    for case in cases:
        reply: object = None
        for _ in range(ATTEMPTS):
            try:
                reply = await model.generate(
                    triage.CLASSIFY_INSTRUCTIONS,
                    triage.request_text(case["text"]),
                    triage.SCHEMA,
                )
                break
            except ProviderBusy:
                await asyncio.sleep(WAIT)
        found = triage.accept(reply)
        if found is None:
            print(f"no usable reply  {case['text']}", flush=True)
            continue
        asked += 1
        right["department"] += found.department == case["department"]
        right["urgency"] += found.urgency.value in case["urgency"]
        right["routine"] += found.routine is case["routine"]
        print(
            f"{found.department:11} {found.urgency.value:8} routine={found.routine!s:5} "
            f"{case['text']}",
            flush=True,
        )
    print(f"\n{asked}/{len(cases)} answered; of those, as expected: {right}")


if __name__ == "__main__":
    asyncio.run(main())
