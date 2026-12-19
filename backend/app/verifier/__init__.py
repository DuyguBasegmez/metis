"""Owner: C. Sandboxed SymPy step verifier (SCOPE-v2.md 4.8).

    from app.verifier import verify_steps
    res = await verify_steps(["2x + 3 = 7", "2x = 4", "x = 3"], "equation")
    res.first_error_line  # -> 3 (1-based line number)
    res.transitions      # [Transition(i=2, status="equivalent", ...), Transition(i=3, status="not_equivalent", ...)]
    res = await verify_steps(["2x = 8", "x = 4"], "equation", problem="2x + 3 = 11")
    res.first_error_line  # -> 1: line 1 does not follow from the problem

Only the parent-side pool is imported here; SymPy runs in separate worker processes.
"""

from app.verifier.pool import shutdown, verify_steps, warm_up  # noqa: F401
