#include "converter_scaling.h"

bool converter_counts_to_milli(uint32_t counts, int32_t *value_milli)
{
    if (counts > (uint32_t)ADC_FULL_SCALE_COUNTS) {
        return false;
    }

    /* The product of a count and the full scale does not fit in 32 bits. */
    *value_milli = (int32_t)(((uint64_t)counts * (uint64_t)SENSOR_FULL_SCALE_MILLI)
                             / (uint64_t)ADC_FULL_SCALE_COUNTS);
    return true;
}
