/*
 * Where the carried indication table's bytes and their length come from.
 *
 * Compiled once, under the settings every other source this project wrote is
 * compiled under. The length is taken with sizeof so that it cannot disagree
 * with the bytes.
 */
#include "reference_indication.h"

/*
 * Generated into the build directory from the indication table the environment
 * declares, and put on the include path by the script that generates it. It
 * defines reference_indication; there is deliberately no copy of it in the
 * source tree.
 */
#include "reference_indication_bytes.h"

const size_t reference_indication_length = sizeof(reference_indication);
