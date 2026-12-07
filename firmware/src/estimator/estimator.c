/*
 * The estimator behind estimator.h.
 *
 * It holds an instance of the plant model rather than equations of its own.
 * A second set of equations written to suit the estimator answers the same
 * question differently as soon as either is corrected, and that divergence
 * arrives disguised: predictions that stop matching observation look exactly
 * like a machine that has drifted, which is the one thing an estimator exists
 * to tell apart.
 *
 * Nothing here includes a structure's header or names a field of one. The model
 * is reached only through the plant seam, which is what lets this file be
 * compiled against whichever structure a build selected.
 */
#include "estimator.h"

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

/*
 * How much of a channel's disagreement is taken out of the state that channel
 * observes, per step. A fraction of one converges without overshooting: the
 * error in an observed state is multiplied by one minus this on every
 * correction, so anything in (0, 1] settles and a half settles quickly. It is a
 * property of the correction rather than of any machine, which is why it is
 * here and not in a parameter record.
 */
#define ESTIMATOR_CORRECTION_GAIN 0.5f

/* Thousandths of a unit, which is what the hardware seam reads in. */
#define ESTIMATOR_MILLI_PER_UNIT 1000.0f

/*
 * What each sensor channel is a measurement of. The hardware seam and the plant
 * seam enumerate the machine's quantities separately -- one is what can be
 * placed against it, the other is what it has -- and this is the correspondence
 * between them, stated rather than assumed from the order they happen to be
 * declared in.
 *
 * A switch with no default label rather than a table indexed by the channel,
 * for the reason the pairing below is one: a channel added to the hardware seam
 * without being answered for here would have taken the zeroth entry of such a
 * table, which is a real quantity, so a new channel would have read as the brew
 * casting's temperature and been corrected against the state that produces it.
 * That is the same silent wrong answer the pairing below exists to refuse, one
 * lookup earlier in the same two-hop walk, and refusing it in one place and not
 * the other would leave the walk exactly as reachable as before.
 */
static bool quantity_measured_by(hw_sensor_channel_t channel, plant_quantity_t *quantity)
{
    switch (channel) {
    case HW_SENSOR_BREW_TEMPERATURE:
        *quantity = PLANT_QUANTITY_BREW_TEMPERATURE_C;
        return true;
    case HW_SENSOR_STEAM_TEMPERATURE:
        *quantity = PLANT_QUANTITY_STEAM_TEMPERATURE_C;
        return true;
    case HW_SENSOR_BREW_PRESSURE:
        *quantity = PLANT_QUANTITY_BREW_PRESSURE_BAR;
        return true;
    case HW_SENSOR_STEAM_PRESSURE:
        *quantity = PLANT_QUANTITY_STEAM_PRESSURE_BAR;
        return true;
    /*
     * The rate water moves through the brew path is read at this seam and is
     * not offered to the correction, because there is no state for it to
     * correct: no structure integrates that rate -- it is produced from what
     * the pump was commanded -- so a reading of it has nothing to be measured
     * against here. Naming the quantity would pair a channel with a rate the
     * model recomputes whole on every step, which would silently discard the
     * correction and report that as agreement. What the reading is for is a
     * consumer asking what actually moved, which reads the channel directly.
     */
    case HW_SENSOR_FLOW:
        return false;
    /*
     * Whether the steam knob is turned is not a measurement of a quantity at
     * all, so it is offered to no correction. The vocabulary behind the plant
     * seam carries quantities a machine has in some amount, and the answer
     * this channel gives is that a thing is so or is not -- there is no state
     * it could be subtracted from, and no unit the subtraction would be in.
     * The refusal is therefore of a different kind from the flow channel's
     * above, which does name a quantity and is refused only because nothing
     * integrates it: an instrument fitted later could give that one a state to
     * correct, and no instrument could ever give this one one.
     */
    case HW_SENSOR_STEAM_KNOB:
        return false;
    /*
     * The supply voltage and the current drawn from it are measured at this
     * seam and are offered to no correction: the plant model has no electrical
     * state for either to be measured against. What they are for is a consumer
     * asking whether load power is present and what it carries, which reads the
     * channels directly.
     */
    case HW_SENSOR_MAINS_VOLTAGE:
    case HW_SENSOR_MAINS_CURRENT:
        return false;
    /* Not a channel, and so a measurement of nothing. */
    case HW_SENSOR_CHANNEL_COUNT:
        return false;
    }

    /* Reached only by a value that is not in the vocabulary at all. */
    return false;
}

