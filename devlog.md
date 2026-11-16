<!--suppress ALL -->
# devlog

## Week of 2026-11-15 -- 2026-11-21
Goals:
* ✅ Support post-game analysis
* ✅ Pass Intellij "Inspect Code" without warnings
* ✅ Check if it works on 3.15
* ✅ Write tests to check the contents of llm-interactions file

## 2026-11-16
Goals:
* ✅ `[done in 29m]` Pass Intellij "Inspect Code" without warnings `[20m]`
* ✅ `[done in 5m]` Check if it works on 3.15 `[15m]`
  * it doesn't work on 3.15, litellm requires fastuuid, and fastuuid doesn't support 3.15.
  * actually, it works, newer versions of litellm don't require fastuuid on python 3.15
* ✅ `[done in 28m]` Write tests to check the contents of llm-interactions file `[20m]`

## 2026-11-15
Goals:
* ✅ `[done in 1h 9m]` support post-game analysis `[45m]` 
  * See [context_and_analysis.md](./design/context_and_analysis.md#post-game-analysis)

## Week of 2026-11-08 -- 2026-11-14
Goals:
* ✅ Pass context during the game

## 2026-11-13
Goals:
* ✅`[done in 1h 5m]` Pass context during the game `[1h]`
  * See [context_and_analysis.md](./design/context_and_analysis.md#context)

## Week of 2026-11-01 -- 2026-11-07
Goals:
* Implement clean version without passing context and post-game analysis
  * ✅ Parse events
  * ✅ Talk with LLM
  * ✅ Logging
  * ✅ Event queue (convert stdin to events, add LLM events to it)
    * ✅ Read https://gameprogrammingpatterns.com/state.html
  * ✅ Put it all together (handle setoption for LLM model name)
  * ✅ Tests (both automatic and manual, specify options via GUI)
  * ✅ Clean up code

## 2026-11-07
Goals:
* ✅`[done in 1h 46m]` Tests (both automatic and manual, specify options via GUI) `[1h]`
  * See [tests.md](./design/tests.md) for more details. 
* ✅`[done 1h 27m]` Clean up code `[30m]`
  * ✅ Get rid of litellm http call at import time
    * Probably done with LITELLM_LOCAL_MODEL_COST_MAP, it's hard to check

## 2026-11-06
* ✅`[done in 31m]` Put it all together (and handle setoption for LLM model name) `[1h]`

## 2026-11-05
Goals:
* ✅`[done in 2h 5m]`Event queue (convert stdin to events, add LLM events to it) `[1h]`


## 2026-11-03
Goals:
* ✅`[done in 30m]` Convert stdin to events `[30m]`
* ✅`[done in 26m]` Logging `[30m]`
  * See [logging.md](./design/logging.md) for more details.

## 2026-11-02
Goals:
* ✅ `[done in 33m]` Talk with LLM `[1h]`


## 2026-11-01
Goals:
* ✅ `[done in 5m]` Setup testing infrastructure `[5m]`
  * `uv add pytest --dev` and then `uv run pytest` or "Python tests" -> "Autodetect" in Intellij "Edit configurations"
* ✅ Add parsing of UCI strings into events (without `position` for now) `[1h]`
  See [events.md](./design/events.md) for more details.

## 2026-10-30

So, let's design this son of a bitch.

Goals:
* Implement a minimal subset of UCI 
* Support both Anthropic & OpenAI
* Preserve context during the game 
* Ask LLM at the end of the game for analysis

UCI crash course (based on https://www.wbec-ridderkerk.nl/html/UCIProtocol.html):
* GUI communicates with the engine using stdin/stdout.
* All commands end with the OS-dependent line terminator.
* Engine should always (even if it's thinking) be able to read stdin and respond quickly
  * isready is essentially the only command where engine needs to respond _only_ if it's ready to play
  * otherwise engine should respond quickly and do the job async
* Unknown/unexpected/malformed commands should not cause crashes - they should be ignored.


Here's how a simple game looks like:
```text
# uci command will be sent once
gui:    uci
engine: id name bagirov
engine: uciok

# is engine ready to play?
# isready can be sent also when engine is thinking
gui:    isready
engine: readyok

# the start of the new game
gui:    ucinewgame

# current position
gui:    position startpos moves e2e4
# asks engine to think
gui:    go wtime 299000 btime 300000 winc 1000 binc 1000 movestogo 40
engine: bestmove e7e5
# and so on and so on, gui will send position & go, engine will respond with bestmove
# gui can also send isready, we should respond with readyok
gui: quit
# engine should exit here
```

Let's try several radically different designs. In all of these designs it'll be an asyncio application.
asyncio is almost an implementation detail here, but should make things easier.

### ❌ Giant Switch Statement
Is it the same as FSM?

### ✅ FSM
 
#### Transitions   
Start    (uci)-> Waiting
Waiting  (ucinewgame)-> Waiting
Waiting  (pos)-> Waiting
Waiting  (go)-> Thinking
Thinking (resp)-> Waiting
_        (quit)-> Quitting
X        (isready)-> X

Name "Waiting" is not great, but the idea is to use this state for the majority of the cases.
Also I guess we don't need "Thinking", can also be "Waiting"

#### Pseudocode
```python
state = "Start"
for command in sys.stdin:
    if command == "isready":
        respond("readyok")
    if command == "quit":
        state = "quitting"
        close_resources()
        exit()
    if state == "Start":
        if command == "uci":
            state = "Waiting"
    elif state == "Waiting":
        if command == "ucinewgame":
            position = None
            game_id += 1
        if command == "position":
            position = "position"
        if command == "go":
            state = "thinking"
            create_task(ask_llm_and_respond_via_callback())

            
async def ask_llm_and_respond_via_callback(state_at_the_beginning):
    llm_resp = await ask_llm()
    if current_state() == state_at_the_beginning:
        print_resp()
        state = "waiting"
    else:
        # position or something significant changed (e.g. we're quitting)
        # so we have out of date state that we thought about, we do nothing

# we can also have an optimization, so when meaningful state changes we can cancel all
# in-flight thinking tasks
# or when we create a new thinking task we cancel all other thinking tasks - there's no point in keeping them
# another idea is we can publish an event from inside the ask_llm_and_respond_via_callback
# event will be bestmove(position, expected_state)
```


### ❌ Event Queue

One or two queues?
If we'll have one queue, then we won't be able to handle stdin independently.

So we'll have two queues: one for input events and another for internal events.

```python
async for event in input_events:
    # here comes essentially the same if as in FSM, but in 'go' command handling we have this:
    if event == "go":
        put_event(think_at_current_position())
```

This looks like the worse version of FSM: we have extra indirection for output/internal events.
In FSM approach we have 1 informal event queue and all events are handled quickly.