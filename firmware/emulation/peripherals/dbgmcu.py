# The identity register of the STM32H743's debug block, which the vendor's
# start-up code and converter driver read to learn which silicon revision they
# are on. Nothing else of the debug block is modelled.
#
# The value is the reference manual's: device identifier 0x450, revision V
# (0x2003) in the upper half. Read-only on the part, so a write changes nothing.

IDC = 0x00
IDC_VALUE = 0x20036450

if request.IsRead:
    request.Value = IDC_VALUE if request.Offset == IDC else 0