/*
 * The state each quantity is observed from, or a refusal. Written as a switch
 * over the vocabulary with no default label rather than as a table indexed by
 * the quantity, and that shape is the whole mechanism: -Wall gives -Wswitch,
 * the shipping target compiles this under -Werror, and so a quantity added to
 * the vocabulary without being answered for here fails the build. It replaced a
 * table filled by designated initialiser, which was the same statement made in
 * a form that could not fail -- an unlisted quantity took the zeroth entry, and
 * the zeroth entry is a real state, so the omission read as an observation of
 * the brew casting rather than as an omission. Sizing an assertion against the
 * quantity count would not have caught it either: such a table is sized by that
 * count and so stays exactly the right size at the moment an entry goes
 * missing.
 *
 * This is also the only path from a quantity to a state. There is no table left
 * for a caller to subscript instead, so a quantity that observes nothing cannot
 * reach a state by any route rather than merely by convention.
 *
 * The failure being closed is not a crash. It is the estimator correcting the
 * wrong state against a reading and going on running, reporting residuals that
 * look ordinary -- which presents as a machine that has drifted rather than as
 * a miswiring, and telling those two apart is what the residual exists for.
 *
 * The pairing this expresses carries a demand on any structure that arrives
 * later: where a quantity is observed, it has to be that state, in that state's
 * unit, and not a blend of several. Subtracting a disagreement measured in one
 * unit from a state held in another is dimensionally meaningless and has no
 * symptom. Every structure in the tree satisfies it today; one that did not
 * would need the seam to say how its quantities are produced, which it
 * deliberately does not, so such a structure is a reason to revisit this
 * correspondence rather than something to absorb here.
 *
 * A structure whose equations recompute one of these from another on every step
 * will overwrite the correction, and that is the structure's answer rather than
 * an error here: the correction was offered and the equations decided.
 */
static bool state_observed_by(plant_quantity_t quantity, plant_state_t *state)
{
    switch (quantity) {
    case PLANT_QUANTITY_BREW_TEMPERATURE_C:
        *state = PLANT_STATE_BREW_HEATED_MASS_TEMPERATURE_C;
        return true;
    case PLANT_QUANTITY_STEAM_TEMPERATURE_C:
        *state = PLANT_STATE_STEAM_TEMPERATURE_C;
        return true;
    case PLANT_QUANTITY_BREW_PRESSURE_BAR:
        *state = PLANT_STATE_BREW_PRESSURE_BAR;
        return true;
    case PLANT_QUANTITY_STEAM_PRESSURE_BAR:
        *state = PLANT_STATE_STEAM_PRESSURE_BAR;
        return true;
    /*
     * The rate water is drawn is refused deliberately rather than by omission.
     * No structure keeps it as a state -- it is produced from what the pump was
     * commanded rather than integrated -- so there is no state a reading of it
     * could correct, and a reader can see that was decided here.
     */
    case PLANT_QUANTITY_BREW_FLOW_ML_PER_S:
        return false;
    /*
     * The rate steam is drawn is refused on the same grounds, and the grounds are
     * restated rather than shared because the two rates reach the model by
     * different routes and only the conclusion is common. This one is not derived
     * from a commanded level at all -- it is supplied from outside the machine,
     * the wand being opened by hand -- but it is no more accumulated for that. No
     * structure keeps a state that integrates it, so there is no state a reading
     * of it could correct, and the refusal is written here so that a reader can
     * see it was decided rather than overlooked.
     */
    case PLANT_QUANTITY_STEAM_DRAW_ML_PER_S:
        return false;
    /*
     * The superheat at the modelled outlet is refused because nothing measures
     * it: no outlet or tip temperature sensor is fitted, and the figure is the
     * model's own. There is no reading for a correction to be made against.
     */
    case PLANT_QUANTITY_STEAM_OUTLET_SUPERHEAT_K:
        return false;
    /* Not a quantity, and so observed by nothing. */
    case PLANT_QUANTITY_COUNT:
        return false;
    }

    /* Reached only by a value that is not in the vocabulary at all. */
    return false;
}

