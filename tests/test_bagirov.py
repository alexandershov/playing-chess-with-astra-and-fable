import asyncio
import asyncio.subprocess
import json
import os
from pathlib import Path

import chess


async def test_playing_and_post_game_analysis():
    """
    Integration test: start a process for real and play a couple of moves with it via UCI interface.
    """
    process = await asyncio.create_subprocess_exec(
        "uv",
        "run", "bagirov", "--save-llm-interactions-to", "llm-interactions/test_interaction.json",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE)
    assert process.stdin is not None
    assert process.stdout is not None

    # check handling of `uci` command
    await write_line(process.stdin, "uci")
    assert (await read_line(process.stdout)) == "id name bagirov"
    assert (await read_line(process.stdout)) == "option name model type string default openai/gpt-6-luna"
    assert (await read_line(process.stdout)) == "option name reasoning_effort type string default low"
    assert (await read_line(process.stdout)) == "uciok"

    # check handling of `isready` command
    await write_line(process.stdin, "isready")
    assert (await read_line(process.stdout)) == "readyok"

    # used to check that LLM returns valid moves
    position = chess.Board()

    # play a couple of moves
    await write_line(process.stdin, "ucinewgame")
    await write_line(process.stdin, "position startpos moves")
    await write_line(process.stdin, "go")
    # read to temporary variable, so pytest --showlocals will show its value in case of error
    first_bestmove_line = (await read_line(process.stdout)).split()
    bestmove_prefix, first_uci_move = first_bestmove_line
    assert bestmove_prefix == "bestmove"

    # checks move validity
    position.push_uci(first_uci_move)

    # make our move
    position.push_uci("g8f6")

    await write_line(process.stdin, f"position startpos moves {first_uci_move} g8f6")
    await write_line(process.stdin, "go")
    # read to temporary variable, so pytest --showlocals will show its value in case of error
    second_bestmove_line = (await read_line(process.stdout)).split()
    _, second_uci_move = second_bestmove_line
    # checks move validity
    position.push_uci(second_uci_move)

    # check that we exit cleanly without garbage in stdout/stderr
    await write_line(process.stdin, "quit")
    stdout_data, stderr_data = await process.communicate()
    assert not stdout_data
    assert not stderr_data
    assert process.returncode == 0

    # check llm-interactions file
    llm_interaction = json.loads(Path("llm-interactions/test_interaction.json").read_text())
    assert llm_interaction["model"] == "openai/gpt-6-luna"
    assert llm_interaction["reasoning_effort"] == "low"

    conversation = llm_interaction["conversation"]
    # conversation should start with the system message
    assert conversation[0]["role"] == "system"
    # it doesn't matter what's the content of the system message is
    assert isinstance(conversation[0]["content"], str)

    # check the rest of the conversation
    position_after_engine_first_move = chess.Board()
    position_after_engine_first_move.push_uci(first_uci_move)

    position_after_our_first_reply = position_after_engine_first_move.copy()
    position_after_our_first_reply.push_uci("g8f6")

    assert conversation[1:] == [
        # initial position - we can hardcode it - it's not dynamic
        {
            "content": "your move, position FEN is rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "role": "user",
        },
        {
            "content": first_uci_move,
            "role": "assistant",
        },
        # position after engine first move, fen is dynamic - it depends on the engine first move
        {
            "content": f"position FEN is {position_after_engine_first_move.fen()}, I've played the move g8f6",
            "role": "user",
        },
        # position after our first reply, fen is dynamic - it depends on the engine first move
        {
            "content": f"your move, position FEN is {position_after_our_first_reply.fen()}",
            "role": "user",
        },
        {
            "content": second_uci_move,
            "role": "assistant",
        }
    ]

    # now test that post-game analysis works
    analysis_process = await asyncio.create_subprocess_exec(
        "uv",
        "run", "bagirov-analyze", "--", "llm-interactions/test_interaction.json",
        stdout=asyncio.subprocess.PIPE)
    analysis_stdout_data, _ = await analysis_process.communicate()
    assert analysis_stdout_data
    assert analysis_process.returncode == 0


async def read_line(reader: asyncio.StreamReader) -> str:
    """Read one line, returned line doesn't contain line separator"""
    line = await reader.readuntil(os.linesep.encode("utf-8"))
    return line.decode("utf-8").removesuffix(os.linesep)


async def write_line(writer: asyncio.StreamWriter, line: str) -> None:
    """
    Write a line to writer. Line should not contain line separator, it will be added automatically.
    """
    writer.write(f"{line}{os.linesep}".encode("utf-8"))
    await writer.drain()
