"""Check which language model answers, and whether the fallback works.

python -m app.ai.check_llm            # the full chain: Claude, then the fallback
python -m app.ai.check_llm --only ollama
docker compose exec api python -m app.ai.check_llm
"""

import argparse
import sys

from pydantic import BaseModel

from app.ai.llm_service import PROVIDERS, LLMError, LLMService, build_llm_service, describe
from app.core.config import get_settings


class Ping(BaseModel):
    status: str
    summary: str


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=sorted(PROVIDERS), help="test one provider by itself")
    arguments = parser.parse_args()

    settings = get_settings()
    service = (
        LLMService([PROVIDERS[arguments.only](settings)]) if arguments.only else build_llm_service()
    )
    chain = " -> ".join(f"{p.name}:{p.model}" for p in service.providers)
    print(f"Provider chain: {chain}")

    try:
        result = service.generate(
            system="You check that a construction scheduling assistant is online.",
            prompt=(
                'Reply with status "ok" and a one-sentence summary of why approving a shop '
                "drawing late can delay equipment delivery."
            ),
            output_type=Ping,
        )
    except LLMError as exc:
        print(f"FAILED: {exc}")
        return 1

    print(describe(result))
    print(f"Answer: {result.output.summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