/* Which state of the model each state this seam answers for is held as. */
static const plant_state_t STATE_FOR_RECONSTRUCTION[ESTIMATOR_STATE_COUNT] = {
    [ESTIMATOR_STATE_BREW_TEMPERATURE_C] = PLANT_STATE_BREW_OUTLET_TEMPERATURE_C,
};

/*
 * Which observations each reconstructed state rests on, read from the seam's
 * own declaration rather than restated here. A second statement of it would be
 * the one that disagreed after a state was added.
 */
static const estimator_observation_set_t OBSERVATIONS_FOR_RECONSTRUCTION[ESTIMATOR_STATE_COUNT] =
    ESTIMATOR_STATE_OBSERVATIONS;

/*
 * A state added to the vocabulary without its dependencies stated would default
 * to depending on nothing, and a state depending on nothing is one no gap can
 * ever starve -- it would go on being reported usable through a total loss of
 * observation, which is the failure this table exists to prevent. Designated
 * initialisers make that omission silent, so the build is made to notice it.
 */
_Static_assert(sizeof(OBSERVATIONS_FOR_RECONSTRUCTION) /
                       sizeof(OBSERVATIONS_FOR_RECONSTRUCTION[0]) ==
                   (size_t)ESTIMATOR_STATE_COUNT,
               "every reconstructed state names the observations it depends on");

/*
 * A reading in the unit the hardware seam reports, saturating rather than
 * wrapping. The seam's readings are bounded by what an int32_t holds, and a
 * model that has been driven somewhere absurd must not turn into a plausible
 * small number on the way to being compared with one.
 */
static int32_t milli_from_unit(float value)
{
    const float scaled = value * ESTIMATOR_MILLI_PER_UNIT;

    if (!(scaled > (float)INT32_MIN)) {
        return INT32_MIN;
    }
    if (!(scaled < (float)INT32_MAX)) {
        return INT32_MAX;
    }
    return (int32_t)lroundf(scaled);
}

/* Predicted minus observed, saturating for the same reason. */
static int32_t difference_milli(int32_t predicted, int32_t observed)
{
    const int64_t delta = (int64_t)predicted - (int64_t)observed;

    if (delta > (int64_t)INT32_MAX) {
        return INT32_MAX;
    }
    if (delta < (int64_t)INT32_MIN) {
        return INT32_MIN;
    }
    return (int32_t)delta;
}

/*
 * Whether a reading that arrived is one the machine could actually have
 * produced. Compared in the unit the seam reports, so nothing is converted on
 * the way to being judged: a reading is either inside the span the description
 * declared for its channel or it is not.
 *
 * This is a different question from the one the seam's own flag answers. That
 * flag says whether a sample could be obtained; this says whether the sample
 * obtained is possible. A disconnected or shorted channel produces values that
 * are arithmetically fine and physically absurd, and correcting against one
 * drags the reconstruction toward a state the machine cannot be in.
 */
static bool reading_is_plausible(const estimator_t *estimator, hw_sensor_channel_t channel,
                                 int32_t value_milli)
{
    return value_milli >= estimator->limits.low_milli[channel] &&
           value_milli <= estimator->limits.high_milli[channel];
}

/*
 * Add an elapsed interval to a figure that must not wrap. A gap that overflowed
 * back to nothing would report a state starved of observation for weeks as
 * freshly observed, which is the one answer worse than either bound.
 */
static uint32_t saturating_add(uint32_t accumulated, uint32_t interval_millis)
{
    if (UINT32_MAX - accumulated < interval_millis) {
        return UINT32_MAX;
    }
    return accumulated + interval_millis;
}

static void forget_residuals(estimator_t *estimator)
{
    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        estimator->residual_fresh[channel] = false;
        estimator->residual_milli[channel] = 0;
    }
}

/*
 * Correct one state toward what one channel observed, recording the difference
 * that was used. Returns false when the comparison could not be made or the
 * correction could not be applied -- in which case nothing is recorded, so that
 * a reported residual always means a correction happened.
 */
