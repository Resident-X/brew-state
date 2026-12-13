#include "switch_on.h"

#include <stddef.h>

#include "control.h"
#include "hw_interface.h"
#include "load_draw_trip.h"
#include "steam_control.h"

/* A pulse is this many whole mains cycles, and every reading taken is over the
 * last few of them. */
#define SWITCH_ON_PULSE_CYCLES 5u
#define SWITCH_ON_READING_CYCLES 4u
#define SWITCH_ON_EDGES_PER_CYCLE 2u

/* A rise this large over the all-off reading is a heater drawing. */
#define SWITCH_ON_DRAW_MILLIAMPS 1000

/* A rise of at least the declared trip over the contact-open all-off reading is
 * a load drawing while commanded off: after load power is commanded, at once,
 * and while it is kept once this many windows in a row show it, so that a
 * single half cycle of conduction, which reaches two of them at most, is not
 * one. The trip is declared data (params/load_draw.declaration) and may only be
 * lowered. */
#define SWITCH_ON_TRIP_CEILING_MILLIAMPS 50
#define SWITCH_ON_DRAW_WINDOWS 3u
/* The windows judged after load power is released on a draw found in service. */
#define SWITCH_ON_JUDGED_WINDOWS 3u
_Static_assert(LOAD_DRAW_TRIP_MILLIAMPS > 0 &&
                   LOAD_DRAW_TRIP_MILLIAMPS <= SWITCH_ON_TRIP_CEILING_MILLIAMPS,
               "the declared load-draw trip is above the ceiling");

#ifdef LOAD_DRAW_CEILING_MILLIAMPS
_Static_assert(LOAD_DRAW_CEILING_MILLIAMPS > 0, "the declared load-draw ceiling is not above zero");
#endif

#define SWITCH_ON_SETTLE_MS 200u
#define SWITCH_ON_KEY_SETTLED_MS 20u
#define SWITCH_ON_EDGE_LOST_MS 25u

#define PULSE_EDGES (SWITCH_ON_PULSE_CYCLES * SWITCH_ON_EDGES_PER_CYCLE)
#define READING_EDGES (SWITCH_ON_READING_CYCLES * SWITCH_ON_EDGES_PER_CYCLE)
/* A heater switched off stops at the next crossing, so an all-off reading
 * begins one edge after the wait does. */
#define QUIET_EDGES (READING_EDGES + 1u)

static const hw_output_channel_t heater_channel[SWITCH_ON_HEATER_COUNT] = {
    ACTUATION_CHANNEL_BREW_HEATER, ACTUATION_CHANNEL_STEAM_HEATER
};
static const hw_sensor_channel_t heater_casting[SWITCH_ON_HEATER_COUNT] = {
    HW_SENSOR_BREW_TEMPERATURE, HW_SENSOR_STEAM_TEMPERATURE
};

static bool all_loads_off(void)
{
    bool accepted = true;

    for (int channel = 0; channel < (int)ACTUATION_CHANNEL_COUNT; channel++) {
        accepted = hw_output_set((hw_output_channel_t)channel, 0u) && accepted;
    }
    return accepted;
}

/* Whether a heater's casting temperature is established and below the trip
 * point of its thermoblock. */
static bool heater_may_be_pulsed(uint32_t heater)
{
    const float trip_c =
        heater == 0u ? CONTROL_PROTECTION_TRIP_C : STEAM_CONTROL_PROTECTION_TRIP_C;
    const hw_reading_t reading = hw_sensor_read(heater_casting[heater]);

    return reading.status == HW_READING_VALID && (float)reading.value_milli < trip_c * 1000.0f;
}

/* The record an entry into `to` from `from` writes, if it writes one: a
 * condition of the needs-you or disconnect class, found at switch-on or in
 * service. A draw found in service is recorded on entering its settle, and its
 * judgement ending in a load drawing is no new entry. */
