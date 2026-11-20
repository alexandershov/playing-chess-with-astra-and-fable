#!/usr/bin/env -S uv run

import argparse
import asyncio
import dataclasses
import enum
import json
import logging
import os
import sys
import textwrap
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, AsyncGenerator, cast, TypedDict, Literal

import chess

# goddamn litellm makes an HTTP request at import time by default
# LITELLM_LOCAL_MODEL_COST_MAP makes it stop doing it
# https://docs.litellm.ai/docs/proxy/custom_model_cost_map#option-2-serve-your-own-cost-map
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

# noinspection package-requirements
# https://youtrack.jetbrains.com/issue/PY-84753/Importing-ldap-suggests-installing-pyldap-even-when-python-ldap-is-installed
import litellm

DEFAULT_MODEL = 'openai/gpt-6-luna'
DEFAULT_REASONING_EFFORT = 'low'

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTIONS: Message = {
    "role": "system",
    "content": textwrap.dedent(
        """\
        You will play a game of chess with the user.
        You will be asked to find the best move in the specific positions.
        Return the move in UCI format (like e2e4). 
        Don't return anything else except for the best move, your output will be fed 
        directly into UCI-compatible GUI.
        Don't call any external tools, find the best move by yourself""")
}


class State(enum.StrEnum):
    """
    State in our FSM.

    See `process_queue` for the transition rules.
    """

    # initial state
    STARTED = enum.auto()

    # we're mostly in the PLAYING state between UCI commands `uci` (inclusive) and `quit` (exclusive)
    # 'mostly' because after receiving `go` command we transition into THINKING state
    PLAYING = enum.auto()

    # LLM is thinking
    THINKING = enum.auto()

    # we got quit command
    QUIT = enum.auto()


class Message(TypedDict):
    """Represents a message in LLM conversation"""
    role: str  # e.g system/user/assistant
    content: str


@dataclass(frozen=True)
class Context:
    """
    Represents current context of our engine.

    `position` is set by UCI command `position` and reset by `ucinewgame`.
    `version` starts with 1 and is incremented when Context meaningfully changes.
    UCI commands `setoption`, `isready` and `go` are the only commands that don't increment version.
    """
    state: State
    position: chess.Board | None
    conversation: tuple[Message, ...]
    model: str
    reasoning_effort: str
    version: int
    # LLM interactions are saved to this path after every successful LLM response
    # we save conversation, model, and reasoning_effort
    save_llm_interactions_to: Path


class Event:
    """
    Base class for all events.
    It's used both for the UCI commands and for internal events (e.g. if LLM has responded).

    See https://www.wbec-ridderkerk.nl/html/UCIProtocol.html for the description of UCI protocol
    """


@dataclass(frozen=True)
class Uci(Event):
    """Represents `uci` UCI command"""


@dataclass(frozen=True)
class SetOption(Event):
    """Represents `setoption` UCI command. Value is optional - according to UCI protocol."""
    name: str
    value: str | None


@dataclass(frozen=True)
class IsReady(Event):
    """Represents `isready` UCI command"""


@dataclass(frozen=True)
class UciNewGame(Event):
    """Represents `ucinewgame` UCI command"""


@dataclass(frozen=True)
class Position(Event):
    """Represents `position` UCI command"""
    position: chess.Board
    moves: list[chess.Move]


@dataclass(frozen=True)
class Go(Event):
    """
    Represents `go` UCI command.

    All arguments in `go` command are ignored.
    E.g. command `go wtime 299000 btime 300000 winc 1000 binc 1000 movestogo 40` is represented by
    just Go() losing all information about wtime/btime/etc - we don't use this information.
    """


@dataclass(frozen=True)
class LLMResponded(Event):
    """
    LLM played the best_move at the given version.
    best_move is in UCI format, e.g. "e2e4".

    context_version is used for optimistic locking.
    """
    best_move: str
    context_version: int


@dataclass(frozen=True)
class LLMErrored(Event):
    """
    LLM responded with an error at the given version.

    context_version is used for optimistic locking.
    """
    description: str
    context_version: int