static bool correct_against(estimator_t *estimator, hw_sensor_channel_t channel,
                            int32_t observed_milli)
{
    plant_quantity_t quantity = PLANT_QUANTITY_COUNT;
    if (!quantity_measured_by(channel, &quantity)) {
        return false;
    }

    plant_state_t corrected = PLANT_STATE_COUNT;
    if (!state_observed_by(quantity, &corrected)) {
        return false;
    }

    float predicted = 0.0f;
    if (!plant_model_quantity(&estimator->model, quantity, &predicted)) {
        return false;
    }

    float held = 0.0f;
    if (!plant_model_state(&estimator->model, corrected, &held)) {
        return false;
    }

    const int32_t residual = difference_milli(milli_from_unit(predicted), observed_milli);
    const float taken_out =
        ESTIMATOR_CORRECTION_GAIN * ((float)residual / ESTIMATOR_MILLI_PER_UNIT);

    if (!plant_model_set_state(&estimator->model, corrected, held - taken_out)) {
        return false;
    }

    estimator->residual_milli[channel] = residual;
    estimator->residual_fresh[channel] = true;
    return true;
}

/*
 * A value's representation, for comparing two of them as the stored patterns
 * they are. Equality on the float would call a held not-a-number different
 * from itself and a held negative zero the same as a positive one, and the
 * admission probe has to be able to tell a state it restored from one it did
 * not in exactly those cases.
 */
static uint32_t float_bits(float value)
{
    uint32_t bits = 0u;
    memcpy(&bits, &value, sizeof(bits));
    return bits;
}

float estimator_admission_probe_value(float held)
{
    /*
     * Flipping the sign bit differs from the held value in representation for
     * zero, for the largest finite values, for the infinities and for any
     * not-a-number alike, and leaves a not-a-number a not-a-number, so a
     * structure is never handed a value of a kind it was not holding.
     */
    const uint32_t bits = float_bits(held) ^ 0x80000000u;
    float probe = 0.0f;
    memcpy(&probe, &bits, sizeof(probe));
    return probe;
}

/* Whether the state reads back, bit for bit, as the value expected of it. */
static bool state_reads_bit_exact(const plant_model_t *model, plant_state_t state, float expected)
{
    float read = 0.0f;
    return plant_model_state(model, state, &read) && float_bits(read) == float_bits(expected);
}