static bool condition_entered(switch_on_state_t from, switch_on_state_t to,
                              hw_fault_condition_t *condition, bool *in_service)
{
    *in_service = false;
    switch (to) {
    case SWITCH_ON_NOT_CONFIRMED:
        *condition = HW_FAULT_NOT_CONFIRMED;
        return true;
    case SWITCH_ON_CANNOT_RUN:
        *condition = HW_FAULT_CHECKS_CANNOT_RUN;
        *in_service = from == SWITCH_ON_READY;
        return true;
    case SWITCH_ON_LOAD_DRAWS:
        *condition = HW_FAULT_LOAD_DRAWS;
        return from != SWITCH_ON_DRAW_SETTLE && from != SWITCH_ON_DRAW_JUDGE;
    case SWITCH_ON_DRAW_SETTLE:
        *condition = HW_FAULT_LOAD_DRAWS;
        *in_service = true;
        return true;
    case SWITCH_ON_WELDED:
        *condition = HW_FAULT_SWITCH_ON_WELD;
        return true;
    case SWITCH_ON_WELDED_OR_BYPASS:
        *condition = HW_FAULT_WELDED_OR_BYPASS;
        *in_service = from == SWITCH_ON_DRAW_JUDGE;
        return true;
    default:
        return false;
    }
}

/* Stop short of ready in `outcome`: load power released and every load off, and
 * what was observed recorded when this enters a condition that is recorded. */
static void hold_off(switch_on_t *machine, switch_on_state_t outcome)
{
    const switch_on_state_t from = machine->state;
    const bool commanded = machine->load_power;
    hw_fault_condition_t condition = HW_FAULT_NOT_CONFIRMED;
    bool in_service = false;

    machine->load_power = false;
    machine->heater_on = false;
    (void)all_loads_off();
    machine->state = outcome;
    if (from != outcome && condition_entered(from, outcome, &condition, &in_service)) {
        const hw_fault_observation_t observation = {
            HW_FAULT_KIND_FAULT,
            condition,
            in_service,
            machine->reading_valid ? machine->reading_milli : HW_FAULT_NO_READING,
            machine->baseline_known ? machine->open_all_off_milli : HW_FAULT_NO_READING,
            machine->reading_calibration,
            /* Load power not confirmed is the finding that it was commanded and
             * nothing confirmed it, whether the machine has since released it. */
            commanded || outcome == SWITCH_ON_NOT_CONFIRMED
        };
        hw_fault_record(&observation);
    }
}

/* No heater drew on confirmation: released, to be tried again, or reported once
 * the first release is long enough ago. */
static void release_unconfirmed(switch_on_t *machine)
{
    if (!machine->unconfirmed) {
        machine->unconfirmed = true;
        machine->first_release_millis = machine->pass_millis;
    }
    machine->release_millis = machine->pass_millis;
    hold_off(machine, machine->pass_millis - machine->first_release_millis >=
                              SWITCH_ON_NOT_CONFIRMED_AFTER_MS
                          ? SWITCH_ON_NOT_CONFIRMED
                          : SWITCH_ON_RETRY_WAIT);
}

static void wait_from_here(switch_on_t *machine, switch_on_state_t state, uint32_t edges)
{
    machine->state = state;
    machine->mark_edges = edges;
}

/* The mains current over the reading's cycles; holds the machine off in
 * `unread` and returns false when there is no reading to judge by. */
static bool read_current_or(switch_on_t *machine, int32_t *milliamps, switch_on_state_t unread)
{
    const hw_reading_t reading = hw_mains_current_over_cycles(SWITCH_ON_READING_CYCLES);

    if (reading.status != HW_READING_VALID) {
        hold_off(machine, unread);
        return false;
    }
    *milliamps = reading.value_milli;
    machine->reading_calibration = reading.calibration;
    machine->reading_valid = true;
    machine->reading_milli = reading.value_milli;
    return true;
}

