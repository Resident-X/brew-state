#include "mains_calibration.h"

#include <stdatomic.h>
#include <string.h>

#include "nv_store.h"

/*
 * Each channel's scale as the board is drawn, as a fraction whose denominator
 * is the chip's half-scale code count, 2^23: the full-scale input in the
 * channel's thousandths, so a code times the numerator over the denominator is
 * that code in millivolts or milliamps.
 *
 * The chip's full-scale input is 1.2 V over its programmable gain (TI SBASA56,
 * equation 10).
 *
 * Current: the 1 milliohm shunt R105 on channel 0 at gain 32 is 37.5 mV of full
 * scale, so 37.5 A, 37500 mA.
 *
 * Voltage: the divider R601 to R603 (three 300 kilohm) over R604 (750 ohm) on
 * channel 1 at gain 1 divides by 1201, so 1.2 V of full scale is 1441.2 V,
 * 1441200 mV. The input loading the board's error budget counts is an error of
 * the drawn scale, which the calibration removes, not part of it.
 */
#define MAINS_HALF_SCALE_CODES 8388608
static const int64_t full_scale_milli[MAINS_CHANNEL_COUNT] = {
    37500,  /* MAINS_CHANNEL_CURRENT */
    1441200 /* MAINS_CHANNEL_VOLTAGE */
};

/* Where each field sits in the record, in bytes from its start. */
#define RECORD_AT_TYPE 0u
#define RECORD_AT_LENGTH 4u
#define RECORD_AT_LAYOUT 8u
#define RECORD_AT_CORRECTIONS 12u /* gain then offset, for each channel in turn */
#define RECORD_AT_CHECK MAINS_RECORD_WORD_BYTES
#define RECORD_ERASED 0xFFu

static void put_word(uint8_t *at, uint32_t value)
{
    at[0] = (uint8_t)(value & 0xFFu);
    at[1] = (uint8_t)((value >> 8) & 0xFFu);
    at[2] = (uint8_t)((value >> 16) & 0xFFu);
    at[3] = (uint8_t)((value >> 24) & 0xFFu);
}

static uint32_t get_word(const uint8_t *at)
{
    return (uint32_t)at[0] | ((uint32_t)at[1] << 8) | ((uint32_t)at[2] << 16) |
           ((uint32_t)at[3] << 24);
}

/* The check value: CRC-32 as IEEE 802.3 defines it, reflected, over `length` bytes. */
static uint32_t check_value(const uint8_t *data, size_t length)
{
    uint32_t crc = 0xFFFFFFFFu;

    for (size_t i = 0u; i < length; i++) {
        crc ^= data[i];
        for (unsigned bit = 0u; bit < 8u; bit++) {
            crc = (crc & 1u) != 0u ? (crc >> 1) ^ 0xEDB88320u : crc >> 1;
        }
    }
    return crc ^ 0xFFFFFFFFu;
}

/*
 * Whether a gain and offset lie in the span the integer arithmetic is bounded
 * for: a code in the chip's range less an offset of up to 2^23, times a gain of up to
 * four, squared and summed over a window, stays inside 64 bits. A record whose
 * check value matches but whose values lie outside it is malformed, not
 * implausible, and fails verification like any record that does not verify.
 */
static bool correction_in_span(const mains_correction_t *correction)
{
    return correction->gain_ppm >= -MAINS_GAIN_LIMIT_PPM &&
           correction->gain_ppm <= MAINS_GAIN_LIMIT_PPM &&
           correction->offset_codes >= -MAINS_OFFSET_LIMIT_CODES &&
           correction->offset_codes <= MAINS_OFFSET_LIMIT_CODES;
}

bool mains_record_encode(const mains_correction_t corrections[MAINS_CHANNEL_COUNT],
                         uint8_t record[MAINS_RECORD_BYTES])
{
    for (unsigned channel = 0u; channel < (unsigned)MAINS_CHANNEL_COUNT; channel++) {
        if (!correction_in_span(&corrections[channel])) {
            return false;
        }
    }

    memset(record, 0, MAINS_RECORD_BYTES);
    put_word(&record[RECORD_AT_TYPE], MAINS_RECORD_TYPE);
    put_word(&record[RECORD_AT_LENGTH], MAINS_RECORD_BYTES);
    put_word(&record[RECORD_AT_LAYOUT], MAINS_RECORD_LAYOUT_VERSION);
    for (unsigned channel = 0u; channel < (unsigned)MAINS_CHANNEL_COUNT; channel++) {
        uint8_t *at = &record[RECORD_AT_CORRECTIONS + 8u * channel];
        put_word(at, (uint32_t)corrections[channel].gain_ppm);
        put_word(at + 4u, (uint32_t)corrections[channel].offset_codes);
    }
    put_word(&record[RECORD_AT_CHECK], check_value(record, MAINS_RECORD_WORD_BYTES));
    return true;
}

