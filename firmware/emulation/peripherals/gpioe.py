# Peripheral model for GPIOE, which on the main board carries the five key lines (PE2 to PE6) and the low-water drive (PE12).
#
# A register model of the port, with what its lines read and show held by
# panel.py, which the other panel port's model shares. Register offsets are those
# of the STM32H743's GPIO ports; the part's register description is applied over
# the same window.

import os
import sys

PORT = "E"

if request.IsInit:
    # Every runner of this tier names the directory; the emulator gives a model
    # no way to find its own.
    directory = (os.environ.get("BREW_STATE_EMULATION_PERIPHERALS_DIR")
                 or os.environ.get("BREW_STATE_PANEL_MODEL_DIR"))
    if directory and directory not in sys.path:
        sys.path.insert(0, directory)
else:
    import panel

    if request.IsWrite:
        machine = self.GetMachine()
        # A write made from the host side has no core behind it.
        found, core = machine.SystemBus.TryGetCurrentCPU()
        if found:
            core.SyncTime()
        panel.get().write(PORT, request.Offset, request.Value,
                          int(machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds))
    elif request.IsRead:
        request.Value = panel.get().read(PORT, request.Offset)
