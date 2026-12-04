#!/bin/zsh -l
# Double-click to start a set: the four nodes play and the habitat page opens by itself.
# Closing the page quits sonic-bin. This window shows sonic-bin's log; nothing needs typing here.
# (Keep it in the Dock: drag this file to the right-hand side of the Dock, next to the Bin.)
cd "${0:A:h}" && exec python3 run.py nodes
