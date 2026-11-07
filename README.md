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

### UCI
[UCI protocol description](https://www.wbec-ridderkerk.nl/html/UCIProtocol.html)