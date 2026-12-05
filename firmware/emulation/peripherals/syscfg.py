# The STM32H743's system configuration block, as plain storage. The firmware
# writes one bit of it, the booster on the converter's analogue switches, and the
# converter model reads it back.

if request.IsInit:
    registers = {}

elif request.IsWrite:
    registers[request.Offset] = request.Value

elif request.IsRead:
    request.Value = registers.get(request.Offset, 0)
