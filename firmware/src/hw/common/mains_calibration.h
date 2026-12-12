/*
 * The mains channels' stored calibration, and the arithmetic that applies it.
 *
 * Compiled into every build that implements the hardware seam, so that the
 * per-sample correction, the root-mean-square and the verification of the stored
 * record are one piece of code wherever they run: the host tests exercise it
 * directly, the simulated seam takes its calibration state from it, and the
 * target's reading path computes every mains reading through it. Its arithmetic
 * is integer throughout, so a host and the target compute the same figure from
 * the same samples and the same record.
 *
 * The record is held in a non-volatile store behind the seam (nv_store.h), which
 * each build implements over what it has: a flash sector on the target, a
 * backing array that a simulated restart keeps on the host.
 */
#ifndef MAINS_CALIBRATION_H
#define MAINS_CALIBRATION_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "hw_interface.h"

/* The two channels of the mains measurement chip, in the chip's own order: the
 * shunt is on its channel 0 and the supply voltage divider on its channel 1. */
typedef enum {
    MAINS_CHANNEL_CURRENT = 0,
    MAINS_CHANNEL_VOLTAGE = 1,
    MAINS_CHANNEL_COUNT
} mains_channel_t;

/*
 * The samples one reading is taken over: the whole samples the chip produces in
 * the 100 ms just elapsed. The chip runs from its 8 MHz crystal with the clock
 * divided by 2 and an oversampling ratio of 1024, so a sample every 256 us, and
 * 100 ms holds 390.625 of them; the 390 that lie wholly inside it are taken.
 */
#define MAINS_WINDOW_SAMPLES 390u

/*
 * One channel's correction: a gain in millionths, 1000000 being the channel's
 * scale as the board is drawn, and an offset in the chip's output codes. A
 * sample is corrected as (code - offset) * gain before it is squared, so an
 * offset left in the samples is removed before it can add into the
 * root-mean-square.
 */
typedef struct {
    int32_t gain_ppm;
    int32_t offset_codes;
} mains_correction_t;

/* The correction that leaves a channel at the scale the board is drawn to. */
#define MAINS_GAIN_UNITY_PPM 1000000

/*
 * The span a stored gain and offset may take: the span over which the arithmetic
 * below cannot overflow, not a judgement of which values are plausible. A record
 * outside it is malformed rather than implausible, and is refused like any other
 * record that does not verify.
 */
#define MAINS_GAIN_LIMIT_PPM 4000000
#define MAINS_OFFSET_LIMIT_CODES 8388608

/*
 * The stored record's layout, in two 32-byte words -- the flash word the
 * target's flash programs at once. The first word carries the record's type, its
 * length, its layout version and both channels' gain and offset; the second
 * carries the check value over the first and nothing else. The second is written
 * after the first, so a write cut off part-way leaves a record whose check value
 * is missing and does not verify. The type and length let a later record of
 * another kind share the store without this layout changing.
 */
#define MAINS_RECORD_WORD_BYTES 32u
#define MAINS_RECORD_BYTES (2u * MAINS_RECORD_WORD_BYTES)
#define MAINS_RECORD_TYPE 0x4C41434Du /* "MCAL", read as a little-endian word */
#define MAINS_RECORD_LAYOUT_VERSION 1u

/* The check value a stored record carries, and every other record kept in the
 * store beside it: CRC-32 as IEEE 802.3 defines it, reflected, over `length`
 * bytes. */
uint32_t mains_record_check_value(const uint8_t *data, size_t length);

/* What verifying a stored record found. */
typedef enum {
    MAINS_RECORD_ABSENT = 0, /* every byte is erased: nothing was ever written */
    MAINS_RECORD_VERIFIED,   /* type, length, layout version and check value all agree */
    MAINS_RECORD_FAILED      /* something was written and it does not verify */
} mains_record_state_t;

/*
 * Lay a record out for both channels' corrections, indexed by mains_channel_t.
 * False, writing nothing, for a correction outside the span above.
 */
bool mains_record_encode(const mains_correction_t corrections[MAINS_CHANNEL_COUNT],
                         uint8_t record[MAINS_RECORD_BYTES]);

