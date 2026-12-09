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
 */
#ifndef SWITCH_ON_H
#define SWITCH_ON_H

#include <stdbool.h>
#include <stdint.h>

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
    SWITCH_ON_READY,
    /* The checks ended short of ready: load power released, every load off. */
    SWITCH_ON_HELD_OFF
} switch_on_state_t;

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

    /* The heater being checked, which were pulsed with load power open, and the
     * edge or time the present wait began at. */
    uint32_t heater;
    bool pulsed_open[SWITCH_ON_HEATER_COUNT];
    bool heater_on;
    uint32_t mark_edges;
    uint32_t mark_millis;

    /* The readings a pulse and the post-close check are held to, in mA. */
    int32_t pulse_baseline_milli;
    int32_t open_all_off_milli;
    int32_t closed_all_off_milli;

    bool load_power;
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
