/*
 * The switch-on sequence: standby until the power key is pressed, then the
 * checks on the aggregate mains current, ending ready.
 *
 * It is the machine's step. The entry point calls switch_on_step whenever
 * switch_on_due says a pass is owed, and while it runs it is the only writer of
 * the load outputs and the only producer of proof-of-life edges: load power is
 * commanded by raising the proof-of-life output at the end of a pass and
 * lowering it at the start of the next, and removed by no longer doing so.
 *
 * A pass is owed when the control step interval has elapsed, and also as soon
 * as a new zero-crossing edge arrives, so that a heater is switched within the
 * half-cycle the edge belongs to and a pulse is the whole cycles it counts.
 *
 * The sequence is the order
 * DEC-LOAD-POWER-CONFIRMED-AND-WELD-CHECKED-BY-BRIEF-HEATER-COMMANDS states:
 * each heater that may be pulsed is pulsed with load power commanded open, then
 * an all-off reading is taken, load power commanded with every load off, a
 * second all-off reading taken after it has settled, and the heaters pulsed
 * with it open are pulsed again to confirm it. Anything that stops the checks
 * short of ready leaves load power released and every load off.
 *
 * Ready keeps watching: while every load is commanded off, the current over
 * consecutive four-cycle windows is held to the contact-open all-off reading,
 * and a rise of the declared trip over three in a row is a load drawing while
 * commanded off. A reading that is not valid there releases load power as one
 * that cannot be had during the checks does, and so does a zero-crossing
 * reference with no edge for longer than it takes to call it lost.
 *
 * A draw found there releases load power at once. After the settle, three more
 * windows are judged against the same reading: all three showing the trip is
 * welded-or-bypass, shown as contact welded and left by no key; fewer is a load
 * drawing while commanded off. No key does anything meanwhile, and a supply or
 * reading lost then ends in the load drawing.
 *
 * A fault that only an acknowledgement releases survives a reset and a loss of
 * mains: at start the newest entry of the fault log, if it is such a fault not
 * yet acknowledged or does not verify, brings the machine up showing it with
 * load power not commanded, and the service key held for 2 s writes the
 * acknowledgement and returns it to standby. A welded-or-bypass outcome found in
 * this run is left by no key; once restored at start it is left by that hold.
 *
 * At the contact-open all-off reading, before load power is commanded, a reading
 * a trip over the last accepted baseline, or at or above a ceiling declared at
 * bring-up, is refused as that outcome. A weld found by the weld check is
 * recorded and not latched.
 *
 * Every entry into a condition that needs the operator or tells them to
 * disconnect writes one record of what was observed to the fault log
 * (hw_interface.h), after load power is released, and a switch-on that passes its
 * checks stores the contact-open all-off reading it accepted in the start log. A
 * record that cannot be written never changes the state or what the panel shows.
 *
 * The power key returns the machine to standby, load power released, from
 * ready, from the checks and the wait to retry them, from load power not
 * confirmed and from checks that cannot run. A load found drawing while off is
 * left only by holding the service key, and a welded contact by no key; a
 * welded-or-bypass outcome found in this run by none, and once restored at start
 * by the service key held.
 */
#ifndef SWITCH_ON_H
#define SWITCH_ON_H

#include <stdbool.h>
#include <stdint.h>

#include "hw_interface.h"
#include "indication_declaration.h"
#include "indication_render.h"

