/*
 * Test and entry-point control surface for the simulated hardware
 * implementation.
 *
 * The control logic never includes this header -- it sees only hw_interface.h.
 * This is what lets a host build stand a sensor reading up, advance the clock
 * and read back what was driven, without the control logic knowing that its
 * hardware is simulated.
 *
 * This is not a plant model. Readings are whatever a caller last set; nothing
 * here relates a drive level to a future temperature. The plant model and its
 * physics are a separate deliverable.
 */
#ifndef HW_SIM_H
#define HW_SIM_H

#include <stdbool.h>
#include <stdint.h>

#include "hw_interface.h"
#include "nv_store.h"

/*
 * Return every channel to its power-on condition: every sensor channel absent,
 * no drive, clock at zero. Absent rather than failed, because a harness that
 * has stood nothing up has established that nothing is there rather than that
 * a sample was tried.
 *
 * It is also the simulated restart: the backing store behind the seam keeps its
 * contents across it, and the stored calibration record is read and verified
 * again exactly as a start of the target does. Any fault injected into the store
 * below is withdrawn first.
 */
void hw_sim_reset(void);

/*
 * The simulated restart as hw_sim_reset() performs it, keeping the faults
 * injected into the store below, so a start can be made against a store whose
 * read raises an error.
 */
void hw_sim_restart(void);

/*
 * The simulated backing store behind the seam.
 *
 * It behaves as the target's flash does where that shows: erasing sets every
 * byte to 0xFF, and programming can only clear bits, so a word programmed twice
 * without an erase between holds neither value. hw_sim_store() hands the bytes
 * themselves to a suite that wants to alter a stored record in place, and
 * hw_sim_store_erase_all() returns the store to the state it is in before
 * anything was ever written.
 */
#define HW_SIM_STORE_BYTES 4096u

/* The calibration region's bytes, and any region's: the logs are two sectors of
 * NV_STORE_SECTOR_BYTES each. */
uint8_t *hw_sim_store(void);
uint8_t *hw_sim_region(nv_store_region_t region);

/* Return every region to the state it is in before anything was ever written. */
void hw_sim_store_erase_all(void);

/* Make every subsequent read of the store raise an error, as the target's flash
 * does on a partly programmed word, until withdrawn. */
void hw_sim_store_inject_read_error(bool failing);

/*
 * Let only `programs` more program operations complete; every one after them
 * writes nothing and reports failure, as a write cut off by losing power does.
 * A negative count withdraws the cut.
 */
void hw_sim_store_cut_after(int32_t programs);

/*
 * The program operation after `programs` more complete ones is cut off part-way:
 * half its word is written, the flash reports a read of that word as an error,
 * and the operation reports failure. A negative count withdraws it.
 */
void hw_sim_store_tear_after(int32_t programs);

/*
 * How many polls an erase started later reports as running before it ends; the
 * default is one. A restart while an erase runs leaves its sector partly erased.
 */
void hw_sim_store_erase_polls(uint32_t polls);

/* The next erase that ends reports done and leaves the last slot of its sector as it
 * was, as an erase that did not take every cell would. */
void hw_sim_store_erase_leaves_last_slot(void);
bool hw_sim_store_erase_running(void);

/* The reads, programs and whole-region erases made on the store while an erase
 * ran: the target's flash stalls them for as long as it runs. */
uint32_t hw_sim_store_accesses_during_erase(void);

/* Call `hook` after every program operation, so a suite can take a reading
 * while a write is in progress. NULL withdraws it. */
void hw_sim_store_on_program(void (*hook)(void));

/*
 * Stand a reading up on a channel, under the status a caller reading it should
 * see. Every status the seam declares can be injected, so a suite can put a
 * channel into each of the conditions a machine can present it in -- nothing
 * fitted, a sample that failed, or a trustworthy figure -- rather than only the
 * last of them and a single catch-all for the rest. The value is kept whatever
 * the status, and reaches a reader only under HW_READING_VALID. An out-of-range
 * channel is ignored.
 *
 * For the two mains channels the value set is the corrected reading: what the
 * target's reading path would report once the stored gain and offset are
 * applied. The calibration state the reading carries is not set here; it comes
 * from the verification of the stored record over the backing store, as on the
 * target.
 */
void hw_sim_set_sensor(hw_sensor_channel_t channel, hw_reading_status_t status,
                       int32_t value_milli);

/* The level last accepted on a channel, or zero for an out-of-range channel. */
uint16_t hw_sim_output(hw_output_channel_t channel);

/* How many times a channel has been driven, including redundant writes of the same level. */
uint32_t hw_sim_output_write_count(hw_output_channel_t channel);

/* Move the simulated monotonic clock forward. It cannot be moved backward. */
void hw_sim_advance_millis(uint32_t delta_millis);

/*
 * Make every subsequent hw_output_set refuse, so a caller can exercise the
 * path where the interface rejects a drive command.
 */
void hw_sim_set_output_refused(bool refused);

/*
 * Make every subsequent hw_output_set on one channel refuse, leaving the rest
 * accepting. An out-of-range channel is ignored.
 *
 * The blanket refusal above cannot produce the condition that matters most to
 * a control law driving more than one channel: one command accepted and
 * another refused, which leaves the machine half-driven in a way neither
 * outcome of the blanket flag reaches. A loop that answers a refusal by
 * commanding its other channels off can only be shown to do so against an
 * interface where those other commands still land -- under the blanket flag
 * they are refused as well, and a channel that stayed where it was is then
 * indistinguishable from one nothing tried to move.
 *
 * The two are independent: a channel refuses when either this or the blanket
 * flag says so, and hw_sim_reset clears both.
 */
void hw_sim_set_output_channel_refused(hw_output_channel_t channel, bool refused);

/* The proof-of-life output's level, and how many times it has risen. */
bool hw_sim_proof_of_life(void);
uint32_t hw_sim_proof_of_life_rises(void);

/* Present one more zero-crossing edge. */
void hw_sim_zero_cross(void);

/*
 * Answer hw_mains_current_over_cycles with `answer`, so a suite can stand a
 * mains current up that depends on what has been driven. NULL withdraws it, and
 * the reading is then absent.
 */
void hw_sim_on_cycles_read(hw_reading_t (*answer)(uint32_t cycles));

/* Hold or release a panel key. A key outside the set is ignored. */
void hw_sim_set_key(uint32_t key, bool down);

/* The indicators last lit, and whether the buzzer is sounding. */
uint32_t hw_sim_indicators(void);
bool hw_sim_buzzer(void);

#endif /* HW_SIM_H */