bool estimator_init(estimator_t *estimator, const plant_parameters_t *parameters,
                    const estimator_limits_t *limits)
{
    if (estimator == NULL) {
        return false;
    }

    /*
     * Put the instance into its refusing state before anything else is looked
     * at, including the arguments. What this seam promises is that an instance
     * which refused to initialise answers nothing, and that promise has to hold
     * for an instance whose initialisation was refused on its first line -- a
     * caller that passed no record still holds the instance afterwards, and
     * every read of it must refuse rather than report whatever the memory it
     * was declared in happened to contain.
     *
     * No state has been observed yet, and none has an anchor. Starting the
     * elapsed figures at nothing rather than at the window is deliberate: an
     * instance that has just come up has not yet failed to observe anything,
     * and refusing on that basis would make every machine unusable at start-up
     * until a first reading happened to arrive.
     */
    estimator->ready = false;
    forget_residuals(estimator);
    for (unsigned state = 0u; state < (unsigned)ESTIMATOR_STATE_COUNT; state++) {
        estimator->unobserved_millis[state] = 0u;
        estimator->observed_at[state] = 0.0f;
        estimator->anchored[state] = false;
    }

    if (parameters == NULL || limits == NULL) {
        return false;
    }

    estimator->limits = *limits;

    if (!plant_model_init(&estimator->model, parameters)) {
        return false;
    }

    /*
     * Settle here whether this structure can carry what this seam answers for.
     * A structure that does not keep one of these states is one whose
     * architecture has nowhere for it to live, and the caller is better told
     * that now than handed a substitute on every read afterwards.
     *
     * Answering the name above is not the whole of what a structure needs to
     * carry. The per-step correction reaches the same reconstructed value
     * under a different name -- the state the value's own observing channel is
     * corrected through, found by the same two-hop walk correct_against takes
     * -- and a structure that answers the first name and refuses the second is
     * admitted here and then has every correction against it silently
     * dropped: the reading arrives, the state it would land on does not exist,
     * and the reconstruction runs on prediction alone until the unobserved
     * span exceeds what this structure's own limits declare tolerable. So
     * every channel a state's observation set names is walked the same way
     * correct_against walks it, and the state at the far end of that walk is
     * probed here too -- for the write the correction ends with as well as the
     * read it begins with, because either refusing drops the correction just
     * as completely. A channel the walk cannot complete -- unmeasured, or
     * paired with no state -- names nothing to probe and is passed over,
     * exactly as correct_against passes over it every step.
     */
    for (unsigned state = 0u; state < (unsigned)ESTIMATOR_STATE_COUNT; state++) {
        float reachable = 0.0f;
        if (!plant_model_state(&estimator->model, STATE_FOR_RECONSTRUCTION[state], &reachable)) {
            return false;
        }

        for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
            if ((OBSERVATIONS_FOR_RECONSTRUCTION[state] & ESTIMATOR_OBSERVATION_BIT(channel)) ==
                0u) {
                continue;
            }

            plant_quantity_t quantity = PLANT_QUANTITY_COUNT;
            if (!quantity_measured_by((hw_sensor_channel_t)channel, &quantity)) {
                continue;
            }

            plant_state_t corrected = PLANT_STATE_COUNT;
            if (!state_observed_by(quantity, &corrected)) {
                continue;
            }

            /*
             * Read for two reasons here, unlike `reachable` above, which is
             * discarded: whether the structure keeps this state at all, and
             * what it currently holds, which is what the probe below has to
             * put back.
             */
            float correction_target_held = 0.0f;
            if (!plant_model_state(&estimator->model, corrected, &correction_target_held)) {
                return false;
            }

            /*
             * Answering a read of this state is not the whole of what the
             * correction needs from it. `correct_against` reads the state,
             * subtracts its share of the disagreement and writes the result
             * back through `plant_model_set_state` -- and that can fail on
             * exactly the terms the read can, in two ways. The write can
             * refuse, or it can report success and leave the state reading
             * something other than what it was given. A structure that
             * answers the read and does either is admitted by the probe above
             * and then has every correction against it dropped, one call
             * further down the same per-step path, arriving at the identical
             * externally observable failure: the reading arrives, the
             * correction is computed, nothing takes it, and the reconstruction
             * runs on prediction alone until the unobserved span exceeds what
             * this structure's limits declare tolerable. So both are proved
             * here, rather than left to convention among the structures
             * written so far.
             *
             * The value written is one that differs from the held one bit for
             * bit, so a write that discards its argument cannot read back as
             * the value it was given. Writing the held value itself would
             * prove nothing, and writing a fixed constant would let a state
             * already holding that constant pass.
             *
             * Proving it displaces the state, so the held value is written
             * back and has to read back as itself. A structure that fails
             * either step is refused here with the instance not ready, which
             * is the only way a model the probe displaced can be left behind,
             * and no consumer sees it.
             */
            const float probe = estimator_admission_probe_value(correction_target_held);
            if (!plant_model_set_state(&estimator->model, corrected, probe) ||
                !state_reads_bit_exact(&estimator->model, corrected, probe)) {
                return false;
            }

            if (!plant_model_set_state(&estimator->model, corrected, correction_target_held) ||
                !state_reads_bit_exact(&estimator->model, corrected, correction_target_held)) {
                return false;
            }
        }
    }

    estimator->ready = true;
    return true;
}