mains_record_state_t mains_record_verify(const uint8_t record[MAINS_RECORD_BYTES],
                                         mains_correction_t corrections[MAINS_CHANNEL_COUNT])
{
    bool erased = true;
    for (size_t i = 0u; i < MAINS_RECORD_BYTES; i++) {
        if (record[i] != RECORD_ERASED) {
            erased = false;
            break;
        }
    }
    if (erased) {
        return MAINS_RECORD_ABSENT;
    }

    if (get_word(&record[RECORD_AT_CHECK]) != check_value(record, MAINS_RECORD_WORD_BYTES)) {
        return MAINS_RECORD_FAILED;
    }
    /* The rest of the check value's word is written as zeros; a word left part
     * erased is not one the write finished. */
    for (size_t i = RECORD_AT_CHECK + 4u; i < MAINS_RECORD_BYTES; i++) {
        if (record[i] != 0u) {
            return MAINS_RECORD_FAILED;
        }
    }
    if (get_word(&record[RECORD_AT_TYPE]) != MAINS_RECORD_TYPE ||
        get_word(&record[RECORD_AT_LENGTH]) != MAINS_RECORD_BYTES ||
        get_word(&record[RECORD_AT_LAYOUT]) != MAINS_RECORD_LAYOUT_VERSION) {
        return MAINS_RECORD_FAILED;
    }

    mains_correction_t read[MAINS_CHANNEL_COUNT];
    for (unsigned channel = 0u; channel < (unsigned)MAINS_CHANNEL_COUNT; channel++) {
        const uint8_t *at = &record[RECORD_AT_CORRECTIONS + 8u * channel];
        read[channel].gain_ppm = (int32_t)get_word(at);
        read[channel].offset_codes = (int32_t)get_word(at + 4u);
        if (!correction_in_span(&read[channel])) {
            return MAINS_RECORD_FAILED;
        }
    }
    for (unsigned channel = 0u; channel < (unsigned)MAINS_CHANNEL_COUNT; channel++) {
        corrections[channel] = read[channel];
    }
    return MAINS_RECORD_VERIFIED;
}

/* `numerator` over a positive `denominator`, rounded half away from zero. */
static int64_t divide_rounded(int64_t numerator, int64_t denominator)
{
    if (numerator >= 0) {
        return (numerator + denominator / 2) / denominator;
    }
    return -((-numerator + denominator / 2) / denominator);
}

/* The integer nearest the square root of `value`. */
static uint64_t root_rounded(uint64_t value)
{
    uint64_t root = 0u;
    uint64_t bit = (uint64_t)1u << 62;

    while (bit > value) {
        bit >>= 2;
    }
    while (bit != 0u) {
        if (value >= root + bit) {
            value -= root + bit;
            root = (root >> 1) + bit;
        } else {
            root >>= 1;
        }
        bit >>= 2;
    }
    /* What is left is value - root^2; past root the nearer integer is root + 1. */
    return value > root ? root + 1u : root;
}

int64_t mains_corrected_codes(int32_t code, const mains_correction_t *correction)
{
    const int64_t centred = (int64_t)code - (int64_t)correction->offset_codes;
    return divide_rounded(centred * (int64_t)correction->gain_ppm, MAINS_GAIN_UNITY_PPM);
}

bool mains_window_in_doubt(const int32_t *samples, size_t count)
{
    if (samples == NULL || count == 0u) {
        return false;
    }
    bool stuck = true;
    for (size_t i = 0u; i < count; i++) {
        if (samples[i] <= MAINS_CODE_MIN || samples[i] >= MAINS_CODE_MAX) {
            return true;
        }
        stuck = stuck && samples[i] == samples[0];
    }
    return stuck;
}

bool mains_rms_milli(mains_channel_t channel, const int32_t *samples, size_t count,
                     const mains_correction_t *correction, int32_t *rms_milli)
{
    if ((unsigned)channel >= (unsigned)MAINS_CHANNEL_COUNT || samples == NULL || count == 0u ||
        count > MAINS_WINDOW_SAMPLES || correction == NULL || !correction_in_span(correction) ||
        rms_milli == NULL) {
        return false;
    }
    for (size_t i = 0u; i < count; i++) {
        if (samples[i] < MAINS_CODE_MIN || samples[i] > MAINS_CODE_MAX) {
            return false;
        }
    }

    uint64_t sum_of_squares = 0u;
    for (size_t i = 0u; i < count; i++) {
        const int64_t corrected = mains_corrected_codes(samples[i], correction);
        sum_of_squares += (uint64_t)(corrected * corrected);
    }
    const uint64_t rms_codes = root_rounded(sum_of_squares / (uint64_t)count);
    *rms_milli = (int32_t)divide_rounded((int64_t)rms_codes * full_scale_milli[channel],
                                         MAINS_HALF_SCALE_CODES);
    return true;
}

