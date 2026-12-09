/*
 * Shows the indication table's entry for the active conditions on the panel.
 *
 * It holds no showing of its own: the keys, rhythm and sound all come from the
 * table through indication_show, and are turned here into what is driven at an
 * instant. A rhythm and a sound start when the condition that owns the panel
 * changes.
 */
#ifndef INDICATION_RENDER_H
#define INDICATION_RENDER_H

#include <stdbool.h>
#include <stdint.h>

#include "indication_condition.h"
#include "indication_declaration.h"

typedef struct {
    /* The condition shown, or INDICATION_CONDITION_COUNT for none. */
    indication_condition_t condition;
    uint32_t since_millis;
    /* A sound played once has finished and is not played again. */
    bool sound_done;
    /* The sound has been silenced and stays silent while the condition shown
     * stays the one that owns the panel. */
    bool silenced;
    uint32_t lit;
    bool sounding;
} indication_render_t;

/* Nothing shown, and the panel driven dark and silent. */
void indication_render_init(indication_render_t *render);

/* End the sound of the condition now shown, leaving the keys and their rhythm.
 * It stays ended until the condition that owns the panel changes. */
void indication_render_silence(indication_render_t *render);

/*
 * Drive the indicators and buzzer for the conditions marked in `active` at
 * `now_millis`. The panel is written only when what it shows changes.
 */
void indication_render_step(indication_render_t *render, const indication_table_t *table,
                            const bool active[INDICATION_CONDITION_COUNT], uint32_t now_millis);

#endif /* INDICATION_RENDER_H */