static bool read_current(switch_on_t *machine, int32_t *milliamps)
{
    return read_current_or(machine, milliamps, SWITCH_ON_CANNOT_RUN);
}

/* A load draws while commanded off: held off, with the channel's calibration
 * state at the reading that found it kept for whoever records it. */
static void found_drawing(switch_on_t *machine)
{
    machine->draw_calibration = machine->reading_calibration;
    hold_off(machine, SWITCH_ON_LOAD_DRAWS);
}

/* Whether a contact-open all-off reading taken at switch-on, before load power
 * is commanded, is a draw that does not pass through the contact: a rise of the
 * trip over the last accepted baseline, or a reading at or above the ceiling
 * declared at bring-up. With neither a stored baseline nor a declared ceiling no
 * comparison is made. A refusal leaves the stored baseline as it was, and what
 * it is recorded against is that baseline. */
static bool refused_against_stored(switch_on_t *machine, int32_t milliamps)
{
    int32_t stored = 0;
    const bool known = hw_fault_last_baseline(&stored);
    bool refused = known && (int64_t)milliamps - (int64_t)stored >= LOAD_DRAW_TRIP_MILLIAMPS;

#ifdef LOAD_DRAW_CEILING_MILLIAMPS
    refused = refused || milliamps >= LOAD_DRAW_CEILING_MILLIAMPS;
#endif
    if (refused) {
        machine->baseline_known = known;
        machine->open_all_off_milli = stored;
    }
    return refused;
}

static bool draws_while_off(const switch_on_t *machine, int32_t milliamps)
{
    return milliamps - machine->open_all_off_milli >= LOAD_DRAW_TRIP_MILLIAMPS;
}

/* A load drawing found while load power was kept: released at once, every load
 * off, and judged again once settled. The settle runs from this pass, which
 * produces no edge. */
static void release_for_draw(switch_on_t *machine)
{
    machine->draw_calibration = machine->reading_calibration;
    machine->mark_millis = machine->pass_millis;
    hold_off(machine, SWITCH_ON_DRAW_SETTLE);
}

/* Ready: the windows that watch for a draw start at the edge this pass saw. */
static void become_ready(switch_on_t *machine, uint32_t edges)
{
    wait_from_here(machine, SWITCH_ON_READY, edges);
    machine->windows_drawing = 0u;
    /* The checks passed: the contact-open reading they accepted is stored, with
     * every load commanded off and load power kept. */
    hw_fault_baseline_accept(machine->open_all_off_milli, machine->baseline_calibration);
}

static void start_pulse(switch_on_t *machine, switch_on_state_t state, uint32_t edges)
{
    if (!hw_output_set(heater_channel[machine->heater], ACTUATION_FULL_SCALE)) {
        hold_off(machine, SWITCH_ON_CANNOT_RUN);
        return;
    }
    machine->heater_on = true;
    wait_from_here(machine, state, edges);
}

/* The next heater to pulse with load power open from `heater` on, or the
 * all-off reading when none is left. */
static void next_open_pulse(switch_on_t *machine, uint32_t heater, uint32_t edges)
{
    for (; heater < SWITCH_ON_HEATER_COUNT; heater++) {
        if (heater_may_be_pulsed(heater)) {
            machine->heater = heater;
            wait_from_here(machine, SWITCH_ON_OPEN_PULSE_QUIET, edges);
            return;
        }
    }
    for (uint32_t i = 0u; i < SWITCH_ON_HEATER_COUNT; i++) {
        if (machine->pulsed_open[i]) {
            wait_from_here(machine, SWITCH_ON_OPEN_ALL_OFF, edges);
            return;
        }
    }
    /* Nothing could be checked, so load power is not commanded. */
    hold_off(machine, SWITCH_ON_CANNOT_RUN);
}

