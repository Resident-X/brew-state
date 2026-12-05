# The identity register of the STM32H743's debug block, which the vendor's
# start-up code, its converter driver and the firmware read to learn which
# silicon revision they are on. Nothing else of the debug block is modelled.
#
# The value is the reference manual's: device identifier 0x450, with the
# revision in the upper half, revision V (0x2003) unless the host side says
# otherwise. Read-only on the part, so a write to it changes nothing.
#
# One window is not the part's and is addressed only from the host side of the
# emulator: writing a revision identifier at 0x3F0 makes the part that revision,
# so that a run can be made on each revision the board may carry.

IDC = 0x00
IDC_DEVICE = 0x6450
REVISION_RESET = 0x2003

REVISION_SELECT = 0x3F0

if request.IsInit:
    revision = REVISION_RESET

elif request.IsWrite:
    if request.Offset == REVISION_SELECT:
        revision = request.Value & 0xFFFF

elif request.IsRead:
    if request.Offset == IDC:
        request.Value = (revision << 16) | IDC_DEVICE
    elif request.Offset == REVISION_SELECT:
        request.Value = revision
    else:
        request.Value = 0