/*
 * What is in use, held as two complete copies with one of them current. A write
 * fills the copy not in use and then switches to it with a single store, so a
 * reading taken at any point before that store -- the write still erasing,
 * programming or verifying -- finds the previous values and state whole, and one
 * taken after it finds the new ones whole. The copy is filled before the switch
 * is made: a release fence stands between them, so neither the compiler nor the
 * core may make the switch visible before the copy's contents (on the target it
 * is a data memory barrier).
 */
/* Before the first start, both copies stand at the drawn scale, uncalibrated:
 * nothing has been read, so nothing calibrated can be in use. */
static mains_calibration_t in_use[2] = {
    { { { MAINS_GAIN_UNITY_PPM, 0 }, { MAINS_GAIN_UNITY_PPM, 0 } }, HW_CALIBRATION_UNCALIBRATED },
    { { { MAINS_GAIN_UNITY_PPM, 0 }, { MAINS_GAIN_UNITY_PPM, 0 } }, HW_CALIBRATION_UNCALIBRATED },
};
static volatile uint32_t current;
static volatile hw_store_state_t store_state;

/* A reader preempted across two complete writes could find the copy it chose
 * refilled; that cannot happen, since a write erases and programs flash, which
 * takes far longer than one reading. */
static void take_into_use(const mains_correction_t corrections[MAINS_CHANNEL_COUNT],
                          hw_calibration_state_t state)
{
    const uint32_t next = (current + 1u) & 1u;

    for (unsigned channel = 0u; channel < (unsigned)MAINS_CHANNEL_COUNT; channel++) {
        in_use[next].correction[channel] = corrections[channel];
    }
    in_use[next].state = state;
    atomic_thread_fence(memory_order_release);
    current = next;
}

static const mains_correction_t drawn_scale[MAINS_CHANNEL_COUNT] = {
    { MAINS_GAIN_UNITY_PPM, 0 },
    { MAINS_GAIN_UNITY_PPM, 0 },
};

void mains_calibration_start(void)
{
    uint8_t record[MAINS_RECORD_BYTES];
    mains_correction_t stored[MAINS_CHANNEL_COUNT];

    take_into_use(drawn_scale, HW_CALIBRATION_UNCALIBRATED);
    if (!nv_store_read(0u, record, sizeof record)) {
        store_state = HW_STORE_FAILED_VERIFICATION;
        return;
    }
    switch (mains_record_verify(record, stored)) {
    case MAINS_RECORD_ABSENT:
        store_state = HW_STORE_ABSENT;
        return;
    case MAINS_RECORD_VERIFIED:
        take_into_use(stored, HW_CALIBRATION_CALIBRATED);
        store_state = HW_STORE_VERIFIED;
        return;
    case MAINS_RECORD_FAILED:
        break;
    }
    store_state = HW_STORE_FAILED_VERIFICATION;
}

mains_calibration_t mains_calibration_now(void)
{
    const uint32_t at = current & 1u;
    atomic_thread_fence(memory_order_acquire);
    return in_use[at];
}

hw_store_state_t mains_calibration_store_state(void)
{
    return store_state;
}

bool mains_calibration_write(int32_t voltage_gain_ppm, int32_t voltage_offset_codes,
                             int32_t current_gain_ppm, int32_t current_offset_codes)
{
    mains_correction_t given[MAINS_CHANNEL_COUNT];
    mains_correction_t read_back[MAINS_CHANNEL_COUNT];
    uint8_t record[MAINS_RECORD_BYTES];
    uint8_t stored[MAINS_RECORD_BYTES];

    given[MAINS_CHANNEL_VOLTAGE].gain_ppm = voltage_gain_ppm;
    given[MAINS_CHANNEL_VOLTAGE].offset_codes = voltage_offset_codes;
    given[MAINS_CHANNEL_CURRENT].gain_ppm = current_gain_ppm;
    given[MAINS_CHANNEL_CURRENT].offset_codes = current_offset_codes;
    if (!mains_record_encode(given, record)) {
        return false;
    }

    /* The sector is erased before it is programmed, so a write that fails
     * leaves the previous values in use until a restart but no stored record:
     * the next start finds the record failed or absent and is uncalibrated.
     * The values and their word first, the check value's word last. Each step
     * is attempted only if the one before it completed, and whatever happened,
     * what decides the outcome is the record read back. */
    if (nv_store_erase() && nv_store_program(0u, record, MAINS_RECORD_WORD_BYTES)) {
        (void)nv_store_program(MAINS_RECORD_WORD_BYTES, &record[MAINS_RECORD_WORD_BYTES],
                               MAINS_RECORD_WORD_BYTES);
    }

    if (!nv_store_read(0u, stored, sizeof stored) ||
        mains_record_verify(stored, read_back) != MAINS_RECORD_VERIFIED ||
        memcmp(stored, record, sizeof record) != 0) {
        store_state = HW_STORE_FAILED_VERIFICATION;
        return false;
    }

    take_into_use(read_back, HW_CALIBRATION_CALIBRATED);
    store_state = HW_STORE_VERIFIED;
    return true;
}
