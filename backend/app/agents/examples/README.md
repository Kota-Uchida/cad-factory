# Example part scripts

Well-made part scripts for the demo robot. They are used two ways:

1. **Mock agents** (`LLM_PROVIDER=mock`): the scripted trajectories write these files into
   the workspace stage by stage, so the mock run goes through the real runner and gate.
2. **Few-shot examples** for real Claude workers (M3): they show the part contract
   (DESIGN §4.2), reading interfaces from the spec, `lib/fasteners.py` screws with driver
   access, `lib/shapes.py` fillets, and ghosts.

Module-level constants in UPPER_CASE are the knobs the storyline varies (e.g.
`FLANGE_Y_MAX` makes the LiDAR mount clash with the side cover at 88 and clear it at 80).
Use `app.agents.examples.render(name, **overrides)` to get a script with knobs replaced.
