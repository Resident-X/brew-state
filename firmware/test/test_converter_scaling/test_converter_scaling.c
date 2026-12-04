/*
 * The count-to-value conversion of the target's hardware seam, driven on the
 * host through the one unit of that implementation which names no vendor symbol.
 *
 * What the control logic received before the retarget is written out here from
 * the converter it was built against then -- 12 bits, full scale 4095 counts, on
 * the same 200000 milli-units -- rather than taken from the unit under test, so
 * that a unit which moved its own scale cannot move the expectation with it.
 */
#include <stdint.h>

#include <unity.h>

#include "converter_scaling.h"

/* The counts of the selected part's converter, 16 bits wide. */
#define FULL_SCALE_COUNTS 65535u

/* The converter the seam was written against before, and the quantity it spanned. */
#define EARLIER_FULL_SCALE_COUNTS 4095
#define FULL_SCALE_MILLI 200000

void setUp(void) {}
void tearDown(void) {}

/// SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
void test_a_full_scale_count_yields_the_same_quantity_as_before(void)
{
    int32_t value_milli = -1;

    TEST_ASSERT_TRUE(converter_counts_to_milli(FULL_SCALE_COUNTS, &value_milli));
    TEST_ASSERT_EQUAL_INT32(FULL_SCALE_MILLI, value_milli);
}

/// SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
void test_a_mid_scale_count_is_within_one_earlier_count_of_the_earlier_quantity(void)
{
    const int32_t earlier_mid = (2048 * FULL_SCALE_MILLI) / EARLIER_FULL_SCALE_COUNTS;
    const int32_t one_earlier_count = FULL_SCALE_MILLI / EARLIER_FULL_SCALE_COUNTS;
    const uint32_t mid_counts[] = { 32767u, 32768u };

    for (unsigned i = 0; i < sizeof(mid_counts) / sizeof(mid_counts[0]); i++) {
        int32_t value_milli = -1;

        TEST_ASSERT_TRUE(converter_counts_to_milli(mid_counts[i], &value_milli));
        TEST_ASSERT_INT32_WITHIN(one_earlier_count, earlier_mid, value_milli);
    }
}

/// SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
void test_a_zero_count_is_zero_and_one_count_is_one_step_of_the_finer_scale(void)
{
    int32_t value_milli = -1;

    TEST_ASSERT_TRUE(converter_counts_to_milli(0u, &value_milli));
    TEST_ASSERT_EQUAL_INT32(0, value_milli);

    TEST_ASSERT_TRUE(converter_counts_to_milli(1u, &value_milli));
    TEST_ASSERT_EQUAL_INT32(3, value_milli);
}

/// SOL-FW-TARGET-BUILD-AND-SEAM-ON-THE-SELECTED-CONTROLLER.C2: The count-to-value scaling in the seam implementation uses the selected part's converter resolution, and the sample time it configures is one the selected part's converter supports. A test drives the seam's conversion with a full-scale count and with a mid-scale count and asserts the value the control logic receives is the same physical quantity as before the retarget. Out of scope: the front-end circuit, and the accuracy the control needs, which measurement on the built machine settles.
void test_a_count_above_full_scale_is_refused_and_writes_no_value(void)
{
    const uint32_t beyond[] = { FULL_SCALE_COUNTS + 1u, UINT32_MAX };

    for (unsigned i = 0; i < sizeof(beyond) / sizeof(beyond[0]); i++) {
        int32_t value_milli = -1;

        TEST_ASSERT_FALSE(converter_counts_to_milli(beyond[i], &value_milli));
        TEST_ASSERT_EQUAL_INT32(-1, value_milli);
    }
}

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_a_full_scale_count_yields_the_same_quantity_as_before);
    RUN_TEST(test_a_mid_scale_count_is_within_one_earlier_count_of_the_earlier_quantity);
    RUN_TEST(test_a_zero_count_is_zero_and_one_count_is_one_step_of_the_finer_scale);
    RUN_TEST(test_a_count_above_full_scale_is_refused_and_writes_no_value);
    return UNITY_END();
}