/* The next heater to confirm load power with, from `heater` on: one pulsed with
 * load power open that may still be pulsed. None of those left, a heater not
 * pulsed with it open is pulsed in its place, to find the one that would draw
 * though it never confirms; and none of those left either releases load power
 * to be retried. */
static void next_confirm_pulse(switch_on_t *machine, uint32_t heater, uint32_t edges)
{
    for (; !machine->unchecked_pass && heater < SWITCH_ON_HEATER_COUNT; heater++) {
        if (machine->pulsed_open[heater] && heater_may_be_pulsed(heater)) {
            machine->heater = heater;
            start_pulse(machine, SWITCH_ON_CONFIRM_PULSE, edges);
            return;
        }
    }
    if (!machine->unchecked_pass) {
        machine->unchecked_pass = true;
        heater = 0u;
    }
    for (; heater < SWITCH_ON_HEATER_COUNT; heater++) {
        if (!machine->pulsed_open[heater] && heater_may_be_pulsed(heater)) {
            machine->heater = heater;
            start_pulse(machine, SWITCH_ON_CONFIRM_PULSE, edges);
            return;
        }
    }
    release_unconfirmed(machine);
}

/*
 * A pulse in progress: the heater off once its cycles have been counted, and
 * the reading taken one edge later, which is where the last cycle it commanded
 * ends. True once the reading is in `draws`.
 */
static bool pulse_finished(switch_on_t *machine, uint32_t edges, int32_t baseline, bool *draws)
{
    const uint32_t counted = edges - machine->mark_edges;

    if (machine->heater_on && counted >= PULSE_EDGES) {
        if (!hw_output_set(heater_channel[machine->heater], 0u)) {
            hold_off(machine, SWITCH_ON_CANNOT_RUN);
            return false;
        }
        machine->heater_on = false;
    }
    if (counted < PULSE_EDGES + 1u) {
        return false;
    }
    int32_t milliamps = 0;
    if (!read_current(machine, &milliamps)) {
        return false;
    }
    *draws = milliamps - baseline >= SWITCH_ON_DRAW_MILLIAMPS;
    return true;
}

/* Back to standby, load power released and every load off: retries are
 * forgotten, and a power key press made before this does not start the next
 * run, so the key counts again only once it has been seen released. */
static void to_standby(switch_on_t *machine)
{
    machine->unconfirmed = false;
    machine->key_seen_released = false;
    hold_off(machine, SWITCH_ON_STANDBY);
}

/* The service key held long enough: what it releases is recorded as
 * acknowledged, and the machine returns to standby. */
static void acknowledge(switch_on_t *machine)
{
    const hw_fault_observation_t observation = {
        HW_FAULT_KIND_ACKNOWLEDGEMENT,
        machine->state == SWITCH_ON_LOAD_DRAWS ? HW_FAULT_LOAD_DRAWS : HW_FAULT_WELDED_OR_BYPASS,
        false,
        HW_FAULT_NO_READING,
        HW_FAULT_NO_READING,
        HW_CALIBRATION_NOT_APPLICABLE,
        false
    };

    hw_fault_record(&observation);
    to_standby(machine);
}

/* Start timing the service key from the moment a fault to be acknowledged is
 * shown: a key already held then does not count until it has been released. */
static void watch_service_key(switch_on_t *machine, uint32_t now)
{
    machine->service_sample = hw_panel_key_down((uint32_t)INDICATION_KEY_PRG);
    machine->service_sample_millis = now;
    machine->service_seen_released = false;
}

/* Whether the service key has now been held long enough to acknowledge the
 * fault shown. */
static bool service_held(switch_on_t *machine, uint32_t now)
{
    const bool down = hw_panel_key_down((uint32_t)INDICATION_KEY_PRG);

    if (down != machine->service_sample) {
        machine->service_sample = down;
        machine->service_sample_millis = now;
        return false;
    }
    if (!down) {
        if (now - machine->service_sample_millis >= SWITCH_ON_KEY_SETTLED_MS) {
            machine->service_seen_released = true;
        }
        return false;
    }
    return machine->service_seen_released &&
           now - machine->service_sample_millis >= SWITCH_ON_ACKNOWLEDGE_HOLD_MS;
}

