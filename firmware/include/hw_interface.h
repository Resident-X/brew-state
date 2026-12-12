/*
 * The hardware seam.
 *
 * This header is the only vocabulary the control logic has for reaching
 * hardware. It declares free functions rather than a struct of function
 * pointers or a class with virtual methods, so that every call through the
 * seam resolves to a direct call at link time and no implementation is bound
 * while the program runs.
 *
 * Nothing here names a vendor type. There is no HAL handle, no CMSIS register
 * definition and no build-system-injected macro in any signature, so a
 * translation unit that includes this header carries no dependency on the
 * target microcontroller and this header compiles against a freestanding C
 * compiler with no vendor include path present.
 *
 * Exactly one implementation is linked into any given build, selected by which
 * build environment is being built. Peripheral bring-up -- clock configuration,
 * interrupt registration, DMA setup -- is the job of the implementation and of
 * the entry point, not of this interface: these are the operations the control
 * logic itself invokes.
 */
#ifndef HW_INTERFACE_H
#define HW_INTERFACE_H

#include <stdbool.h>
#include <stdint.h>

/*
 * The machine's actuation channels. They are the same channels the plant model
 * responds to, so they are named in one place that neither seam owns rather
 * than enumerated again here.
 */
#include "machine_actuation.h"

/*
 * Sensor channels the control logic can read.
 *
 * The set is what a reading can be taken of, not what a given machine has
 * fitted. A channel no instrument is wired to is still enumerated here and
 * answers -- it answers that nothing is there, which is a different sentence
 * from a sample that was attempted and could not be trusted, and the status
 * below is where that difference is carried. Enumerating only the fitted
 * channels would put that difference in the vocabulary instead, where a
 * consumer could not ask the question at all.
 */
typedef enum {
    HW_SENSOR_BREW_TEMPERATURE = 0,
    HW_SENSOR_STEAM_TEMPERATURE,
    HW_SENSOR_BREW_PRESSURE,
    HW_SENSOR_STEAM_PRESSURE,
    /*
     * The rate water moves through the brew path. It is a channel of this seam
     * rather than a figure taken from the plant model deliberately: the model
     * answers what the pump was commanded to move, and what a meter placed in
     * the path reports is a separate thing that may disagree with it. Reading
     * the commanded figure as though it were the measured one would make that
     * disagreement unobservable, which is the whole reason a meter would be
     * fitted.
     */
    HW_SENSOR_FLOW,
    /*
     * Whether the steam control knob is turned, as the microswitch behind it
     * reports it. It is a channel of this seam beside the analogue ones rather
     * than folded into one of them, because what it answers is a different
     * kind of question -- not how much of a quantity there is, but whether a
     * thing is so -- and a switch smuggled into a continuous channel as two
     * agreed-upon values would be a channel whose consumers each had to know
     * which two.
     *
     * It reports that a draw has been asked for and nothing about its size:
     * the wand is a mechanical valve opened by hand, and the switch closes at
     * some point in the knob's travel that nobody has characterised. A
     * consumer wanting a rate has to get it from somewhere else, and there is
     * nowhere else on this machine.
     */
    HW_SENSOR_STEAM_KNOB,
    /*
     * The supply voltage and the current the machine draws from it, as the
     * isolated mains measurement chip reports them: in millivolts and
     * milliamps, each the root-mean-square of the chip's samples over the
     * 100 ms just elapsed. A single sample of an alternating quantity is not a
     * reading of it, so each reports absent until a full window of samples
     * exists after start. They are the two channels a stored gain and offset
     * are applied to, and so the two whose reading carries a calibration state
     * other than not applicable.
     */
    HW_SENSOR_MAINS_VOLTAGE,
    HW_SENSOR_MAINS_CURRENT,
    HW_SENSOR_CHANNEL_COUNT
} hw_sensor_channel_t;

/*
 * Output channels the control logic can drive: the machine's actuation
 * channels, under the name this seam knows them by. This is another name for
 * the shared set rather than a second copy of it, so a channel added to the
 * machine reaches this seam without anything here being edited.
 */
typedef actuation_channel_t hw_output_channel_t;

/*
 * How far a reading can be trusted.
 *
 * Three answers rather than two, because "no trustworthy sample" covers two
 * conditions a caller can act on differently and a flag cannot tell apart. A
 * channel nothing is fitted to will never report, however long it is waited
 * on, and a channel that sampled and came back untrustworthy may report on the
 * next step. A flag pressed into service for both makes an unfitted instrument
 * indistinguishable from a broken one -- and on a machine where an instrument
 * is optional, that is the difference between a variant built without it and a
 * variant whose wiring has come off.
 *
 * Absent is the zeroth answer so that an implementation which has established
 * nothing about a channel reports the reading it can defend: nothing is there
 * until something says otherwise.
 */
typedef enum {
    HW_READING_ABSENT = 0, /* nothing is fitted to this channel, so none is coming */
    HW_READING_FAILED,     /* a sample was attempted and cannot be trusted */
    HW_READING_VALID       /* a sample was obtained and can be trusted */
} hw_reading_status_t;

