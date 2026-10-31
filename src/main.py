#!/usr/bin/env -S uv run
import sys

import chess
import dotenv
import litellm


def main():
    board = None
    dotenv.load_dotenv()
    with open("/Users/aershov/tmp/bagirov.log", "w") as log:
        for line in sys.stdin:
            print(f"read {line=!r}", file=log, flush=True)
            if line == "uci\n":
                print("id name bagirov", flush=True)
                print("uciok", flush=True)
            elif line == "isready\n":
                print("readyok", flush=True)
            elif line.startswith("position "):
                position_header, startpos_header, moves_header, *moves = line.split()
                assert position_header == "position"
                assert startpos_header == "startpos"
                assert moves_header == "moves"
                board = chess.Board()
                for a_move in moves:
                    board.push(chess.Move.from_uci(a_move))
            elif line.startswith("go "):
                assert board is not None
                response = litellm.completion(model="openai/gpt-6-luna", messages=[
                    {"role": "user",
                     "content": f"let's play chess. Fen of the position is {board.fen()}. Respond just with the UCI representation of the move. Don't use external tools, find the best move by yourself."}
                ])
                m = response.choices[0].message.content
                print(f"move = {m}", file=log, flush=True)
                print(f"bestmove {m}", flush=True)


if __name__ == '__main__':
    main()
