# Context and Post-Game Analysis

## Context
We have `context.position` which contains `move_stack` so we can get the previous move.
The question is: do we reconstruct the conversation from `move_stack` or we just store the conversation itself?

Just storing the conversation seems more right 
(and e.g. if we have stateful conversation with LLM, we can store state there)
Also we can reuse it to analyze the game.

Now the problem seems to be that the last move (mate/forcing draw) will not reach an LLM.
This seems to be a limitation of UCI protocol: https://chess.stackexchange.com/questions/15356/make-arena-send-last-move-to-chess-engine.

So let's ignore the last move problem.
Let's just store a conversation in context, conversation resets on `ucinewgame`.

Here's how conversation will look like:
* `[system]` Let's play chess, respond with uci
* `[user]` Position FEN is {fen}, I've played the move {uci} 
* `[user]` your move, position FEN is {fen}
* `[assistant]` e7e5
* `[user]` Position FEN is {fen}, I've played the move {uci}
* `[user]` your move, position FEN is {fen}
* `[assistant]` g8f6


## Post-game analysis
For post-game analysis let's accept an argument `--save-conversation-to` which will save
json representation of a conversation to the given path.

Then we can have a separate entry point to analyze the conversation.

Tests will save a real file and exercise a real call to LLM to analyze.