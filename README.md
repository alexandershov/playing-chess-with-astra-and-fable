# bagirov

## What is it?
UCI chess engine that uses LLM to play.


## Usage

Run UCI engine with:
```shell
uv run bagirov
```

It requires envvar `OPENAI_API_KEY/ANTHROPIC_API_KEY` to be set.

## Tests
Run tests with:
```shell
uv run pytest
```


## Misc
### Chess GUI
[banksia](https://banksiagui.com/download/) - chess GUI, works on mac.
Start it, then "Preferences" -> "Engines", press "+" and select `src/bagirov/main.py`.

To play with Astra, set model in GUI options to "openai/gpt-6.2-astra" and reasoning_effort to "xhigh".

To play with Fable, set model to "anthropic/claude-fable-5-2" and reasoning_effort to "high".
On "max" Fable spends too much time and money.

### UCI
[UCI protocol description](https://www.wbec-ridderkerk.nl/html/UCIProtocol.html)