typedef enum {
    SWITCH_ON_STANDBY = 0,
    /* Load power open: settling before a heater's own all-off reading. */
    SWITCH_ON_OPEN_PULSE_QUIET,
    /* Load power open: a heater pulse and its reading. */
    SWITCH_ON_OPEN_PULSE,
    /* Load power open: the all-off reading the post-close one is held to. */
    SWITCH_ON_OPEN_ALL_OFF,
    /* Load power commanded: settling. */
    SWITCH_ON_SETTLE,
    /* Load power commanded: the all-off reading after settling. */
    SWITCH_ON_CLOSED_ALL_OFF,
    /* Load power commanded: a heater pulse confirming it. */
    SWITCH_ON_CONFIRM_PULSE,
    /* Load power commanded: the all-off reading after a confirming draw, held to
     * the contact-open reading as the post-close one is. */
    SWITCH_ON_CONFIRMED_ALL_OFF,
    SWITCH_ON_READY,
    /* A draw found in service: load power released, every load off, settling
     * before it is judged, then the windows judging it. */
    SWITCH_ON_DRAW_SETTLE,
    SWITCH_ON_DRAW_JUDGE,
    /* No heater drew on confirmation: load power released, every load off, until
     * the retry interval from the release has passed and the whole sequence runs
     * again. */
    SWITCH_ON_RETRY_WAIT,
    /* The checks ended short of ready, each an outcome of its own with load power
     * released and every load off: not confirmed and cannot run left by the
     * power key, a load drawing by the service key held, a weld by neither. */
    SWITCH_ON_NOT_CONFIRMED,
    SWITCH_ON_WELDED,
    /* Found in service, or at switch-on as a reading over the stored baseline or
     * the declared ceiling: every window judged after release still showed the
     * draw, so the contact is welded or the draw passes round it. A restart is
     * the only way out of it. */
    SWITCH_ON_WELDED_OR_BYPASS,
    /* The same outcome found again at start from the fault log: shown as it is,
     * and released by the service key held. */
    SWITCH_ON_WELDED_OR_BYPASS_RESTORED,
    SWITCH_ON_LOAD_DRAWS,
    SWITCH_ON_CANNOT_RUN
} switch_on_state_t;

/* Load power that is not confirmed is retried this long after each release, and
 * reported as not confirmed once this long has passed since the first. */
#define SWITCH_ON_RETRY_INTERVAL_MS 30000u
#define SWITCH_ON_NOT_CONFIRMED_AFTER_MS 600000u

/* The service key held this long acknowledges the fault shown. */
#define SWITCH_ON_ACKNOWLEDGE_HOLD_MS 2000u

/* The two heaters, in the order they are pulsed. */
#define SWITCH_ON_HEATER_COUNT 2u

typedef struct {
    switch_on_state_t state;
    const indication_table_t *indication;
    indication_render_t render;

    /* The pass last run: when, and the zero-crossing edges it had seen. */
    bool stepped;
    uint32_t last_step_millis;
    uint32_t seen_edges;
    uint32_t last_edge_millis;

    /* The power key as sampled, and as it stands once it has held still. A
     * press counts only after the key has been seen released. */
    bool key_sample;
    uint32_t key_sample_millis;
    bool key_seen_released;

    /* The service key, watched from when a fault to acknowledge is shown: as
     * sampled, since when, and whether it has been released since then. */
    bool service_sample;
    uint32_t service_sample_millis;
    bool service_seen_released;

    /* The heater being checked, which were pulsed with load power open, and the
     * edge or time the present wait began at. */
    uint32_t heater;
    bool pulsed_open[SWITCH_ON_HEATER_COUNT];
    /* Confirming with the heaters not pulsed open, after those did not draw. */
    bool unchecked_pass;
    bool heater_on;
    uint32_t mark_edges;
    uint32_t mark_millis;

    /* The readings a pulse and the post-close check are held to, in mA. */
    int32_t pulse_baseline_milli;
    int32_t open_all_off_milli;
    int32_t closed_all_off_milli;

    /* Whether the contact-open all-off reading has been taken in this run, and
     * the calibration state it carried. */
    bool baseline_known;
    hw_calibration_state_t baseline_calibration;

    /* The reading taken in the pass being run, if one was, for whatever record
     * the pass ends in. */
    bool reading_valid;
    int32_t reading_milli;

    /* The windows watched while ready that showed the trip, in a row, or of
     * those judged after release the number that showed it; how many have been
     * judged; the channel's calibration state at the last reading judged, and at the
     * reading that found a load drawing. */
    uint32_t windows_drawing;
    uint32_t windows_judged;
    hw_calibration_state_t reading_calibration;
    hw_calibration_state_t draw_calibration;

    bool load_power;

    /* The time of the pass being run, the last release for want of a confirming
     * draw, and the first of them since the press. */
    uint32_t pass_millis;
    uint32_t release_millis;
    bool unconfirmed;
    uint32_t first_release_millis;
} switch_on_t;

/*
 * Come up in standby: every load off, no proof of life, nothing shown. `table`
 * is the indication table the conditions are shown from and must outlive the
 * state.
 */
void switch_on_init(switch_on_t *machine, const indication_table_t *table);

/* Whether a pass is owed now. */
bool switch_on_due(const switch_on_t *machine);

/* One pass of the machine. */
void switch_on_step(switch_on_t *machine);

#endif /* SWITCH_ON_H */
