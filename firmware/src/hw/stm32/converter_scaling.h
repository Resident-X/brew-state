/*
 * What a raw count from the target's analogue converter means in the units the
 * seam reports.
 *
 * It names no vendor symbol on purpose: the rest of this directory can only be
 * compiled for the target, and the arithmetic between a count and a reading is
 * the one part of it a host can drive.
 */
#ifndef CONVERTER_SCALING_H
#define CONVERTER_SCALING_H

#include <stdbool.h>
#include <stdint.h>

/* Full-scale count of the converter: the selected part's converts to 16 bits. */
#define ADC_FULL_SCALE_COUNTS 65535

/* Milli-units the converter's full scale corresponds to on every channel. */
#define SENSOR_FULL_SCALE_MILLI 200000

/*
 * Scale one raw count to milli-units, truncating toward zero. Returns false,
 * leaving *value_milli untouched, for a count above the converter's full scale,
 * which no conversion at this resolution can produce.
 */
bool converter_counts_to_milli(uint32_t counts, int32_t *value_milli);

#endif /* CONVERTER_SCALING_H */