bool estimator_step(estimator_t *estimator, const plant_actuation_t *actuation,
                    uint32_t interval_millis)
{
    if (estimator == NULL || !estimator->ready) {
        return false;
    }

    /*
     * Cleared before the step rather than after it, so that a step which is
     * refused leaves no residual behind. A stale residual read as a fresh one
     * would report a disagreement the machine is no longer in.
     */
    forget_residuals(estimator);

    /*
     * The estimator reconstructs state from the actuation record and the
     * sensors it reads, neither of which carries the operator's wand
     * position, so it has no demand of its own to report.
     */
    if (!plant_model_step(&estimator->model, actuation, 0.0f, interval_millis)) {
        return false;
    }

    /*
     * Which channels actually fed the estimate this step. A channel with
     * nothing fitted to it, a reading the seam attempted and could not trust,
     * and a reading it obtained that is absurd all take the same path -- the
     * prediction advances, the correction is skipped, no residual is reported --
     * because in none of the three is there anything here worth correcting
     * toward. The seam distinguishes the first two for consumers that can act
     * on the difference; this loop is not one of them, and treating an unfitted
     * channel as a gap in observation would starve a state on the machine that
     * was built without the instrument.
     */
    estimator_observation_set_t usable = 0u;
    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        const hw_reading_t observed = hw_sensor_read((hw_sensor_channel_t)channel);
        if (observed.status != HW_READING_VALID) {
            continue;
        }
        if (!reading_is_plausible(estimator, (hw_sensor_channel_t)channel, observed.value_milli)) {
            continue;
        }
        if (correct_against(estimator, (hw_sensor_channel_t)channel, observed.value_milli)) {
            usable |= ESTIMATOR_OBSERVATION_BIT(channel);
        }
    }

    /*
     * Then the bookkeeping each reconstructed state needs to say whether it is
     * still supported. It is judged against that state's own dependencies: a
     * channel reaching no state the caller asked for has no business making one
     * unusable, and this is where that is enforced rather than at the call
     * site.
     *
     * The anchor is taken after the corrections rather than before, so the
     * distance a later step measures is travel away from where the last
     * observation actually left the state.
     */
    for (unsigned state = 0u; state < (unsigned)ESTIMATOR_STATE_COUNT; state++) {
        if ((OBSERVATIONS_FOR_RECONSTRUCTION[state] & usable) == 0u) {
            estimator->unobserved_millis[state] =
                saturating_add(estimator->unobserved_millis[state], interval_millis);
            continue;
        }

        estimator->unobserved_millis[state] = 0u;

        float held = 0.0f;
        if (plant_model_state(&estimator->model, STATE_FOR_RECONSTRUCTION[state], &held)) {
            estimator->observed_at[state] = held;
            estimator->anchored[state] = true;
        }
    }

    return true;
}

bool estimator_state(const estimator_t *estimator, estimator_state_t state, float *value)
{
    if (estimator == NULL || value == NULL || !estimator->ready) {
        return false;
    }
    if ((unsigned)state >= (unsigned)ESTIMATOR_STATE_COUNT) {
        return false;
    }

    float reconstructed = 0.0f;
    if (!plant_model_state(&estimator->model, STATE_FOR_RECONSTRUCTION[state], &reconstructed)) {
        return false;
    }

    /*
     * A reconstruction that is not a number is not a temperature, and a caller
     * that acted on it would be acting on nothing. Refusing puts it on the same
     * footing as an instance that never initialised, which is what a consumer
     * already knows how to respond to; handing it back would make every
     * consumer's comparison against it decide the answer by which way round it
     * was written.
     */
    if (!isfinite(reconstructed)) {
        return false;
    }

    /*
     * How far the reconstruction has travelled from where its observations left
     * it. Refused past the declared distance however much of the window
     * remains, because a prediction that has run away is not made trustworthy
     * by being early. Measured only once an observation has established
     * somewhere to measure from: before that there is no travel to speak of,
     * only a starting value.
     */
    if (estimator->anchored[state]) {
        const float travelled = fabsf(reconstructed - estimator->observed_at[state]);
        if (milli_from_unit(travelled) > estimator->limits.excursion_bound_milli) {
            return false;
        }
    }

    /*
     * And how long ago they stopped. Inside the window the reconstruction runs
     * on prediction and is still answered; past it the loss is no longer brief,
     * and answering would be reporting a state nothing has supported for longer
     * than this machine's description says is safe.
     */
    if (estimator->unobserved_millis[state] > estimator->limits.tolerance_window_ms) {
        return false;
    }

    *value = reconstructed;
    return true;
}

bool estimator_residual(const estimator_t *estimator, hw_sensor_channel_t channel,
                        int32_t *residual_milli)
{
    if (estimator == NULL || residual_milli == NULL) {
        return false;
    }
    if ((unsigned)channel >= (unsigned)HW_SENSOR_CHANNEL_COUNT) {
        return false;
    }
    if (!estimator->residual_fresh[channel]) {
        return false;
    }

    *residual_milli = estimator->residual_milli[channel];
    return true;
}