/*
 * Whether a stored calibration stands behind a reading.
 *
 * A separate answer from the reading's status, not a fourth status: a reading
 * taken through a channel that has not been calibrated yet is still a valid
 * measurement, of lower known accuracy, and folding the two together would make
 * it read as failed. A channel no stored calibration applies to carries the
 * zeroth answer, so every reading that says nothing about calibration says that
 * none applies. A channel that takes a stored calibration carries the state the
 * store gives it whatever its status, so a consumer can tell an uncalibrated
 * channel from a calibrated one even while it is absent or failed.
 */
typedef enum {
    HW_CALIBRATION_NOT_APPLICABLE = 0, /* no stored calibration applies to this channel */
    HW_CALIBRATION_UNCALIBRATED,       /* one applies, and none is stored and verified */
    HW_CALIBRATION_CALIBRATED          /* one applies, and a verified one is in use */
} hw_calibration_state_t;

/*
 * A sensor reading in thousandths of the channel's unit -- millidegrees Celsius
 * for a temperature channel, millibar for a pressure channel, millilitres per
 * second in thousandths for a flow channel, millivolts and milliamps for the
 * mains channels. `value_milli` carries a measurement only when `status` is
 * HW_READING_VALID; under either other status it is meaningless and the control
 * logic must not use it. It is not a reading of zero, and nothing here ever
 * substitutes a commanded figure for a measured one: a channel that reports
 * nothing reports nothing. `calibration` is reported beside the status and is
 * not derived from it.
 */
typedef struct {
    hw_reading_status_t status;
    int32_t value_milli;
    hw_calibration_state_t calibration;
} hw_reading_t;

/*
 * Whether the stored calibration record verified, as the store last found it:
 * at start, or after the last write. A record that is missing is absent; one
 * that is present and fails its verification -- another layout, a check value
 * that does not match its contents, a read the flash reported as an error -- is
 * failed verification, and is used exactly as an absent one is. The state is
 * reported, not repaired: nothing here rewrites a record that failed, and the
 * state ends only when a later write verifies or the machine restarts.
 */
typedef enum {
    HW_STORE_ABSENT = 0,           /* no record is stored */
    HW_STORE_VERIFIED,             /* the record passed its verification and is in use */
    HW_STORE_FAILED_VERIFICATION   /* a record is stored and did not pass, so none is in use */
} hw_store_state_t;

/*
 * The fault log: records of what was observed when the machine stopped, kept in
 * flash of their own so that they outlast a reset and a loss of mains, and a
 * start counter beside them. Each record is one entry of the log, in order, and
 * is timed by the number of the start it was made in and the seconds since that
 * start: the boards hold no clock that survives power-off.
 *
 * A record states the observation and names no cause. The writing is the log's
 * business: it never changes what the machine does, and a record that cannot be
 * written at once is held and written when the log can take it.
 */
typedef enum {
    HW_FAULT_KIND_FAULT = 1,
    HW_FAULT_KIND_ACKNOWLEDGEMENT = 2
} hw_fault_kind_t;

/* The condition a fault record is of. The two welded-or-bypass outcomes of a
 * draw found in service and of a switch-on refused over the stored baseline
 * share one value, told apart by where they were found; a weld found by the
 * switch-on weld check is a value of its own. */
typedef enum {
    HW_FAULT_NOT_CONFIRMED = 1,
    HW_FAULT_CHECKS_CANNOT_RUN,
    HW_FAULT_LOAD_DRAWS,
    HW_FAULT_WELDED_OR_BYPASS,
    HW_FAULT_SWITCH_ON_WELD
} hw_fault_condition_t;

/* A milliamp field that holds no reading: the checks had none to take. */
/* Written as a literal so that every compiler expands it to the same tokens. */
#define HW_FAULT_NO_READING (-2147483647 - 1)

typedef struct {
    hw_fault_kind_t kind;
    hw_fault_condition_t condition;
    /* Found while the machine was in service, rather than at switch-on. */
    bool in_service;
    int32_t measured_milli;
    int32_t baseline_milli;
    hw_calibration_state_t calibration;
    /* Whether load power was commanded when it was observed. */
    bool load_power_commanded;
} hw_fault_observation_t;

/*
 * Record an observation: it is held, in order, and written by hw_fault_service at
 * the first pass with load power released, which is the only place a record is
 * programmed. A caller that has just released load power is therefore written at
 * its pass's own service; one that has not is written once it does.
 */
void hw_fault_record(const hw_fault_observation_t *observation);

/*
 * Store the contact-open all-off baseline a passing switch-on accepted, with the
 * channel's calibration state, as an entry of the start log. It is held, and
 * hw_fault_service writes it at the first pass at which every output is held
 * commanded off (hw_outputs_commanded_off), load power kept; until then, and
 * while the start log cannot take it, the previous verifying baseline stands.
 */
void hw_fault_baseline_accept(int32_t baseline_milli, hw_calibration_state_t calibration);

/*
 * Run once every pass: finish or start the erase of a log's older sector, which
 * is started only with load power released, and write the entries held, fault
 * records with load power released and start-log entries with every output held
 * commanded off, as the hardware seam reports it. Never waits on the flash.
 */
