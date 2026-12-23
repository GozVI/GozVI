# What happens when you double-click run-verification.cmd

1. A black window opens and checks this computer first. If something is missing it says so in plain words and
   stops without starting the game.
2. The game starts by itself. **Load a save and stand still** until you can see the street and the HUD.
3. Then press **F7** in the game (no alt-tab needed). From that moment the window is listening.
4. When it prints "Hold W for about 4.5 s now", hold **W** and walk forward, then let go. Four or five seconds
   is enough - it screenshots while the key is physically down.
5. It ends by itself, usually inside a minute of letting go. You do not have to close anything.
6. **PASS** means all replacement shaders loaded, dropped draws read 0 on the last readings, nothing was
   refused, **and** the W-hold frames were captured and are not black - the PASS line names how many frames it
   is standing on. **FAIL** names which of those it was, in one line you can act on. A run that loaded no
   shaders, or captured no frames, can never print PASS: it says so and stops there.
7. The run folder opens in Explorer. Send back **report.json**, **summary.md** and **report.html** from it -
   pass or fail. `report.html` opens in any browser and is the one-page record of the run.
8. If it says the game or the shaders were not found, open `run-verification.json` next to this file in Notepad,
   correct the path, save, and double-click again. A missing shader folder stops the check before the game
   starts, because a run with no shaders loaded would test nothing.
9. If the report says the shots came out black ("flat"), set the game to borderless windowed and run it again.