/* Whether the power key has just been pressed, having been released since the
 * machine came up. */
static bool power_pressed(switch_on_t *machine, uint32_t now)
{
    const bool down = hw_panel_key_down(HW_PANEL_KEY_POWER);

    if (down != machine->key_sample) {
        machine->key_sample = down;
        machine->key_sample_millis = now;
        return false;
    }
    if (now - machine->key_sample_millis < SWITCH_ON_KEY_SETTLED_MS) {
        return false;
    }
    if (!down) {
        machine->key_seen_released = true;
        return false;
    }
    const bool pressed = machine->key_seen_released;
    machine->key_seen_released = false;
    return pressed;
}

static void begin(switch_on_t *machine, uint32_t now, uint32_t edges)
{
    for (uint32_t i = 0u; i < SWITCH_ON_HEATER_COUNT; i++) {
        machine->pulsed_open[i] = false;
    }
    machine->unchecked_pass = false;
    machine->baseline_known = false;
    machine->last_edge_millis = now;
    if (!all_loads_off()) {
        hold_off(machine, SWITCH_ON_CANNOT_RUN);
        return;
    }
    next_open_pulse(machine, 0u, edges);
}

/* The sequence's part of a pass, for the states that wait on the supply. */
static void advance(switch_on_t *machine, uint32_t now, uint32_t edges, bool new_edge)
{
    bool draws = false;

    if (now - machine->last_edge_millis > SWITCH_ON_EDGE_LOST_MS) {
        hold_off(machine, SWITCH_ON_CANNOT_RUN);
        return;
    }
    if (machine->state == SWITCH_ON_SETTLE) {
        /* Strictly more ticks than the settle, so that the whole of it has
         * passed whatever part of a tick it began in. */
        if (now - machine->mark_millis > SWITCH_ON_SETTLE_MS) {
            wait_from_here(machine, SWITCH_ON_CLOSED_ALL_OFF, edges);
        }
        return;
    }
    /* Every other wait is counted in edges, and acts only on the pass an edge
     * arrived for, so a heater switched here changes at the next crossing and a
     * reading taken here ends at the latest one. */
    if (!new_edge) {
        return;
    }

    switch (machine->state) {
    case SWITCH_ON_OPEN_PULSE_QUIET:
        if (edges - machine->mark_edges >= QUIET_EDGES &&
            read_current(machine, &machine->pulse_baseline_milli)) {
            if (heater_may_be_pulsed(machine->heater)) {
                start_pulse(machine, SWITCH_ON_OPEN_PULSE, edges);
            } else {
                next_open_pulse(machine, machine->heater + 1u, edges);
            }
        }
        break;
    case SWITCH_ON_OPEN_PULSE:
        if (pulse_finished(machine, edges, machine->pulse_baseline_milli, &draws)) {
            if (draws) {
                /* Current with load power open: it cannot be removed. */
                hold_off(machine, SWITCH_ON_WELDED);
                break;
            }
            machine->pulsed_open[machine->heater] = true;
            next_open_pulse(machine, machine->heater + 1u, edges);
        }
        break;
    case SWITCH_ON_OPEN_ALL_OFF:
        if (edges - machine->mark_edges >= QUIET_EDGES &&
            read_current(machine, &machine->open_all_off_milli)) {
            if (refused_against_stored(machine, machine->open_all_off_milli)) {
                hold_off(machine, SWITCH_ON_WELDED_OR_BYPASS);
                break;
            }
            machine->baseline_known = true;
            machine->baseline_calibration = machine->reading_calibration;
            machine->load_power = true;
            machine->state = SWITCH_ON_SETTLE;
        }
        break;
    case SWITCH_ON_CLOSED_ALL_OFF:
        if (edges - machine->mark_edges >= QUIET_EDGES &&
            read_current(machine, &machine->closed_all_off_milli)) {
            if (draws_while_off(machine, machine->closed_all_off_milli)) {
                found_drawing(machine);
                break;
            }
            next_confirm_pulse(machine, 0u, edges);
        }
        break;
    case SWITCH_ON_CONFIRM_PULSE:
        if (pulse_finished(machine, edges, machine->closed_all_off_milli, &draws)) {
            if (draws && machine->unchecked_pass) {
                /* Only a heater that was not pulsed with load power open
                 * draws: what it draws never confirms load power, and the
                 * checks cannot be relied on. */
                hold_off(machine, SWITCH_ON_CANNOT_RUN);
                break;
            }
            if (draws) {
                /* The heater went off at the edge before this one: the quiet
                 * wait is counted from there. */
                wait_from_here(machine, SWITCH_ON_CONFIRMED_ALL_OFF, edges - 1u);
                break;
            }
            next_confirm_pulse(machine, machine->heater + 1u, edges);
        }
        break;
    case SWITCH_ON_CONFIRMED_ALL_OFF:
        if (edges - machine->mark_edges >= QUIET_EDGES) {
            int32_t milliamps = 0;
            if (read_current(machine, &milliamps)) {
                if (draws_while_off(machine, milliamps)) {
                    found_drawing(machine);
                } else {
                    become_ready(machine, edges);
                }
            }
        }
        break;
    default:
        break;
    }
}