/*
 * Verify a record read back from the store by its check value, type, length and
 * layout version, and on success give the corrections it carries. Whether the
 * values look plausible plays no part: a record altered to other values that
 * are just as plausible fails here because its check value no longer matches.
 */
mains_record_state_t mains_record_verify(const uint8_t record[MAINS_RECORD_BYTES],
                                         mains_correction_t corrections[MAINS_CHANNEL_COUNT]);

/* One sample corrected by a channel's gain and offset, in the chip's codes. */
int64_t mains_corrected_codes(int32_t code, const mains_correction_t *correction);

/* The codes the chip can produce: its output is a 24-bit two's complement word. */
#define MAINS_CODE_MIN (-8388608)
#define MAINS_CODE_MAX 8388607

/*
 * Whether a window of raw samples cannot be trusted as a reading: stuck, when
 * every sample in it is equal, or out of its range, when any sample sits at the
 * converter's code limit, so that its input is clipped. An empty window, or a
 * missing one, judges nothing. It reads the raw codes and applies no
 * correction, and mains_rms_milli's reading does not depend on it.
 */
bool mains_window_in_doubt(const int32_t *samples, size_t count);

/*
 * The root-mean-square of `count` samples of one channel, each corrected before
 * it is squared, in the seam's thousandths of the channel's unit: millivolts for
 * the voltage channel, milliamps for the current channel, written to `rms_milli`.
 * False, writing nothing, when there is no reading to give: `count` is zero or
 * more than MAINS_WINDOW_SAMPLES, the correction is outside the span above, or a
 * sample lies outside the chip's code range -- not a sample the chip produced,
 * and outside the range the arithmetic is bounded for.
 */
bool mains_rms_milli(mains_channel_t channel, const int32_t *samples, size_t count,
                     const mains_correction_t *correction, int32_t *rms_milli);

/*
 * As mains_rms_milli, with the mean of the corrected samples removed before the
 * root-mean-square, so that a constant offset left in them cancels whether or
 * not the channel is calibrated. It is for a window holding whole mains cycles,
 * where the supply's own wave has no mean.
 */
bool mains_rms_about_mean_milli(mains_channel_t channel, const int32_t *samples, size_t count,
                                const mains_correction_t *correction, int32_t *rms_milli);

/*
 * Read the stored record and take it into use if it verifies. Run at every
 * start: a verified record marks both mains channels calibrated, and a record
 * that is absent or fails leaves them uncalibrated at the drawn scale.
 */
void mains_calibration_start(void);

/*
 * What is in use: both channels' corrections, indexed by mains_channel_t, and
 * the calibration state both mains readings carry.
 */
typedef struct {
    mains_correction_t correction[MAINS_CHANNEL_COUNT];
    hw_calibration_state_t state;
} mains_calibration_t;

/*
 * The whole of what is in use, taken at one instant: the corrections and the
 * state always come from the same write or start, never one from before a write
 * and the other from after it. A reading takes this once and draws both its
 * state and its correction from the copy; there is deliberately no accessor for
 * either part alone.
 */
mains_calibration_t mains_calibration_now(void);

/* The store's verification state, as hw_calibration_store_state() reports it. */
hw_store_state_t mains_calibration_store_state(void);

/*
 * Write both channels' gain and offset to the store, the check value last, then
 * read the record back and verify it. Only a record that verifies and carries
 * exactly the values given is taken into use, and from the next reading on both
 * mains channels are corrected by it and marked calibrated, with no restart. A
 * write that does not verify changes neither the values nor the calibration
 * state in use, and leaves the store reported as failed verification. A reading
 * taken while the write is in progress keeps the values and state in use before
 * it. False when the values are outside the span above (nothing is written then)
 * or the write did not verify.
 *
 * The builder calls it over the debug probe at bring-up, so the target image
 * keeps it although nothing in the image calls it.
 */
bool mains_calibration_write(int32_t voltage_gain_ppm, int32_t voltage_offset_codes,
                             int32_t current_gain_ppm, int32_t current_offset_codes);

#endif /* MAINS_CALIBRATION_H */
