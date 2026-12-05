# Peripheral model for the common-control block the STM32H743's first two
# converters share. The vendor driver writes the converter's clock mode and
# prescaler into it and reads it back to learn that the two converters are used
# independently, so it holds what was written and nothing else: the converter
# model reads the clock settings from it.
#
# It is a window of its own, apart from the converter's, so that an access to the
# second converter in the gap between them lands on nothing.

if request.IsInit:
    registers = {}

elif request.IsWrite:
    registers[request.Offset] = request.Value

elif request.IsRead:
    request.Value = registers.get(request.Offset, 0)