/*
 * Load power kept and every load commanded off: consecutive, non-overlapping
 * windows, each ending at a zero-crossing edge, held to the contact-open all-off
 * reading the switch-on took. That reading is never re-learned. With the edges
 * stopped no window closes, and the caller holds off before then.
 */
static void watch_for_draw(switch_on_t *machine, uint32_t edges)
{
    int32_t milliamps = 0;

    if (edges - machine->mark_edges < READING_EDGES || !read_current(machine, &milliamps)) {
        return;
    }
    machine->mark_edges = edges;
    if (!draws_while_off(machine, milliamps)) {
        machine->windows_drawing = 0u;
        return;
    }
    machine->windows_drawing++;
    if (machine->windows_drawing >= SWITCH_ON_DRAW_WINDOWS) {
        release_for_draw(machine);
    }
}

/*
 * Load power released on a draw found in service: after the settle, windows held
 * to the same contact-open reading, every one of them read. All still showing
 * the trip is a welded contact or a path that passes round it; fewer is the load
 * drawing. A supply or a reading lost here leaves the load drawing, since a draw
 * seen is not made less by being unable to look again.
 */
static void judge_draw(switch_on_t *machine, uint32_t now, uint32_t edges, bool new_edge)
{
    int32_t milliamps = 0;

    if (now - machine->last_edge_millis > SWITCH_ON_EDGE_LOST_MS) {
        hold_off(machine, SWITCH_ON_LOAD_DRAWS);
        return;
    }
    if (machine->state == SWITCH_ON_DRAW_SETTLE) {
        if (now - machine->mark_millis > SWITCH_ON_SETTLE_MS) {
            wait_from_here(machine, SWITCH_ON_DRAW_JUDGE, edges);
            machine->windows_judged = 0u;
            machine->windows_drawing = 0u;
        }
        return;
    }
    if (!new_edge || edges - machine->mark_edges < READING_EDGES ||
        !read_current_or(machine, &milliamps, SWITCH_ON_LOAD_DRAWS)) {
        return;
    }
    machine->mark_edges = edges;
    machine->windows_judged++;
    if (draws_while_off(machine, milliamps)) {
        machine->windows_drawing++;
    }
    if (machine->windows_judged < SWITCH_ON_JUDGED_WINDOWS) {
        return;
    }
    if (machine->windows_drawing < SWITCH_ON_JUDGED_WINDOWS) {
        hold_off(machine, SWITCH_ON_LOAD_DRAWS);
        return;
    }
    /* A power key press not yet settled was made during the judgement, so it
     * does not silence what is shown now. */
    machine->key_seen_released = false;
    hold_off(machine, SWITCH_ON_WELDED_OR_BYPASS);
}

