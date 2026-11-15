import asyncio
import asyncio.subprocess
import os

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
    bestmove_prefix, first_uci_move = (await read_line(process.stdout)).split()
    assert bestmove_prefix == "bestmove"

    # checks move validity
    position.push_uci(first_uci_move)

    # make our move
    position.push_uci("g8f6")

    await write_line(process.stdin, f"position startpos moves {first_uci_move} g8f6")
    await write_line(process.stdin, "go")
    _, second_uci_move = (await read_line(process.stdout)).split()
    # checks move validity
    position.push_uci(second_uci_move)

    # check that we exit cleanly without garbage in stdout/stderr
    await write_line(process.stdin, "quit")
    stdout_data, stderr_data = await process.communicate()
    assert not stdout_data
    assert not stderr_data
    assert process.returncode == 0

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
