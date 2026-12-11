/*
 * The mains channels' reading path and stored calibration, on the host.
 *
 * Two things are driven here. The module both builds compile -- the per-sample
 * correction, the root-mean-square and the record's verification -- is exercised
 * directly, as the target's reading path calls it. The simulated seam is driven
 * through its backing store: written by the same write function the builder
 * calls over the debug probe, restarted, altered in place, cut off part-way and
 * made to raise read errors, and asked what each mains reading and the store
 * report.
 *
 * The expected figures are worked out here from the samples and the board's
 * drawn scale rather than taken from the module, so a module that moved its own
 * scale or its order of operations cannot move the expectation with it.
 */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include <unity.h>

#include "hw_interface.h"
#include "hw_sim.h"
#include "mains_calibration.h"

/* The board's drawn scale, written out from its records: 1.2 V of full-scale
 * input over 2^23 codes, through the 1201:1 divider at gain 1 for the voltage and
 * across the 1 milliohm shunt at gain 32 for the current. */
#define HALF_SCALE_CODES 8388608.0
#define VOLTAGE_FULL_SCALE_MILLI 1441200.0
#define CURRENT_FULL_SCALE_MILLI 37500.0

/* The chip's sample rate on the board: an 8 MHz crystal, divided by 2, over an
 * oversampling ratio of 1024. */
#define SAMPLE_RATE_HZ (8000000.0 / 2.0 / 1024.0)

#define WINDOW MAINS_WINDOW_SAMPLES

/* Pi from ISO C alone: <math.h> declares M_PI only outside strict ISO C, so
 * a -std=c11 build against glibc does not see it. These are the digits glibc
 * and macOS give M_PI, so every synthesised sample is unchanged. */
static const double PI = 3.14159265358979323846;

static const mains_correction_t DRAWN_SCALE = { MAINS_GAIN_UNITY_PPM, 0 };

void setUp(void)
{
    hw_sim_store_erase_all();
    hw_sim_reset();
}

void tearDown(void)
{
    hw_sim_store_erase_all();
    hw_sim_reset();
}

static double milli_per_code(mains_channel_t channel)
{
    return (channel == MAINS_CHANNEL_VOLTAGE ? VOLTAGE_FULL_SCALE_MILLI
                                             : CURRENT_FULL_SCALE_MILLI) /
           HALF_SCALE_CODES;
}

/* The module's reading of a window, which a test of a valid window requires it
 * to give. */
static int32_t reading_of(mains_channel_t channel, const int32_t *samples, size_t count,
                          const mains_correction_t *correction)
{
    int32_t rms_milli = 0;
    TEST_ASSERT_TRUE_MESSAGE(mains_rms_milli(channel, samples, count, correction, &rms_milli),
                             "a valid window gave no reading");
    return rms_milli;
}

/* A square wave of `amplitude` codes about `centre`: half the window at
 * centre + amplitude, half at centre - amplitude. Its root-mean-square about
 * zero is sqrt(amplitude^2 + centre^2), and about its centre exactly
 * `amplitude`, so an offset taken off each sample and one taken off the
 * root-mean-square give different answers. */
static void square_wave(int32_t samples[WINDOW], int32_t centre, int32_t amplitude)
{
    for (size_t i = 0u; i < WINDOW; i++) {
        samples[i] = centre + ((i % 2u) == 0u ? amplitude : -amplitude);
    }
}

static int32_t expected_milli(mains_channel_t channel, double rms_codes)
{
    return (int32_t)lround(rms_codes * milli_per_code(channel));
}

/* The figures the seam reports for one mains channel. */
static void assert_mains_calibration(hw_calibration_state_t expected, const char *message)
{
    TEST_ASSERT_EQUAL_INT_MESSAGE(expected, hw_sensor_read(HW_SENSOR_MAINS_VOLTAGE).calibration,
                                  message);
    TEST_ASSERT_EQUAL_INT_MESSAGE(expected, hw_sensor_read(HW_SENSOR_MAINS_CURRENT).calibration,
                                  message);
}

static void assert_in_use(mains_channel_t channel, int32_t gain_ppm, int32_t offset_codes)
{
    const mains_correction_t in_use = mains_calibration_now().correction[channel];
    TEST_ASSERT_EQUAL_INT32(gain_ppm, in_use.gain_ppm);
    TEST_ASSERT_EQUAL_INT32(offset_codes, in_use.offset_codes);
}

/* The CRC-32 the record's check value is, written out here so a suite can lay a
 * record of another layout version down with a check value that matches it. */
static uint32_t crc32(const uint8_t *data, size_t length)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0u; i < length; i++) {
        crc ^= data[i];
        for (int bit = 0; bit < 8; bit++) {
            crc = (crc & 1u) ? (crc >> 1) ^ 0xEDB88320u : crc >> 1;
        }
    }
    return ~crc;
}

static void put_word(uint8_t *at, uint32_t value)
{
    at[0] = (uint8_t)value;
    at[1] = (uint8_t)(value >> 8);
    at[2] = (uint8_t)(value >> 16);
    at[3] = (uint8_t)(value >> 24);
}

static uint32_t get_word(const uint8_t *at)
{
    return (uint32_t)at[0] | ((uint32_t)at[1] << 8) | ((uint32_t)at[2] << 16) |
           ((uint32_t)at[3] << 24);
}

/* Record field positions, from the layout the record is documented to have. */
#define AT_TYPE 0u
#define AT_LENGTH 4u
#define AT_LAYOUT 8u
#define AT_VOLTAGE_GAIN 12u
#define AT_VOLTAGE_OFFSET 16u
#define AT_CURRENT_GAIN 20u
#define AT_CURRENT_OFFSET 24u
#define AT_CHECK 32u

static void reseal(uint8_t *record)
{
    put_word(&record[AT_CHECK], crc32(record, 32u));
}