void hw_fault_service(bool load_power_commanded);

/* The newest entry of the fault log, as the start-up latch reads it. */
typedef struct {
    bool present;   /* the log holds an entry */
    bool verifies;  /* its check value, type and layout version agree; the rest is meaningful only then */
    hw_fault_kind_t kind;
    hw_fault_condition_t condition;
    bool in_service;
} hw_fault_newest_t;

hw_fault_newest_t hw_fault_newest(void);

/* The last accepted baseline: that of the newest start-log entry that verifies and
 * carries one. False when there is none. */
bool hw_fault_last_baseline(int32_t *baseline_milli);

/* This start's number, held from the first pass. */
uint32_t hw_fault_start_number(void);

/*
 * What a channel measuring a thing that is either so or not so reports in
 * `value_milli`.
 *
 * Such a channel carries no continuous quantity, but it is read back through
 * the same reading as every other channel, so it needs a spelling for its two
 * answers rather than a second reading type. Thousandths of the channel's own
 * unit is what this seam already means by `value_milli`, and the unit of a
 * thing that is so is that it is so -- one whole of it, or none.
 *
 * They are the two admissible values and not merely two agreed-upon ones. A
 * discrete channel reporting anything between them has not answered the
 * question it exists to answer: whatever produced it was not the switch, and
 * a consumer reading "mostly so" from a contact that is either made or not has
 * been handed a figure no implementation of this seam is entitled to produce.
 * The distinction is worth keeping separate from HW_READING_VALID, which says
 * a sample was obtained, and from the plausible span a machine declares for
 * the channel, which says what a reading off that machine could be: an
 * implementation can obtain a sample, inside the declared span, that is still
 * not one of the two answers.
 */
#define HW_READING_DISCRETE_CLEAR 0
#define HW_READING_DISCRETE_SET 1000

/*
 * Sample a sensor channel. A channel outside the enumerated set reports
 * HW_READING_ABSENT rather than undefined behaviour: nothing this seam knows of
 * is there to have been sampled.
 */
hw_reading_t hw_sensor_read(hw_sensor_channel_t channel);

/* The verification state of the stored calibration record. */
hw_store_state_t hw_calibration_store_state(void);

/*
 * Drive an output channel at `level_permille` parts per thousand of full scale.
 * Returns false and changes nothing when the channel is out of range, when the
 * level exceeds ACTUATION_FULL_SCALE, or when the implementation cannot drive
 * the channel at all -- a caller must treat a refusal as "the channel is at
 * whatever it was", not as "the channel is off".
 */
bool hw_output_set(hw_output_channel_t channel, uint16_t level_permille);

/*
 * Whether every output channel is held commanded off: the level each was last
 * commanded at, as this layer holds it, is zero. A command that was refused
 * leaves the channel at what it was, so a refused "off" does not count.
 */
bool hw_outputs_commanded_off(void);

/*
 * Milliseconds since the implementation started. Monotonic: successive calls
 * never return a smaller value. Wraps at the width of the type, which callers
 * must handle by comparing differences rather than absolute values.
 */
uint32_t hw_monotonic_millis(void);

/*
 * The proof-of-life output the load-power interlock is held closed by. Load
 * power exists only while rising edges keep arriving, so the caller produces
 * them by raising and lowering this output itself; nothing else drives it. Each
 * phase is held for at least the interlock drive's minimum before it is ended
 * here -- 50 us high, 100 us low -- so a caller that changes it sooner is held
 * until the minimum has passed rather than producing a phase the interlock
 * cannot see. Asking for the level it already has changes nothing.
 */
void hw_proof_of_life_set(bool high);

/*
 * The supply zero-crossing edges seen since start: one falling edge of the
 * board's zero-crossing signal per half-cycle, so two to a mains cycle. It is
 * counted rather than assumed from a nominal supply frequency. Wraps at the
 * width of the type.
 */
uint32_t hw_zero_cross_count(void);

/*
 * The root-mean-square of the aggregate mains current over the last
 * `cycles` whole mains cycles, ending at the latest zero-crossing edge, in
 * milliamps, from the same samples and stored calibration as
 * HW_SENSOR_MAINS_CURRENT, with the mean over those cycles removed, so that an
 * offset left in the samples does not enter it. Absent while that many cycles of edges and samples
 * do not yet exist, or for a count of nothing or more than the samples held;
 * failed when a sample cannot be trusted.
 */
hw_reading_t hw_mains_current_over_cycles(uint32_t cycles);

/*
 * The operator panel's keys, in the order the indication declaration names
 * them, the power key first. Bit n of an indicator word is key n's indicator.
 */
#define HW_PANEL_KEY_POWER 0u
#define HW_PANEL_KEY_COUNT 5u

/* Whether a panel key is down now. A key outside the set is not. */
bool hw_panel_key_down(uint32_t key);

/* Light exactly the indicators whose bits are set, and no other. */
void hw_panel_indicators_set(uint32_t lit);

/* Sound the buzzer, or silence it. */
void hw_buzzer_set(bool sounding);

#endif /* HW_INTERFACE_H */
