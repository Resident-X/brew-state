#include "indication_render.h"

#include <stddef.h>

#include "hw_interface.h"

_Static_assert((unsigned)INDICATION_KEY_COUNT == HW_PANEL_KEY_COUNT &&
                   (unsigned)INDICATION_KEY_PWR == HW_PANEL_KEY_POWER,
               "indication_key_map: the seam's panel keys are not the table's keys");

void indication_render_init(indication_render_t *render)
{
    if (render == NULL) {
        return;
    }
    render->condition = INDICATION_CONDITION_COUNT;
    render->since_millis = 0u;
    render->sound_done = false;
    render->silenced = false;
    render->lit = 0u;
    render->sounding = false;
    hw_panel_indicators_set(0u);
    hw_buzzer_set(false);
}

/* Whether a sound is on `elapsed` ms after it started, latching a sound played
 * once as finished. */
static bool sound_on(indication_render_t *render, const indication_sound_t *sound,
                     uint32_t elapsed)
{
    const uint32_t beat = sound->on_ms + sound->off_ms;

    if (sound->repeat == INDICATION_REPEAT_ONCE &&
        (render->sound_done || elapsed >= sound->beeps * beat - sound->off_ms)) {
        render->sound_done = true;
        return false;
    }
    /* Every beat is a beep then a gap, so a repeating sound starts again one
     * gap after its last beep. */
    return elapsed % beat < sound->on_ms;
}

void indication_render_silence(indication_render_t *render)
{
    if (render != NULL) {
        render->silenced = true;
    }
}

void indication_render_step(indication_render_t *render, const indication_table_t *table,
                            const bool active[INDICATION_CONDITION_COUNT], uint32_t now_millis)
{
    indication_showing_t showing;

    if (render == NULL || !indication_show(table, active, &showing)) {
        return;
    }
    const indication_condition_t condition =
        showing.shown ? showing.condition : INDICATION_CONDITION_COUNT;
    if (condition != render->condition) {
        render->condition = condition;
        render->since_millis = now_millis;
        render->sound_done = false;
        render->silenced = false;
    }

    const uint32_t elapsed = now_millis - render->since_millis;
    uint32_t lit = 0u;
    bool sounding = false;
    if (showing.shown) {
        if (showing.off_ms == 0u || elapsed % (showing.on_ms + showing.off_ms) < showing.on_ms) {
            lit = showing.keys;
        }
        if (showing.sounds && !render->silenced) {
            sounding = sound_on(render, &showing.sound, elapsed);
        }
    }

    if (lit != render->lit) {
        render->lit = lit;
        hw_panel_indicators_set(lit);
    }
    if (sounding != render->sounding) {
        render->sounding = sounding;
        hw_buzzer_set(sounding);
    }
}
