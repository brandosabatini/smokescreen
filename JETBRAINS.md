# JetBrains tools in Smokescreen

The hackathon requires at least one JetBrains tool, and judges score how thoroughly it is used.
This file says what is set up in the repository and how to use it. **Only claim what you have
actually done** in the Devpost description.

**Status (16 December 2026): Smokescreen is now developed in PyCharm.** The project is opened in
PyCharm with the shared run configurations in `.run/`, and the test suite (24 tests) is run from
the *Tests* configuration. The first feature built in PyCharm is the Dossier "Copy as text"
button (`web/index.html`, `web/app.js`). Earlier code was written with Claude Code outside
JetBrains tools (see [AI_WORKFLOW.md](AI_WORKFLOW.md)). Junie and Air have not been used yet.

![PyCharm serving the demo: the Dossier tab with the new "Copy as text" button next to "Print / save PDF"](docs/img/pycharm-tests.png)

## Ready in the repository

- **Shared run configurations** (`.run/`), picked up by PyCharm and IntelliJ IDEA automatically:
  *Ingest GRID data*, *Build store*, *Smokescreen server*, *Tests* (pytest), *Export judge demo*.
- **Junie guidelines** (`.junie/guidelines.md`): the project rules Junie reads before every task
  (never commit the licensed data, every number with its evidence, honest model evaluation, how
  to verify a change).

## Suggested JetBrains workflow (about 1 hour)

1. Open the folder in **PyCharm** (Professional from the hackathon's All Products Pack). Set the
   interpreter to a new virtualenv and install `requirements.txt` + `pytest`.
2. Run **Tests** from the run menu (no data needed). Then *Ingest GRID data*, *Build store* and
   *Smokescreen server*, and open http://localhost:8765.
3. In **JetBrains Air** / **Junie**, give Junie a real task, review its diff in the IDE and commit
   it. Good, self-contained tasks:
   - "Add a CSV export button to the Dossier tab that downloads every hotspot with its rounds,
     rate and interval."
   - "Add a 'last N maps' selector (2-8) to the What changed tab and pass it to /api/drift."
   - "Review scout/tells.py for any way the model could see information from after the plant,
     and add a test for it."
4. Use the **debugger** on `scout/operator.py` (breakpoint in `profile`) to step through one
   team's Operator rounds; use the **profiler** on `python -m scout.store` if you want a screenshot
   of where the time goes.
5. Commit the `.idea/` folder (minus `workspace.xml`) and `.junie/` as supporting evidence, as
   the rules encourage, and take two or three screenshots of PyCharm + Junie for the Devpost
   gallery and the AI workflow case study.
