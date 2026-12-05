# Example part scripts

Well-made part scripts for the demo robot. They are used three ways:

1. **Mock agents** (`MOCK_LLM=true`, M3): the scripted trajectories write these files into the
   agents' worktrees stage by stage, so the mock run goes through the real runner and gate.
2. **Fixtures** (`scripts/build_fixtures.py`): the contract storyline is built from them.
3. **Few-shot examples** for real Claude workers (M3): they show the part contract
   (DESIGN §4.2), reading interfaces from the spec, `lib/fasteners.py` screws with driver
   access, `lib/shapes.py` fillets, and ghosts.

Module-level constants in UPPER_CASE are the knobs the storyline varies (e.g.
`FLANGE_Y_MAX` makes the LiDAR mount clash with the side cover at 88 and clear it at 80).
Use `app.agents.examples.render(name, **overrides)` to get a script with knobs replaced.