/* The retry wait: the whole sequence again once the interval has passed since
 * the release, or the report once the first release is long enough ago. */
static void retry_wait(switch_on_t *machine, uint32_t now, uint32_t edges)
{
    if (now - machine->first_release_millis >= SWITCH_ON_NOT_CONFIRMED_AFTER_MS) {
        hold_off(machine, SWITCH_ON_NOT_CONFIRMED);
    } else if (now - machine->release_millis >= SWITCH_ON_RETRY_INTERVAL_MS) {
        begin(machine, now, edges);
    }
}

/* The condition each state shows, in the order the states are declared. */
static void show(switch_on_t *machine, uint32_t now)
{
    bool active[INDICATION_CONDITION_COUNT] = { false };

    switch (machine->state) {
    case SWITCH_ON_STANDBY:
        break;
    case SWITCH_ON_READY:
        active[INDICATION_CONDITION_READY] = true;
        break;
    case SWITCH_ON_NOT_CONFIRMED:
        active[INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED] = true;
        break;
    case SWITCH_ON_WELDED:
    case SWITCH_ON_WELDED_OR_BYPASS:
    case SWITCH_ON_WELDED_OR_BYPASS_RESTORED:
        active[INDICATION_CONDITION_CONTACT_WELDED] = true;
        break;
    case SWITCH_ON_DRAW_SETTLE:
    case SWITCH_ON_DRAW_JUDGE:
    case SWITCH_ON_LOAD_DRAWS:
        active[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF] = true;
        break;
    case SWITCH_ON_CANNOT_RUN:
        active[INDICATION_CONDITION_CHECKS_CANNOT_RUN] = true;
        break;
    default:
        active[INDICATION_CONDITION_CHECKING_OR_RETRYING] = true;
        break;
    }
    indication_render_step(&machine->render, machine->indication, active, now);
}

/* A fault that only an acknowledgement releases, found again at start from the
 * newest entry of the fault log: the machine comes up showing it, with load
 * power not commanded and nothing recorded, since it is the same fault. An entry
 * that does not verify is shown as a load drawing while commanded off. */
static void restore_latched_fault(switch_on_t *machine, uint32_t now)
{
    const hw_fault_newest_t newest = hw_fault_newest();

    if (!newest.present) {
        return;
    }
    if (!newest.verifies ||
        (newest.kind == HW_FAULT_KIND_FAULT && newest.condition == HW_FAULT_LOAD_DRAWS)) {
        machine->state = SWITCH_ON_LOAD_DRAWS;
    } else if (newest.kind == HW_FAULT_KIND_FAULT &&
               newest.condition == HW_FAULT_WELDED_OR_BYPASS) {
        machine->state = SWITCH_ON_WELDED_OR_BYPASS_RESTORED;
    } else {
        return;
    }
    watch_service_key(machine, now);
}

void switch_on_init(switch_on_t *machine, const indication_table_t *table)
{
    if (machine == NULL) {
        return;
    }
    *machine = (switch_on_t){ 0 };
    machine->state = SWITCH_ON_STANDBY;
    machine->indication = table;
    hw_proof_of_life_set(false);
    (void)all_loads_off();
    indication_render_init(&machine->render);
    machine->seen_edges = hw_zero_cross_count();
    machine->key_sample = hw_panel_key_down(HW_PANEL_KEY_POWER);
    machine->key_sample_millis = hw_monotonic_millis();
    restore_latched_fault(machine, machine->key_sample_millis);
}

