1. Terminal: `cd verify` inside the unpacked archive, then `set GOZVI_RUNNER=<path to larp.exe>`
   if the rig cannot find a runner itself (it looks at `%LOCALAPPDATA%\larp\bin`, a `runtime/`
   folder in the archive, and the portable the base project build beside the tree).
2. Check the machine first: `python -m gozvi_verify doctor --replace "..\shaders\out\shader-replace"`
3. Start a run: `python -m gozvi_verify run --replace "..\shaders\out\shader-replace"` (the game starts itself)
4. Load a save, stand still in game, press **F7**; hold **W** for ~4.5 s when the terminal says so, then walk back.
5. It ends by itself and prints `PASS`/`FAIL` plus the run folder; nothing on your installs is written or changed.
6. Send back `report.json` + `summary.md` from that folder, and `shots\` if it said FAIL or you saw black patches.
