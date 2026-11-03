# Logging

We need logging to a file, because engine will be started by GUI and we won't see stdout/stderr.
Also we need to log every exception.

So looks like try/except + vanilla logging.

Do we need an ability to specify log path via `setoption ...` UCI command?
Or can we log to syslog? It's simpler.
Welp, python+syslog doesn't work on mac: https://github.com/python/cpython/issues/91070.

Let's start simple with the log path in CLI argument.