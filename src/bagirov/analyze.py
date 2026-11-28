"""
Do a post-game analysis.
Accepts a path to the LLM interactions saved with `bagirov --save-llm-interactions-to /path/to/some.json`
"""

import argparse
import asyncio
import json
from pathlib import Path

# noinspection package-requirements
# https://youtrack.jetbrains.com/issue/PY-84753/Importing-ldap-suggests-installing-pyldap-even-when-python-ldap-is-installed
import litellm


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser()
    parser.add_argument("llm_interactions_path", type=Path)
    return parser.parse_args()


async def amain():
    """
    Analyze game with LLM.
    Uses model and reasoning effort specified in the LLM interactions file.
    """
    args = parse_args()
    llm_interactions = json.loads(args.llm_interactions_path.read_text())
    messages = [
        *llm_interactions["conversation"],
        {
            "role": "user",
            "content": "now analyze the game (without external tools), point out your and my mistakes"
        }]
    # remove system instructions, so LLM will respond with analysis instead of UCI move.
    messages.pop(0)
    response = await litellm.acompletion(
        model=llm_interactions["model"],
        reasoning_effort=llm_interactions["reasoning_effort"],
        messages=messages,
    )
    # noinspection unresolved-references
    analysis = response.choices[0].message.content
    print(analysis)


def main():
    """We need sync wrapper over amain so we can specify it in `project.scripts` in pyproject.toml"""
    asyncio.run(amain())


if __name__ == '__main__':
    main()