@dataclass(frozen=True)
class Quit(Event):
    """Represents `quit` UCI command"""


@dataclass(frozen=True)
class Eof(Event):
    """Artificial event that is generated when we get EOF from stdin"""


@dataclass(frozen=True)
class Unknown(Event):
    """
    Used when we can't parse UCI command: e.g. if command is unknown or malformed
    `input` attribute contains the UCI command that we (unsuccessfully) tried to parse.

    `reason` attribute contains, ahem, human-readable reason why we couldn't parse the command.
    """
    input: str
    reason: str


def parse_uci_command(s: str) -> Event:
    """
    >>> parse_uci_command("uci") == Uci()

    `s` should not contain OS specific ("\n", "\r\n", etc) line ending.
    Caller should strip this line ending away before calling `parse_uci_command()`.

    If `s` represents unknown or malformed UCI command then we return `Unknown(input=s, reason=human_readable_reason)`
    """
    match s.split():
        case ["uci"]:
            return Uci()
        case ["setoption", "name", name, "value", value]:
            # e.g. `setoption name Style value Risky`
            # we don't support spaces in option names and values,
            # so pattern matching on result of .split() is fine
            return SetOption(name, value)
        case ["setoption", "name", name]:
            # value is optional, e.g. for buttons
            return SetOption(name, None)
        case ["isready"]:
            return IsReady()
        case ["ucinewgame"]:
            return UciNewGame()
        case ["position", "startpos", "moves", *moves]:
            # we don't support `position {fen} moves ...`, since we'll only play games from the starting position
            try:
                parsed_moves = [chess.Move.from_uci(a_move) for a_move in moves]
            except chess.InvalidMoveError as exc:
                return Unknown(
                    input=s,
                    reason=f"could not parse moves: {exc}")
            return Position(
                position=chess.Board(),
                moves=parsed_moves)
        case ["position", "startpos"]:
            # apparently "moves" string is optional in a `position` command
            # e.g. https://official-stockfish.github.io/docs/stockfish-wiki/UCI-Protocol-and-Stockfish-Commands.html#position
            return Position(
                position=chess.Board(),
                moves=[])
        case ["go", *_]:
            # we ignore all arguments to the `go` command
            return Go()
        case ["quit"]:
            return Quit()
        case _:
            return Unknown(input=s, reason=f"unsupported UCI command: {s!r}")


async def find_best_move(ctx: Context, queue: asyncio.Queue[Event]):
    """
    Ask LLM to find the best move.

    Requires that environment is set up with the relevant API keys (OPENAI_API_KEY/ANTHROPIC_API_KEY/etc)

    On success put event LLMResponded into the queue.
    On failure put event LLMErrored into the queue.
    """
    assert ctx.position is not None
    logger.info("conversation with LLM: %s", ctx.conversation)
    try:
        response = await litellm.aresponses(
            model=ctx.model,
            # cast to make type checker happy
            reasoning_effort=cast(Literal["none", "minimal", "low", "medium", "high", "xhigh", "max", "default"],
                                  ctx.reasoning_effort),
            # convert to list to make type checker happy
            input=list(ctx.conversation))
    except Exception as exc:
        logger.exception("got an exception during LLM call")
        await queue.put(LLMErrored(str(exc), ctx.version))
        return
    # noinspection unresolved-references
    logger.info("got response %s", response)
    uci_move = response.output_text
    assert uci_move is not None
    await queue.put(LLMResponded(uci_move, ctx.version))


