# Events

Let's design input events for our engine.
Events that we need to support:
* uci
* isready
* ucinewgame
* quit
* position
* go
* setoption
* unknown (when we couldn't parse UCI command)
* `[probably]` llm_responded

First I thought about representing them as TypedDict, but TypedDict can't be used in `isinstance` checks.

Actually, do we even need `isinstance` checks? How even the event usage will look like?

If we use classes to represent events:
```python
async for event in iter_events():
    match event:
        case Uci(): pass
        case IsReady(): pass
        # more different cases omitted
        case Position(initial, moves): pass 
        case LlmResponded(): pass
```

This actually looks pretty nice and gives us typechecking & autocomplete.
With typed dicts we'll have something like:
```python
async for event in iter_events():
    match event['kind']:
        case 'uci': 
            # to have typechecking we'd need to do cast anyways.
```

So classes is a better way to do that.