bool switch_on_due(const switch_on_t *machine)
{
    if (machine == NULL) {
        return false;
    }
    return !machine->stepped || hw_zero_cross_count() != machine->seen_edges ||
           hw_monotonic_millis() - machine->last_step_millis >= CONTROL_STEP_INTERVAL_MS;
}

void switch_on_step(switch_on_t *machine)
{
    if (machine == NULL) {
        return;
    }
    hw_proof_of_life_set(false);

    const uint32_t now = hw_monotonic_millis();
    const uint32_t edges = hw_zero_cross_count();
    const bool new_edge = edges != machine->seen_edges;
    machine->pass_millis = now;
    machine->stepped = true;
    machine->last_step_millis = now;
    machine->seen_edges = edges;
    if (new_edge) {
        machine->last_edge_millis = now;
    }

    machine->reading_valid = false;
    const switch_on_state_t entered = machine->state;
    /* Sampled in every state, so that a press is seen in whichever one it is
     * made in, and one that does nothing there is spent rather than kept. */
    const bool pressed = power_pressed(machine, now);
    switch (machine->state) {
    case SWITCH_ON_STANDBY:
        if (pressed) {
            begin(machine, now, edges);
        }
        break;
    case SWITCH_ON_WELDED:
    case SWITCH_ON_WELDED_OR_BYPASS:
        /* A weld is not left by a key: the power key only silences the buzzer. */
        if (pressed) {
            indication_render_silence(&machine->render);
        }
        break;
    case SWITCH_ON_WELDED_OR_BYPASS_RESTORED:
        /* Found in an earlier run, so the service key held releases it; the
         * power key only silences the buzzer. */
        if (pressed) {
            indication_render_silence(&machine->render);
        }
        if (service_held(machine, now)) {
            acknowledge(machine);
        }
        break;
    case SWITCH_ON_DRAW_SETTLE:
    case SWITCH_ON_DRAW_JUDGE:
        /* No key does anything here. */
        judge_draw(machine, now, edges, new_edge);
        break;
    case SWITCH_ON_LOAD_DRAWS:
        /* Left only once acknowledged: the power key does nothing. */
        if (service_held(machine, now)) {
            acknowledge(machine);
        }
        break;
    case SWITCH_ON_READY:
        if (pressed) {
            to_standby(machine);
        } else if (now - machine->last_edge_millis > SWITCH_ON_EDGE_LOST_MS) {
            /* No windows close without edges, so the machine cannot watch. */
            hold_off(machine, SWITCH_ON_CANNOT_RUN);
        } else if (new_edge) {
            watch_for_draw(machine, edges);
        }
        break;
    case SWITCH_ON_NOT_CONFIRMED:
    case SWITCH_ON_CANNOT_RUN:
        if (pressed) {
            to_standby(machine);
        }
        break;
    case SWITCH_ON_RETRY_WAIT:
        if (pressed) {
            to_standby(machine);
        } else {
            retry_wait(machine, now, edges);
        }
        break;
    default:
        /* The checks under way. */
        if (pressed) {
            to_standby(machine);
        } else {
            advance(machine, now, edges, new_edge);
        }
        break;
    }
    if (machine->state == SWITCH_ON_LOAD_DRAWS && entered != SWITCH_ON_LOAD_DRAWS) {
        watch_service_key(machine, now);
    }

    show(machine, now);
    if (machine->load_power) {
        hw_proof_of_life_set(true);
    }
    /* Held records are written and a full log's older sector is erased here,
     * where load power is as the pass leaves it; which loads are commanded off
     * is what the hardware seam holds, not a flag of this machine's. */
    hw_fault_service(machine->load_power);
    /* The settle runs from the first of those edges, which is what commands
     * load power, so its start is read only once that edge has been produced:
     * the pass's own time is from before the reading it took. */
    if (machine->state == SWITCH_ON_SETTLE && entered != SWITCH_ON_SETTLE) {
        machine->mark_millis = hw_monotonic_millis();
    }
}