async def aiter_stdin() -> AsyncGenerator[str, Any]:
    """
    Asynchronuously read lines from stdin.

    Stdin is expected to contain utf-8 encoding lines.
    In case if lines are not valid utf-8 they'll be decoded using errors='backslashreplace'.

    Returned lines end with the OS-specific line separator (e.g. "\n")
    """
    reader = asyncio.StreamReader()
    protocol = asyncio.StreamReaderProtocol(reader)
    await asyncio.get_running_loop().connect_read_pipe(lambda: protocol, sys.stdin)
    while True:
        try:
            line = await reader.readuntil(os.linesep.encode('utf-8'))
        except asyncio.IncompleteReadError as exc:
            if exc.partial == b"":
                # we got an EOF, just return
                return
            # should never happen
            raise
        else:
            yield line.decode('utf-8', errors='backslashreplace')


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser()
    parser.add_argument('--log-path', default='bagirov.log')
    parser.add_argument('--save-llm-interactions-to', default='llm-interactions/{id}.json',
                        help="""
                        Save llm interactions to the given file.
                        File will be overwritten.
                        `{id}` in the path will be replaced by random id.
                        Specify `/dev/null` if you don't want to save llm interactions.
                        """)
    return parser.parse_args()


async def process_stdin(queue: asyncio.Queue[Event]):
    """
    Put UCI commands from stdin into the queue.
    If UCI command could not be parsed then we put Unknown event into the queue.

    If stdin reaches EOF, then we put Eof() event into the queue.
    """
    async for line in aiter_stdin():
        await queue.put(parse_uci_command(line.removesuffix(os.linesep)))
    await queue.put(Eof())


async def amain() -> None:
    """
    UCI chess engine that uses LLM to play.

    Reads UCI commands from stdin and responds to stdout.
    """
    args = parse_args()

    # setup logging to a file
    file_handler = logging.FileHandler(filename=args.log_path)
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(file_handler)
    logger.setLevel(logging.INFO)

    queue: asyncio.Queue[Event] = asyncio.Queue()
    try:
        async with asyncio.TaskGroup() as tg:
            # since we create task in a TaskGroup, exceptions in process_stdin will
            # bubble up and be logged in `except Exception` below. This is exactly what we want.
            tg.create_task(process_stdin(queue))

            save_llm_interactions_to = Path(args.save_llm_interactions_to.format(id=str(uuid.uuid4())))
            ctx = Context(state=State.STARTED, position=None, conversation=(SYSTEM_INSTRUCTIONS,),
                          model=DEFAULT_MODEL, reasoning_effort=DEFAULT_REASONING_EFFORT,
                          version=1,
                          save_llm_interactions_to=save_llm_interactions_to)
            await process_queue(ctx, tg, queue)

            # we processed all events and can cancel all background tasks (e.g. stdin_handler, find_best_move)
            # so we don't wait for them
            tg.cancel()
    except Exception:
        logger.exception('got an unexpected exception')
        raise


def _continued_conversation(ctx: Context) -> tuple[Message]:
    """
    Adds messages to the ctx.conversation. Called after `go` UCI command.
    On a high level conversation looks like this:
    * `[system]` Let's play chess, respond with uci move ...
    * `[user]` Position FEN is {fen}, I've played the move {uci}
    * `[user]` your move, position FEN is {fen}
    * `[assistant]` e7e5
    * `[user]` Position FEN is {fen}, I've played the move {uci}
    * `[user]` your move, position FEN is {fen}
    * `[assistant]` g8F6
    """
    assert ctx.position is not None

    conversation = list(ctx.conversation)

    if ctx.position.move_stack:
        # we have a user move, let's add it to the conversation
        prev_position = ctx.position.copy()
        last_move = prev_position.pop()
        conversation.append(
            {"role": "user",
             "content": f"position FEN is {prev_position.fen()}, I've played the move {last_move.uci()}"})
    conversation.append({"role": "user", "content": f"your move, position FEN is {ctx.position.fen()}"})

    return tuple(conversation)


