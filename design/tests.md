# Tests

I don't want to have unit tests at all. 
I just want to be able to run basic smoke test.

We can mock litellm or we can actually make the real calls.
I actually like making real calls, this is true integration test and we can check that llm returns 
a valid move. Calls to luna are pretty cheap, so looks fine.

How does pytest work with stdin & stdout?
Here's a doc https://docs.pytest.org/en/stable/how-to/capture-stdout-stderr.html
But it actually doesn't matter, we can start a process from our tests!