/* --- C1: the reading path applies the stored gain and offset ------------------ */

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_a_reading_is_corrected_by_the_stored_gain(void)
{
    int32_t samples[WINDOW];
    square_wave(samples, 0, 1000000);

    TEST_ASSERT_TRUE(mains_calibration_write(1100000, 0, 900000, 0));

    const mains_correction_t voltage = mains_calibration_now().correction[MAINS_CHANNEL_VOLTAGE];
    const mains_correction_t current = mains_calibration_now().correction[MAINS_CHANNEL_CURRENT];
    TEST_ASSERT_EQUAL_INT32(expected_milli(MAINS_CHANNEL_VOLTAGE, 1100000.0),
                            reading_of(MAINS_CHANNEL_VOLTAGE, samples, WINDOW, &voltage));
    TEST_ASSERT_EQUAL_INT32(expected_milli(MAINS_CHANNEL_CURRENT, 900000.0),
                            reading_of(MAINS_CHANNEL_CURRENT, samples, WINDOW, &current));
    /* And not the figure the drawn scale gives, which a path ignoring the gain
     * would report. */
    TEST_ASSERT_NOT_EQUAL(expected_milli(MAINS_CHANNEL_VOLTAGE, 1000000.0),
                          reading_of(MAINS_CHANNEL_VOLTAGE, samples, WINDOW, &voltage));
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_a_reading_is_corrected_by_the_stored_offset(void)
{
    int32_t samples[WINDOW];
    square_wave(samples, 30000, 400000);

    TEST_ASSERT_TRUE(mains_calibration_write(MAINS_GAIN_UNITY_PPM, 30000,
                                             MAINS_GAIN_UNITY_PPM, -30000));

    const mains_correction_t voltage = mains_calibration_now().correction[MAINS_CHANNEL_VOLTAGE];
    TEST_ASSERT_EQUAL_INT32(expected_milli(MAINS_CHANNEL_VOLTAGE, 400000.0),
                            reading_of(MAINS_CHANNEL_VOLTAGE, samples, WINDOW, &voltage));

    /* The current channel's offset is the other way, so its centre moves to
     * 60000 codes and the square's root-mean-square takes that in. */
    const mains_correction_t current = mains_calibration_now().correction[MAINS_CHANNEL_CURRENT];
    TEST_ASSERT_EQUAL_INT32(
        expected_milli(MAINS_CHANNEL_CURRENT, sqrt(400000.0 * 400000.0 + 60000.0 * 60000.0)),
        reading_of(MAINS_CHANNEL_CURRENT, samples, WINDOW, &current));
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_the_offset_is_applied_to_each_sample_before_the_root_mean_square(void)
{
    int32_t samples[WINDOW];
    const mains_correction_t correction = { 1200000, 50000 };
    square_wave(samples, 50000, 300000);

    /* Taken off each sample, the offset leaves the square about zero, whose
     * root-mean-square is its amplitude times the gain. */
    const int32_t per_sample = expected_milli(MAINS_CHANNEL_CURRENT, 300000.0 * 1.2);
    /* Taken off the root-mean-square of the uncorrected samples, it would leave
     * sqrt(a^2 + c^2) - c, which is not that. */
    const double raw_rms = sqrt(300000.0 * 300000.0 + 50000.0 * 50000.0);
    const int32_t after_rms = expected_milli(MAINS_CHANNEL_CURRENT, (raw_rms - 50000.0) * 1.2);

    const int32_t reading = reading_of(MAINS_CHANNEL_CURRENT, samples, WINDOW, &correction);
    TEST_ASSERT_EQUAL_INT32(per_sample, reading);
    TEST_ASSERT_NOT_EQUAL(after_rms, reading);
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_a_start_with_no_record_marks_both_mains_readings_uncalibrated(void)
{
    hw_sim_reset();

    assert_mains_calibration(HW_CALIBRATION_UNCALIBRATED,
                             "a start with no record left a mains reading not uncalibrated");
    assert_in_use(MAINS_CHANNEL_VOLTAGE, MAINS_GAIN_UNITY_PPM, 0);
    assert_in_use(MAINS_CHANNEL_CURRENT, MAINS_GAIN_UNITY_PPM, 0);
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_a_restart_keeps_the_stored_values_and_a_start_with_a_verified_record_is_calibrated(void)
{
    TEST_ASSERT_TRUE(mains_calibration_write(1012345, -120, 987654, 345));

    hw_sim_reset();

    assert_mains_calibration(HW_CALIBRATION_CALIBRATED,
                             "a start with a verified record left a mains reading uncalibrated");
    assert_in_use(MAINS_CHANNEL_VOLTAGE, 1012345, -120);
    assert_in_use(MAINS_CHANNEL_CURRENT, 987654, 345);

    /* And again: a record survives any number of restarts, not only the first. */
    hw_sim_reset();
    assert_in_use(MAINS_CHANNEL_VOLTAGE, 1012345, -120);
    assert_in_use(MAINS_CHANNEL_CURRENT, 987654, 345);
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_the_first_reading_after_a_verified_write_is_corrected_and_calibrated_without_a_restart(void)
{
    assert_mains_calibration(HW_CALIBRATION_UNCALIBRATED, "the suite did not start uncalibrated");

    TEST_ASSERT_TRUE(mains_calibration_write(1050000, 77, 950000, -88));

    assert_mains_calibration(HW_CALIBRATION_CALIBRATED,
                             "the reading after a verified write was not marked calibrated");
    assert_in_use(MAINS_CHANNEL_VOLTAGE, 1050000, 77);
    assert_in_use(MAINS_CHANNEL_CURRENT, 950000, -88);

    /* A second write takes over from the first the same way. */
    TEST_ASSERT_TRUE(mains_calibration_write(1000100, 1, 1000200, 2));
    assert_in_use(MAINS_CHANNEL_VOLTAGE, 1000100, 1);
    assert_in_use(MAINS_CHANNEL_CURRENT, 1000200, 2);
}

/* A program hook that spoils the record once its check value is written, so
 * the write's own read-back finds a check value that does not match. */
static unsigned programs_seen;

static void spoil_after_check_value(void)
{
    programs_seen++;
    if (programs_seen == 2u) {
        hw_sim_store()[AT_VOLTAGE_GAIN] ^= 0x01u;
    }
}

static void fail_reads_after_check_value(void)
{
    programs_seen++;
    if (programs_seen == 2u) {
        hw_sim_store_inject_read_error(true);
    }
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_a_write_whose_check_value_does_not_match_changes_nothing_in_use(void)
{
    /* From uncalibrated. */
    programs_seen = 0u;
    hw_sim_store_on_program(spoil_after_check_value);
    TEST_ASSERT_FALSE(mains_calibration_write(1100000, 5, 1100000, 5));
    hw_sim_store_on_program(NULL);
    assert_mains_calibration(HW_CALIBRATION_UNCALIBRATED, "a failed write marked readings calibrated");
    assert_in_use(MAINS_CHANNEL_VOLTAGE, MAINS_GAIN_UNITY_PPM, 0);
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());

    /* From calibrated, with other values in use. */
    TEST_ASSERT_TRUE(mains_calibration_write(1020000, 10, 1030000, 20));
    programs_seen = 0u;
    hw_sim_store_on_program(spoil_after_check_value);
    TEST_ASSERT_FALSE(mains_calibration_write(1100000, 5, 1100000, 5));
    hw_sim_store_on_program(NULL);
    assert_mains_calibration(HW_CALIBRATION_CALIBRATED, "a failed write uncalibrated the readings");
    assert_in_use(MAINS_CHANNEL_VOLTAGE, 1020000, 10);
    assert_in_use(MAINS_CHANNEL_CURRENT, 1030000, 20);
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_a_write_whose_read_back_raises_a_flash_error_changes_nothing_in_use(void)
{
    programs_seen = 0u;
    hw_sim_store_on_program(fail_reads_after_check_value);
    TEST_ASSERT_FALSE(mains_calibration_write(1100000, 5, 1100000, 5));
    hw_sim_store_on_program(NULL);
    hw_sim_store_inject_read_error(false);
    assert_mains_calibration(HW_CALIBRATION_UNCALIBRATED, "a failed write marked readings calibrated");
    assert_in_use(MAINS_CHANNEL_CURRENT, MAINS_GAIN_UNITY_PPM, 0);

    TEST_ASSERT_TRUE(mains_calibration_write(1020000, 10, 1030000, 20));
    programs_seen = 0u;
    hw_sim_store_on_program(fail_reads_after_check_value);
    TEST_ASSERT_FALSE(mains_calibration_write(1100000, 5, 1100000, 5));
    hw_sim_store_on_program(NULL);
    hw_sim_store_inject_read_error(false);
    assert_mains_calibration(HW_CALIBRATION_CALIBRATED, "a failed write uncalibrated the readings");
    assert_in_use(MAINS_CHANNEL_VOLTAGE, 1020000, 10);
    assert_in_use(MAINS_CHANNEL_CURRENT, 1030000, 20);
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());
}

/* What a reading taken during a write found, at each program step: the seam's
 * state, and the whole of what was in use, taken once. */
static hw_calibration_state_t seen_state[4];
static mains_correction_t seen_voltage[4];
static mains_calibration_t seen_whole[4];
static unsigned readings_taken;

static void read_during_write(void)
{
    if (readings_taken < 4u) {
        seen_state[readings_taken] = hw_sensor_read(HW_SENSOR_MAINS_CURRENT).calibration;
        seen_whole[readings_taken] = mains_calibration_now();
        seen_voltage[readings_taken] = seen_whole[readings_taken].correction[MAINS_CHANNEL_VOLTAGE];
        readings_taken++;
    }
}

static void assert_whole(const mains_calibration_t *expected, const mains_calibration_t *seen,
                         const char *message)
{
    TEST_ASSERT_EQUAL_INT_MESSAGE(expected->state, seen->state, message);
    for (unsigned channel = 0u; channel < (unsigned)MAINS_CHANNEL_COUNT; channel++) {
        TEST_ASSERT_EQUAL_INT32_MESSAGE(expected->correction[channel].gain_ppm,
                                        seen->correction[channel].gain_ppm, message);
        TEST_ASSERT_EQUAL_INT32_MESSAGE(expected->correction[channel].offset_codes,
                                        seen->correction[channel].offset_codes, message);
    }
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_a_reading_taken_while_a_write_is_in_progress_keeps_the_previous_values_and_state(void)
{
    /* Uncalibrated before the write. */
    readings_taken = 0u;
    hw_sim_store_on_program(read_during_write);
    TEST_ASSERT_TRUE(mains_calibration_write(1100000, 5, 1100000, 5));
    hw_sim_store_on_program(NULL);
    TEST_ASSERT_EQUAL_UINT(2u, readings_taken);
    for (unsigned i = 0u; i < readings_taken; i++) {
        TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_UNCALIBRATED, seen_state[i]);
        TEST_ASSERT_EQUAL_INT32(MAINS_GAIN_UNITY_PPM, seen_voltage[i].gain_ppm);
        TEST_ASSERT_EQUAL_INT32(0, seen_voltage[i].offset_codes);
    }

    /* Calibrated, with the first write's values, before the second. */
    readings_taken = 0u;
    hw_sim_store_on_program(read_during_write);
    TEST_ASSERT_TRUE(mains_calibration_write(1200000, 9, 1200000, 9));
    hw_sim_store_on_program(NULL);
    TEST_ASSERT_EQUAL_UINT(2u, readings_taken);
    for (unsigned i = 0u; i < readings_taken; i++) {
        TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_CALIBRATED, seen_state[i]);
        TEST_ASSERT_EQUAL_INT32(1100000, seen_voltage[i].gain_ppm);
        TEST_ASSERT_EQUAL_INT32(5, seen_voltage[i].offset_codes);
    }
    assert_in_use(MAINS_CHANNEL_VOLTAGE, 1200000, 9);
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C1: A test of the firmware's reading path for the two mains measurement channels, run on the simulated build and on the emulated machine, where the record is written by the target image's own write function rather than placed in the emulated flash, fails if any of these holds on either: a reading ignores a stored gain or a stored offset; the offset is applied to the root-mean-square rather than to each sample before it; a restart loses the stored values, whether the simulated build's restart or the emulated machine's reset; a start with no record does not mark both mains readings uncalibrated; a start with a verified record, or the first reading after a write whose verification passed, is not corrected by the stored values and marked calibrated; a write whose verification fails, by a check value that does not match or by a flash read error, changes the values or calibration state in use; a reading taken while a write is in progress does not keep the previous values and state. Out of scope are the values, which the bring-up calibration measures, and the channels' accuracy figures.
void test_what_a_reading_takes_into_use_is_one_writes_values_and_state_whole(void)
{
    /* Calibrated with one write's values, so the state and every correction of
     * the next write differ from them. */
    TEST_ASSERT_TRUE(mains_calibration_write(1100000, 5, 1150000, -7));
    const mains_calibration_t before = mains_calibration_now();
    const mains_calibration_t expected_before = {
        { { 1150000, -7 }, { 1100000, 5 } }, HW_CALIBRATION_CALIBRATED
    };
    assert_whole(&expected_before, &before, "the first write is not what is in use");

    /* At every step of a write that verifies, what a reading takes is the
     * previous write's values and state, all of them. */
    readings_taken = 0u;
    hw_sim_store_on_program(read_during_write);
    TEST_ASSERT_TRUE(mains_calibration_write(1200000, 9, 1250000, -11));
    hw_sim_store_on_program(NULL);
    TEST_ASSERT_EQUAL_UINT(2u, readings_taken);
    for (unsigned i = 0u; i < readings_taken; i++) {
        assert_whole(&before, &seen_whole[i], "a reading during the write mixed two writes");
    }

    /* What a reading took before the write is its own copy: the write did not
     * reach into it, and what is in use now is the new write's, all of it. */
    assert_whole(&expected_before, &before, "the write changed a copy a reading already held");
    const mains_calibration_t after = mains_calibration_now();
    const mains_calibration_t expected_after = {
        { { 1250000, -11 }, { 1200000, 9 } }, HW_CALIBRATION_CALIBRATED
    };
    assert_whole(&expected_after, &after, "the verified write did not take effect whole");

    /* And a write that fails its verification leaves the whole of it as it was. */
    programs_seen = 0u;
    hw_sim_store_on_program(spoil_after_check_value);
    TEST_ASSERT_FALSE(mains_calibration_write(900000, 1, 900000, 1));
    hw_sim_store_on_program(NULL);
    const mains_calibration_t failed = mains_calibration_now();
    assert_whole(&expected_after, &failed, "a failed write changed part of what is in use");
}

/* --- C2: the mains channels are read through the seam ------------------------- */

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
void test_the_simulated_build_returns_the_value_a_test_sets_for_each_mains_channel(void)
{
    hw_sim_set_sensor(HW_SENSOR_MAINS_VOLTAGE, HW_READING_VALID, 230145);
    hw_sim_set_sensor(HW_SENSOR_MAINS_CURRENT, HW_READING_VALID, 4870);

    hw_reading_t voltage = hw_sensor_read(HW_SENSOR_MAINS_VOLTAGE);
    hw_reading_t current = hw_sensor_read(HW_SENSOR_MAINS_CURRENT);
    TEST_ASSERT_EQUAL_INT(HW_READING_VALID, voltage.status);
    TEST_ASSERT_EQUAL_INT32(230145, voltage.value_milli);
    TEST_ASSERT_EQUAL_INT(HW_READING_VALID, current.status);
    TEST_ASSERT_EQUAL_INT32(4870, current.value_milli);

    /* Each control step reads what was set for that step, not the first figure. */
    hw_sim_set_sensor(HW_SENSOR_MAINS_VOLTAGE, HW_READING_VALID, 229001);
    hw_sim_advance_millis(10u);
    voltage = hw_sensor_read(HW_SENSOR_MAINS_VOLTAGE);
    TEST_ASSERT_EQUAL_INT32(229001, voltage.value_milli);
    TEST_ASSERT_EQUAL_INT32(4870, hw_sensor_read(HW_SENSOR_MAINS_CURRENT).value_milli);

    /* Each status can be stood up, as on every other channel. */
    hw_sim_set_sensor(HW_SENSOR_MAINS_CURRENT, HW_READING_FAILED, 4870);
    current = hw_sensor_read(HW_SENSOR_MAINS_CURRENT);
    TEST_ASSERT_EQUAL_INT(HW_READING_FAILED, current.status);
    TEST_ASSERT_EQUAL_INT32(0, current.value_milli);
}

/*
 * How far a root-mean-square over the window can sit from the sine's own, from
 * the window not holding a whole number of cycles. For a sine sampled at
 * phase steps of delta, the mean square over N samples is A^2/2 times
 * (1 - cos(phase) sin(N delta) / (N sin delta)), so the root-mean-square's
 * relative error is at most half of |sin(N delta) / (N sin delta)|. One code of
 * rounding in the root and half a thousandth in the output are added.
 */
static double window_tolerance_milli(mains_channel_t channel, double frequency_hz, double rms_milli)
{
    const double delta = 2.0 * PI * frequency_hz / SAMPLE_RATE_HZ;
    const double relative = 0.5 * fabs(sin((double)WINDOW * delta) / ((double)WINDOW * sin(delta)));
    return rms_milli * relative + milli_per_code(channel) + 0.5;
}

static void assert_sine_rms(mains_channel_t channel, double frequency_hz, double amplitude_codes,
                            double phase)
{
    int32_t samples[WINDOW];
    for (size_t i = 0u; i < WINDOW; i++) {
        samples[i] = (int32_t)lround(amplitude_codes *
                                     sin(2.0 * PI * frequency_hz * (double)i / SAMPLE_RATE_HZ +
                                         phase));
    }
    const double true_rms_milli = amplitude_codes / sqrt(2.0) * milli_per_code(channel);
    const int32_t reading = reading_of(channel, samples, WINDOW, &DRAWN_SCALE);
    const double tolerance = window_tolerance_milli(channel, frequency_hz, true_rms_milli);
    /* The tolerance is a few tenths of a percent at most, so it cannot pass a
     * reading that took another window or another scale. */
    TEST_ASSERT_TRUE(tolerance < 0.002 * true_rms_milli);
    TEST_ASSERT_TRUE_MESSAGE(fabs((double)reading - true_rms_milli) <= tolerance,
                             "the reading is not the root-mean-square of the window");
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
void test_the_reading_is_the_root_mean_square_of_a_100_ms_window_at_50_and_60_hz(void)
{
    /* 230 V and 4.8 A, the supply and a heater's draw, and at several phases,
     * since where the window starts in the cycle is not under anyone's control. */
    const double volts_peak_codes = 230000.0 * sqrt(2.0) / milli_per_code(MAINS_CHANNEL_VOLTAGE);
    const double amps_peak_codes = 4800.0 * sqrt(2.0) / milli_per_code(MAINS_CHANNEL_CURRENT);
    const double phases[] = { 0.0, 0.7, 1.9, 3.1 };

    for (size_t p = 0u; p < sizeof phases / sizeof phases[0]; p++) {
        assert_sine_rms(MAINS_CHANNEL_VOLTAGE, 50.0, volts_peak_codes, phases[p]);
        assert_sine_rms(MAINS_CHANNEL_VOLTAGE, 60.0, volts_peak_codes, phases[p]);
        assert_sine_rms(MAINS_CHANNEL_CURRENT, 50.0, amps_peak_codes, phases[p]);
        assert_sine_rms(MAINS_CHANNEL_CURRENT, 60.0, amps_peak_codes, phases[p]);
    }
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
void test_the_window_is_the_samples_of_100_ms_and_the_scale_is_the_boards_drawn_scale(void)
{
    /* 390 whole samples at 256 us each lie in 100 ms; 391 do not. */
    TEST_ASSERT_TRUE((double)WINDOW / SAMPLE_RATE_HZ <= 0.1);
    TEST_ASSERT_TRUE((double)(WINDOW + 1u) / SAMPLE_RATE_HZ > 0.1);

    /* A steady half-scale code reads as half the channel's full scale. */
    int32_t samples[WINDOW];
    for (size_t i = 0u; i < WINDOW; i++) {
        samples[i] = (i % 2u) == 0u ? 4194304 : -4194304;
    }
    TEST_ASSERT_EQUAL_INT32(720600,
                            reading_of(MAINS_CHANNEL_VOLTAGE, samples, WINDOW, &DRAWN_SCALE));
    TEST_ASSERT_EQUAL_INT32(18750,
                            reading_of(MAINS_CHANNEL_CURRENT, samples, WINDOW, &DRAWN_SCALE));

    /* A window of no samples, or more than the window holds, is not a reading. */
    int32_t untouched = 12345;
    TEST_ASSERT_FALSE(mains_rms_milli(MAINS_CHANNEL_VOLTAGE, samples, 0u, &DRAWN_SCALE, &untouched));
    TEST_ASSERT_FALSE(
        mains_rms_milli(MAINS_CHANNEL_VOLTAGE, samples, WINDOW + 1u, &DRAWN_SCALE, &untouched));
    TEST_ASSERT_EQUAL_INT32(12345, untouched);
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C2: Each of the two mains channels is a sensor channel of the hardware seam that every implementation answers, and its reading is the root-mean-square of the chip's samples over the 100 ms just elapsed, refreshed every control step, in millivolts and milliamps. A test fails if a reading is not refreshed every control step, if the simulated build does not return the value a test sets for each channel. An emulation test fails if the target image, reading the emulated chip on the SPI port and pins the main board's pin allocation record gives, does not return the root-mean-square of the alternating samples the emulated chip presents on each channel at both 50 Hz and 60 Hz, if that value differs from the one the host build's correction and root-mean-square compute from the same samples and record, if the channel does not report absent until a full 100 ms of samples exists after start, or if the channel is not reported failed when the chip does not answer. Out of scope: the channels' accuracy figures, which the board's error-budget record carries, and the plant model's electrical side, which the first increment builds.
void test_a_window_holding_a_sample_outside_the_chips_code_range_gives_no_reading(void)
{
    /* The chip's extreme codes, at the largest gain and offset the span allows,
     * still give a reading: the refusal is of codes the chip cannot produce. */
    static int32_t samples[WINDOW];
    const mains_correction_t widest = { MAINS_GAIN_LIMIT_PPM, -MAINS_OFFSET_LIMIT_CODES };
    square_wave(samples, -1, 8388607);
    int32_t rms_milli = 0;
    TEST_ASSERT_TRUE(mains_rms_milli(MAINS_CHANNEL_VOLTAGE, samples, WINDOW, &widest, &rms_milli));
    TEST_ASSERT_TRUE(rms_milli > 0);

    /* One code past the chip's range at either end, anywhere in the window, and
     * there is no reading: such a sample was not produced by the chip, and a
     * reading made from it would not be one. Large enough codes would also carry
     * the sum of squares past 64 bits. */
    const int32_t outside[] = { MAINS_CODE_MAX + 1, MAINS_CODE_MIN - 1, INT32_MAX, INT32_MIN };
    const size_t at[] = { 0u, WINDOW / 2u, WINDOW - 1u };
    for (size_t o = 0u; o < sizeof outside / sizeof outside[0]; o++) {
        for (size_t a = 0u; a < sizeof at / sizeof at[0]; a++) {
            square_wave(samples, 0, 1000000);
            samples[at[a]] = outside[o];
            int32_t untouched = 12345;
            TEST_ASSERT_FALSE(
                mains_rms_milli(MAINS_CHANNEL_VOLTAGE, samples, WINDOW, &widest, &untouched));
            TEST_ASSERT_FALSE(
                mains_rms_milli(MAINS_CHANNEL_CURRENT, samples, WINDOW, &DRAWN_SCALE, &untouched));
            TEST_ASSERT_EQUAL_INT32(12345, untouched);
        }
    }
}

/* --- C3: a record that fails verification is treated as absent ---------------- */

/* Write a record through the write function and leave the machine restarted on it. */
static void store_a_verified_record(void)
{
    TEST_ASSERT_TRUE(mains_calibration_write(1010000, 40, 1020000, -40));
    hw_sim_reset();
    TEST_ASSERT_EQUAL_INT(HW_STORE_VERIFIED, hw_calibration_store_state());
}

static void assert_treated_as_absent(void)
{
    assert_mains_calibration(HW_CALIBRATION_UNCALIBRATED,
                             "a record that fails verification left the readings calibrated");
    assert_in_use(MAINS_CHANNEL_VOLTAGE, MAINS_GAIN_UNITY_PPM, 0);
    assert_in_use(MAINS_CHANNEL_CURRENT, MAINS_GAIN_UNITY_PPM, 0);
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_record_altered_to_other_plausible_values_is_not_applied(void)
{
    store_a_verified_record();

    /* 1.010 becomes 1.011 and 40 codes become 41: values just as plausible as
     * the ones written, with the check value left as it was. */
    uint8_t *record = hw_sim_store();
    put_word(&record[AT_VOLTAGE_GAIN], 1011000u);
    put_word(&record[AT_CURRENT_OFFSET], (uint32_t)-41);
    hw_sim_reset();

    assert_treated_as_absent();
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_record_of_another_layout_version_is_not_applied(void)
{
    store_a_verified_record();

    uint8_t *record = hw_sim_store();
    put_word(&record[AT_LAYOUT], get_word(&record[AT_LAYOUT]) + 1u);
    reseal(record);
    hw_sim_reset();
    assert_treated_as_absent();
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_record_of_another_type_is_not_applied(void)
{
    store_a_verified_record();

    uint8_t *record = hw_sim_store();
    put_word(&record[AT_TYPE], get_word(&record[AT_TYPE]) ^ 0x00010000u);
    reseal(record);
    hw_sim_reset();
    assert_treated_as_absent();
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_record_of_another_length_is_not_applied(void)
{
    store_a_verified_record();

    uint8_t *record = hw_sim_store();
    put_word(&record[AT_LENGTH], 32u);
    reseal(record);
    hw_sim_reset();
    assert_treated_as_absent();
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_record_whose_check_word_padding_is_not_zeros_is_not_applied(void)
{
    /* The check value covers the first word only, so the padding after it can
     * change and the check value still match: a set bit, as a corrupted word
     * would carry, and an erased tail, as a word not finished would leave. */
    const size_t padding[] = { AT_CHECK + 4u, MAINS_RECORD_BYTES - 1u };
    const uint8_t values[] = { 0x01u, 0xFFu };

    for (size_t p = 0u; p < sizeof padding / sizeof padding[0]; p++) {
        for (size_t v = 0u; v < sizeof values / sizeof values[0]; v++) {
            hw_sim_store_erase_all();
            hw_sim_reset();
            store_a_verified_record();

            uint8_t *record = hw_sim_store();
            record[padding[p]] = values[v];
            hw_sim_reset();
            assert_treated_as_absent();
        }
    }
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_write_cut_off_before_its_check_value_leaves_a_record_that_is_not_applied(void)
{
    /* Over a verified record, so the cut write has a previous one to lose. */
    store_a_verified_record();

    hw_sim_store_cut_after(1);
    TEST_ASSERT_FALSE(mains_calibration_write(1100000, 1, 1100000, 1));
    hw_sim_store_cut_after(-1);
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());

    hw_sim_reset();
    assert_treated_as_absent();

    /* The values of the cut write did reach the store; only the check value did not. */
    TEST_ASSERT_EQUAL_UINT32(1100000u, get_word(&hw_sim_store()[AT_VOLTAGE_GAIN]));
    TEST_ASSERT_EQUAL_UINT32(0xFFFFFFFFu, get_word(&hw_sim_store()[AT_CHECK]));
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_record_whose_check_value_matches_but_whose_values_are_outside_the_span_is_not_applied(void)
{
    /* The edge of the span verifies and is applied, so the refusals below are
     * the span's and not a refusal of every large value. */
    TEST_ASSERT_TRUE(mains_calibration_write(MAINS_GAIN_LIMIT_PPM, -MAINS_OFFSET_LIMIT_CODES,
                                             -MAINS_GAIN_LIMIT_PPM, MAINS_OFFSET_LIMIT_CODES));
    hw_sim_reset();
    TEST_ASSERT_EQUAL_INT(HW_STORE_VERIFIED, hw_calibration_store_state());
    assert_in_use(MAINS_CHANNEL_VOLTAGE, MAINS_GAIN_LIMIT_PPM, -MAINS_OFFSET_LIMIT_CODES);

    /* One past the span in a gain, then in an offset, each laid down with a
     * check value that matches: intact, but beyond what the integer arithmetic
     * is bounded for, so it fails verification like any record that does not
     * verify. */
    const struct {
        unsigned at;
        int32_t value;
    } beyond[] = {
        { AT_VOLTAGE_GAIN, MAINS_GAIN_LIMIT_PPM + 1 },
        { AT_CURRENT_GAIN, -MAINS_GAIN_LIMIT_PPM - 1 },
        { AT_VOLTAGE_OFFSET, -MAINS_OFFSET_LIMIT_CODES - 1 },
        { AT_CURRENT_OFFSET, MAINS_OFFSET_LIMIT_CODES + 1 },
    };
    for (size_t i = 0u; i < sizeof beyond / sizeof beyond[0]; i++) {
        hw_sim_store_erase_all();
        store_a_verified_record();
        uint8_t *record = hw_sim_store();
        put_word(&record[beyond[i].at], (uint32_t)beyond[i].value);
        reseal(record);

        mains_correction_t untouched[MAINS_CHANNEL_COUNT] = { { 7, 7 }, { 7, 7 } };
        TEST_ASSERT_EQUAL_INT(MAINS_RECORD_FAILED, mains_record_verify(record, untouched));
        TEST_ASSERT_EQUAL_INT32(7, untouched[MAINS_CHANNEL_VOLTAGE].gain_ppm);
        TEST_ASSERT_EQUAL_INT32(7, untouched[MAINS_CHANNEL_CURRENT].offset_codes);

        hw_sim_reset();
        assert_treated_as_absent();
    }
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_record_whose_read_raises_a_flash_error_is_not_applied(void)
{
    store_a_verified_record();

    hw_sim_store_inject_read_error(true);
    hw_sim_restart();
    hw_sim_store_inject_read_error(false);

    assert_treated_as_absent();
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_start_with_a_failing_record_marks_the_readings_exactly_as_a_start_with_no_record(void)
{
    hw_sensor_channel_t mains[] = { HW_SENSOR_MAINS_VOLTAGE, HW_SENSOR_MAINS_CURRENT };
    hw_reading_t with_none[2][3];
    hw_reading_t with_failing[2][3];
    const hw_reading_status_t statuses[3] = { HW_READING_ABSENT, HW_READING_FAILED,
                                              HW_READING_VALID };

    hw_sim_reset();
    for (size_t c = 0u; c < 2u; c++) {
        for (size_t s = 0u; s < 3u; s++) {
            hw_sim_set_sensor(mains[c], statuses[s], 1234);
            with_none[c][s] = hw_sensor_read(mains[c]);
        }
    }
    const mains_correction_t none_voltage =
        mains_calibration_now().correction[MAINS_CHANNEL_VOLTAGE];

    store_a_verified_record();
    hw_sim_store()[AT_CURRENT_GAIN] ^= 0x10u;
    hw_sim_reset();
    for (size_t c = 0u; c < 2u; c++) {
        for (size_t s = 0u; s < 3u; s++) {
            hw_sim_set_sensor(mains[c], statuses[s], 1234);
            with_failing[c][s] = hw_sensor_read(mains[c]);
        }
    }

    for (size_t c = 0u; c < 2u; c++) {
        for (size_t s = 0u; s < 3u; s++) {
            TEST_ASSERT_EQUAL_INT(with_none[c][s].status, with_failing[c][s].status);
            TEST_ASSERT_EQUAL_INT32(with_none[c][s].value_milli, with_failing[c][s].value_milli);
            TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_UNCALIBRATED, with_none[c][s].calibration);
            TEST_ASSERT_EQUAL_INT(with_none[c][s].calibration, with_failing[c][s].calibration);
        }
    }
    const mains_correction_t failing_voltage =
        mains_calibration_now().correction[MAINS_CHANNEL_VOLTAGE];
    TEST_ASSERT_EQUAL_INT32(none_voltage.gain_ppm, failing_voltage.gain_ppm);
    TEST_ASSERT_EQUAL_INT32(none_voltage.offset_codes, failing_voltage.offset_codes);
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_the_seam_reports_absent_verified_and_failed_verification(void)
{
    hw_sim_reset();
    TEST_ASSERT_EQUAL_INT(HW_STORE_ABSENT, hw_calibration_store_state());

    TEST_ASSERT_TRUE(mains_calibration_write(1001000, 0, 999000, 0));
    TEST_ASSERT_EQUAL_INT(HW_STORE_VERIFIED, hw_calibration_store_state());
    hw_sim_reset();
    TEST_ASSERT_EQUAL_INT(HW_STORE_VERIFIED, hw_calibration_store_state());

    hw_sim_store()[AT_CHECK] ^= 0x01u;
    hw_sim_reset();
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());

    /* A write whose own verification fails reports failed, from verified. */
    TEST_ASSERT_TRUE(mains_calibration_write(1001000, 0, 999000, 0));
    programs_seen = 0u;
    hw_sim_store_on_program(spoil_after_check_value);
    TEST_ASSERT_FALSE(mains_calibration_write(1002000, 0, 998000, 0));
    hw_sim_store_on_program(NULL);
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());

    /* A write refused for values outside the span writes nothing and reports
     * nothing new. */
    hw_sim_store_erase_all();
    hw_sim_reset();
    TEST_ASSERT_FALSE(mains_calibration_write(MAINS_GAIN_LIMIT_PPM + 1, 0, 1000000, 0));
    TEST_ASSERT_FALSE(mains_calibration_write(1000000, 0, 1000000, -MAINS_OFFSET_LIMIT_CODES - 1));
    TEST_ASSERT_EQUAL_INT(HW_STORE_ABSENT, hw_calibration_store_state());
    TEST_ASSERT_EQUAL_UINT32(0xFFFFFFFFu, get_word(&hw_sim_store()[AT_TYPE]));
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C3: The calibration record is verified intact before it is applied, by a check value over its contents independent of whether its values look plausible, and the seam reports the store's verification state as absent, verified or failed verification. A test fails if any of these holds: a record altered so that its values stay within plausible range is applied; a record of another layout version is applied; a write cut off before its check value is written leaves a record that is applied; a record whose read raises a flash error is applied; a start with a failing record does not mark the mains readings uncalibrated exactly as a start with no record does; the seam does not report absent with no record, verified with a record that passes, and failed verification with a record that fails or a write whose own verification fails; a failed-verification state does not end, without a restart, when a later write verifies. Out of scope: the store's use for stored profiles and presets, which the protocol increment builds.
void test_a_failed_verification_ends_without_a_restart_when_a_later_write_verifies(void)
{
    store_a_verified_record();
    hw_sim_store()[AT_VOLTAGE_OFFSET] ^= 0x02u;
    hw_sim_reset();
    TEST_ASSERT_EQUAL_INT(HW_STORE_FAILED_VERIFICATION, hw_calibration_store_state());

    TEST_ASSERT_TRUE(mains_calibration_write(1003000, 3, 1004000, 4));

    TEST_ASSERT_EQUAL_INT(HW_STORE_VERIFIED, hw_calibration_store_state());
    assert_mains_calibration(HW_CALIBRATION_CALIBRATED, "the later write did not take effect");
    assert_in_use(MAINS_CHANNEL_CURRENT, 1004000, 4);
}

/* --- C4: every other channel reports not applicable --------------------------- */

static void assert_others_not_applicable(void)
{
    const hw_reading_status_t statuses[3] = { HW_READING_ABSENT, HW_READING_FAILED,
                                              HW_READING_VALID };

    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        if (channel == (unsigned)HW_SENSOR_MAINS_VOLTAGE ||
            channel == (unsigned)HW_SENSOR_MAINS_CURRENT) {
            continue;
        }
        for (size_t s = 0u; s < 3u; s++) {
            hw_sim_set_sensor((hw_sensor_channel_t)channel, statuses[s], 500);
            TEST_ASSERT_EQUAL_INT_MESSAGE(
                HW_CALIBRATION_NOT_APPLICABLE,
                hw_sensor_read((hw_sensor_channel_t)channel).calibration,
                "a channel without a stored calibration reported a calibration state");
        }
    }
    TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_NOT_APPLICABLE,
                          hw_sensor_read((hw_sensor_channel_t)HW_SENSOR_CHANNEL_COUNT).calibration);
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C4: The calibration state is reported alongside the reading's absent, failed or valid status and is not derived from it. A test, in both the simulated build and the emulated machine, fails if any sensor channel other than the two mains channels reports a calibration state other than not applicable, whatever its status, or if a mains reading whose status is absent or failed does not carry the calibration state the store gives it. Out of scope: how a consumer acts on the state, which the increments that read it decide.
void test_every_channel_but_the_mains_channels_reports_not_applicable_whatever_its_status(void)
{
    /* With the store absent, so the mains channels are uncalibrated... */
    hw_sim_reset();
    assert_others_not_applicable();

    /* ...and with a verified record, so they are calibrated: neither moves the
     * other channels. */
    TEST_ASSERT_TRUE(mains_calibration_write(1000500, 0, 1000500, 0));
    assert_others_not_applicable();
}

/// SOL-FW-MAINS-CHANNELS-APPLY-STORED-GAIN-AND-OFFSET.C4: The calibration state is reported alongside the reading's absent, failed or valid status and is not derived from it. A test, in both the simulated build and the emulated machine, fails if any sensor channel other than the two mains channels reports a calibration state other than not applicable, whatever its status, or if a mains reading whose status is absent or failed does not carry the calibration state the store gives it. Out of scope: how a consumer acts on the state, which the increments that read it decide.
void test_a_mains_reading_absent_or_failed_carries_the_calibration_state_the_store_gives_it(void)
{
    const hw_reading_status_t statuses[3] = { HW_READING_ABSENT, HW_READING_FAILED,
                                              HW_READING_VALID };
    const hw_sensor_channel_t mains[2] = { HW_SENSOR_MAINS_VOLTAGE, HW_SENSOR_MAINS_CURRENT };

    hw_sim_reset();
    for (size_t c = 0u; c < 2u; c++) {
        for (size_t s = 0u; s < 3u; s++) {
            hw_sim_set_sensor(mains[c], statuses[s], 0);
            hw_reading_t reading = hw_sensor_read(mains[c]);
            TEST_ASSERT_EQUAL_INT(statuses[s], reading.status);
            TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_UNCALIBRATED, reading.calibration);
        }
    }

    TEST_ASSERT_TRUE(mains_calibration_write(1000500, 0, 1000500, 0));
    for (size_t c = 0u; c < 2u; c++) {
        for (size_t s = 0u; s < 3u; s++) {
            hw_sim_set_sensor(mains[c], statuses[s], 0);
            hw_reading_t reading = hw_sensor_read(mains[c]);
            TEST_ASSERT_EQUAL_INT(statuses[s], reading.status);
            TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_CALIBRATED, reading.calibration);
        }
    }
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_window_is_stuck_only_when_every_sample_is_equal(void)
{
    const int32_t flat[] = { 17400, 17400, 17400, 17400 };
    const int32_t one_apart[] = { 17400, 17400, 17401, 17400 };
    const int32_t last_apart[] = { 5, 5, 5, 6 };
    const int32_t alternating[] = { 0, 17400, 0, -17400 };
    const int32_t zeros[] = { 0, 0, 0 };

    TEST_ASSERT_TRUE(mains_window_in_doubt(flat, 4u));
    TEST_ASSERT_TRUE(mains_window_in_doubt(zeros, 3u));
    /* A single sample cannot show any variation. */
    TEST_ASSERT_TRUE(mains_window_in_doubt(flat, 1u));
    TEST_ASSERT_FALSE(mains_window_in_doubt(one_apart, 4u));
    TEST_ASSERT_FALSE(mains_window_in_doubt(last_apart, 4u));
    TEST_ASSERT_FALSE(mains_window_in_doubt(alternating, 4u));
    /* Only the first `count` samples are the window. */
    TEST_ASSERT_TRUE(mains_window_in_doubt(one_apart, 2u));
    TEST_ASSERT_FALSE(mains_window_in_doubt(one_apart, 3u));
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_window_is_out_of_range_when_any_sample_sits_at_a_code_limit(void)
{
    int32_t window[] = { 100, -2000, 30000, -400, 5 };

    TEST_ASSERT_FALSE(mains_window_in_doubt(window, 5u));
    for (size_t at = 0u; at < 5u; at++) {
        const int32_t kept = window[at];
        window[at] = MAINS_CODE_MAX;
        TEST_ASSERT_TRUE(mains_window_in_doubt(window, 5u));
        window[at] = MAINS_CODE_MIN;
        TEST_ASSERT_TRUE(mains_window_in_doubt(window, 5u));
        window[at] = MAINS_CODE_MAX - 1;
        TEST_ASSERT_FALSE(mains_window_in_doubt(window, 5u));
        window[at] = MAINS_CODE_MIN + 1;
        TEST_ASSERT_FALSE(mains_window_in_doubt(window, 5u));
        window[at] = kept;
    }
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_window_with_no_samples_judges_nothing_and_the_rms_reading_is_unchanged(void)
{
    const int32_t flat[] = { 1000, 1000, 1000, 1000 };
    int32_t before = 0;
    int32_t after = 0;

    TEST_ASSERT_FALSE(mains_window_in_doubt(flat, 0u));
    TEST_ASSERT_FALSE(mains_window_in_doubt(NULL, 4u));
    /* The judgement reads nothing the reading is made from: a flat window still has
     * its root-mean-square, as it had before the judgement existed. */
    TEST_ASSERT_TRUE(mains_window_in_doubt(flat, 4u));
    TEST_ASSERT_TRUE(mains_rms_milli(MAINS_CHANNEL_CURRENT, flat, 4u, &DRAWN_SCALE, &before));
    TEST_ASSERT_TRUE(mains_rms_milli(MAINS_CHANNEL_CURRENT, flat, 4u, &DRAWN_SCALE, &after));
    TEST_ASSERT_EQUAL_INT32(before, after);
    TEST_ASSERT_TRUE(before > 0);
}

/* The samples a window of `cycles` whole cycles holds, with a sine of `rms_ma`
 * and a constant offset of `offset_ma`, and on the positive half of each cycle
 * a half-wave path of `half_ma` root-mean-square, which peaks at twice that. */
static size_t window_of(int32_t samples[WINDOW], size_t cycles, double rms_ma, double half_ma,
                        double offset_ma)
{
    const size_t count = (size_t)(SAMPLE_RATE_HZ * (double)cycles / 50.0);
    const double codes_per_ma = HALF_SCALE_CODES / CURRENT_FULL_SCALE_MILLI;

    for (size_t i = 0u; i < count; i++) {
        const double wave = sin(2.0 * PI * 50.0 * (double)i / SAMPLE_RATE_HZ);
        double ma = rms_ma * sqrt(2.0) * wave + offset_ma;
        if (wave > 0.0) {
            ma += 2.0 * half_ma * wave;
        }
        samples[i] = (int32_t)lround(ma * codes_per_ma);
    }
    return count;
}

static int32_t about_mean(const int32_t *samples, size_t count)
{
    int32_t rms_milli = 0;
    TEST_ASSERT_TRUE(mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, samples, count,
                                                &DRAWN_SCALE, &rms_milli));
    return rms_milli;
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C2: The draw is judged on a mean-removed reading, the one the switch-on checks use, so detection does not depend on calibration
void test_an_offset_is_removed_from_the_over_cycles_reading_and_not_from_the_100_ms_one(void)
{
    static int32_t samples[WINDOW];
    const size_t count = window_of(samples, 4u, 55.0, 0.0, 330.0);

    TEST_ASSERT_INT32_WITHIN(2, 55, about_mean(samples, count));
    /* The seam's 100 ms reading keeps what the stored offset leaves in it. */
    int32_t plain = 0;
    TEST_ASSERT_TRUE(mains_rms_milli(MAINS_CHANNEL_CURRENT, samples, count, &DRAWN_SCALE, &plain));
    TEST_ASSERT_INT32_WITHIN(3, 335, plain);
    const mains_correction_t stored = { MAINS_GAIN_UNITY_PPM,
                                        (int32_t)lround(330.0 * HALF_SCALE_CODES /
                                                        CURRENT_FULL_SCALE_MILLI) };
    TEST_ASSERT_TRUE(mains_rms_milli(MAINS_CHANNEL_CURRENT, samples, count, &stored, &plain));
    TEST_ASSERT_INT32_WITHIN(2, 55, plain);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C2: The draw is judged on a mean-removed reading, the one the switch-on checks use, so detection does not depend on calibration
void test_the_failed_paths_clear_the_trip_over_an_offset_of_330_ma(void)
{
    static int32_t samples[WINDOW];
    const int32_t idle = about_mean(samples, window_of(samples, 4u, 55.0, 0.0, 330.0));
    const struct {
        double sine_ma;
        double half_ma;
        int32_t at_least;
    } cases[] = {
        { 55.0, 2700.0, 2000 }, /* a half-wave 2.7 A path: about 2.08 A */
        { 2055.0, 0.0, 1990 },  /* a 2.0 A leak */
        { 225.0, 0.0, 165 },    /* a 170 mA valve over the 55 mA idle current */
        { 115.0, 0.0, 58 },     /* 60 mA, which an offset left in would hide */
    };

    for (size_t i = 0u; i < sizeof cases / sizeof cases[0]; i++) {
        const size_t count =
            window_of(samples, 4u, cases[i].sine_ma, cases[i].half_ma, 330.0);
        TEST_ASSERT_TRUE(about_mean(samples, count) - idle >= cases[i].at_least);
        TEST_ASSERT_TRUE(about_mean(samples, count) - idle >= 50);
    }
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C2: The draw is judged on a mean-removed reading, the one the switch-on checks use, so detection does not depend on calibration
void test_the_reading_about_the_mean_refuses_what_the_root_mean_square_refuses(void)
{
    static int32_t samples[WINDOW];
    const size_t count = window_of(samples, 4u, 55.0, 0.0, 0.0);
    int32_t untouched = 12345;

    TEST_ASSERT_FALSE(mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, samples, 0u,
                                                 &DRAWN_SCALE, &untouched));
    TEST_ASSERT_FALSE(mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, samples, WINDOW + 1u,
                                                 &DRAWN_SCALE, &untouched));
    TEST_ASSERT_FALSE(mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, NULL, count, &DRAWN_SCALE,
                                                 &untouched));
    samples[count / 2u] = MAINS_CODE_MAX + 1;
    TEST_ASSERT_FALSE(mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, samples, count,
                                                 &DRAWN_SCALE, &untouched));
    TEST_ASSERT_EQUAL_INT32(12345, untouched);

    /* The widest correction the span allows, over the whole code range, still
     * gives the reading: the sum of squares stays inside 64 bits. */
    const mains_correction_t widest = { MAINS_GAIN_LIMIT_PPM, -MAINS_OFFSET_LIMIT_CODES };
    square_wave(samples, -1, 8388607);
    int32_t rms_milli = 0;
    TEST_ASSERT_TRUE(mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, samples, WINDOW, &widest,
                                                &rms_milli));
    TEST_ASSERT_INT32_WITHIN(2, 150000, rms_milli);
}

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_an_offset_is_removed_from_the_over_cycles_reading_and_not_from_the_100_ms_one);
    RUN_TEST(test_the_failed_paths_clear_the_trip_over_an_offset_of_330_ma);
    RUN_TEST(test_the_reading_about_the_mean_refuses_what_the_root_mean_square_refuses);
    RUN_TEST(test_a_reading_is_corrected_by_the_stored_gain);
    RUN_TEST(test_a_reading_is_corrected_by_the_stored_offset);
    RUN_TEST(test_the_offset_is_applied_to_each_sample_before_the_root_mean_square);
    RUN_TEST(test_a_start_with_no_record_marks_both_mains_readings_uncalibrated);
    RUN_TEST(test_a_restart_keeps_the_stored_values_and_a_start_with_a_verified_record_is_calibrated);
    RUN_TEST(test_the_first_reading_after_a_verified_write_is_corrected_and_calibrated_without_a_restart);
    RUN_TEST(test_a_write_whose_check_value_does_not_match_changes_nothing_in_use);
    RUN_TEST(test_a_write_whose_read_back_raises_a_flash_error_changes_nothing_in_use);
    RUN_TEST(test_a_reading_taken_while_a_write_is_in_progress_keeps_the_previous_values_and_state);
    RUN_TEST(test_what_a_reading_takes_into_use_is_one_writes_values_and_state_whole);
    RUN_TEST(test_the_simulated_build_returns_the_value_a_test_sets_for_each_mains_channel);
    RUN_TEST(test_the_reading_is_the_root_mean_square_of_a_100_ms_window_at_50_and_60_hz);
    RUN_TEST(test_the_window_is_the_samples_of_100_ms_and_the_scale_is_the_boards_drawn_scale);
    RUN_TEST(test_a_window_holding_a_sample_outside_the_chips_code_range_gives_no_reading);
    RUN_TEST(test_a_record_altered_to_other_plausible_values_is_not_applied);
    RUN_TEST(test_a_record_of_another_layout_version_is_not_applied);
    RUN_TEST(test_a_record_of_another_type_is_not_applied);
    RUN_TEST(test_a_record_of_another_length_is_not_applied);
    RUN_TEST(test_a_record_whose_check_word_padding_is_not_zeros_is_not_applied);
    RUN_TEST(test_a_write_cut_off_before_its_check_value_leaves_a_record_that_is_not_applied);
    RUN_TEST(test_a_record_whose_check_value_matches_but_whose_values_are_outside_the_span_is_not_applied);
    RUN_TEST(test_a_record_whose_read_raises_a_flash_error_is_not_applied);
    RUN_TEST(test_a_start_with_a_failing_record_marks_the_readings_exactly_as_a_start_with_no_record);
    RUN_TEST(test_the_seam_reports_absent_verified_and_failed_verification);
    RUN_TEST(test_a_failed_verification_ends_without_a_restart_when_a_later_write_verifies);
    RUN_TEST(test_every_channel_but_the_mains_channels_reports_not_applicable_whatever_its_status);
    RUN_TEST(test_a_mains_reading_absent_or_failed_carries_the_calibration_state_the_store_gives_it);
    RUN_TEST(test_a_window_is_stuck_only_when_every_sample_is_equal);
    RUN_TEST(test_a_window_is_out_of_range_when_any_sample_sits_at_a_code_limit);
    RUN_TEST(test_a_window_with_no_samples_judges_nothing_and_the_rms_reading_is_unchanged);
    return UNITY_END();
}