async def process_queue(ctx: Context, tg: asyncio.TaskGroup, queue: asyncio.Queue[Event]) -> None:
    """
    Process all events in a queue.

    Processing is stopped when we encounter Eof() event.
    """

    while (event := await queue.get()) != Eof():
        logger.info("got an event %s", event)

        # we handle events applicable to every state separately - to avoid code duplication
        if isinstance(event, Unknown):
            logger.info("could not parse UCI command %r: %s", event.input, event.reason)
            continue
        elif isinstance(event, SetOption):
            if event.name == "model":
                if event.value is not None:
                    ctx = dataclasses.replace(ctx, model=event.value)
                else:
                    logger.info("`setoption name model` should have a value")
            elif event.name == "reasoning_effort":
                if event.value is not None:
                    ctx = dataclasses.replace(ctx, reasoning_effort=event.value)
                else:
                    logger.info("`setoption name reasoning_effort` should have a value")
            else:
                logger.info("ignoring unsupported option %s", event.name)
            continue
        elif isinstance(event, IsReady):
            output("readyok")
            continue
        elif isinstance(event, Quit):
            ctx = dataclasses.replace(ctx, state=State.QUIT, version=ctx.version + 1)
            break

        match ctx.state:
            case State.STARTED:
                match event:
                    case Uci():
                        output("id name bagirov")
                        output(f"option name model type string default {DEFAULT_MODEL}")
                        output(f"option name reasoning_effort type string default {DEFAULT_REASONING_EFFORT}")
                        output("uciok")
                        ctx = dataclasses.replace(ctx, state=State.PLAYING, version=ctx.version + 1)
                    case _:
                        logger.info("ignoring unexpected event %s", event)
            case State.PLAYING:
                match event:
                    case UciNewGame():
                        ctx = dataclasses.replace(
                            ctx, position=None, conversation=(SYSTEM_INSTRUCTIONS,),
                            version=ctx.version + 1)
                    case Position():
                        # apply moves to the position
                        position = event.position.copy()
                        for move in event.moves:
                            try:
                                # use push_uci, because it checks move legality
                                position.push_uci(move.uci())
                            except chess.IllegalMoveError as exc:
                                logger.info("ignoring position command %s because of illegal move: %s", event, exc)
                                position = None
                                break
                        if position is not None:
                            ctx = dataclasses.replace(ctx, position=position, version=ctx.version + 1)
                    case Go():
                        if ctx.position is None:
                            logger.info("ignoring `go` command without position")
                        else:
                            # update ctx before starting a task, so version in LLMResponded/LLMErrored will match context version
                            ctx = dataclasses.replace(
                                ctx,
                                state=State.THINKING,
                                conversation=_continued_conversation(ctx),
                                version=ctx.version + 1)
                            tg.create_task(find_best_move(ctx, queue=queue))
                    case _:
                        logger.info("ignoring unexpected event %s", event)
            case State.THINKING:
                match event:
                    case UciNewGame():
                        ctx = dataclasses.replace(
                            ctx, state=State.PLAYING, position=None,
                            conversation=(SYSTEM_INSTRUCTIONS,),
                            version=ctx.version + 1)
                    case LLMResponded() if event.context_version == ctx.version:
                        output(f"bestmove {event.best_move}")
                        ctx = dataclasses.replace(
                            ctx,
                            state=State.PLAYING,
                            conversation=(*ctx.conversation,
                                          {"role": "assistant", "content": event.best_move}),
                            version=ctx.version + 1)
                        # local filesystem is fast, no need to do `write_text` in asyncio.to_thread
                        ctx.save_llm_interactions_to.write_text(json.dumps(
                            {
                                "conversation": ctx.conversation,
                                "model": ctx.model,
                                "reasoning_effort": ctx.reasoning_effort,
                            }, sort_keys=True, indent=4))
                    case LLMErrored() if event.context_version == ctx.version:
                        logger.info("exiting, LLM returned an error: %s", event.description)
                        ctx = dataclasses.replace(ctx, state=State.QUIT, version=ctx.version + 1)
                        break
                    case LLMErrored() | LLMResponded():
                        # outdated event, version has changed
                        logger.info("ignoring event %s: context version has changed, expected version %s, got %s",
                                    event, event.context_version, ctx.version)
                    case _:
                        logger.info("ignoring unexpected event %s", event)

    logger.info("exiting, context = %s", ctx)


def output(*args, **kwargs) -> None:
    """We need to flush so chess GUI will get our output quickly"""
    print(*args, **kwargs, flush=True)


def main():
    """We need sync wrapper over amain so we can specify it in `project.scripts` in pyproject.toml"""
    asyncio.run(amain())


if __name__ == '__main__':
    main()
