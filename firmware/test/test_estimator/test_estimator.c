/*
 * The state estimator exercised against the structure that describes the
 * reference machine.
 *
 * The estimator reconstructs a state no sensor channel reports, from the
 * channels that do exist, by running the same equations the machine's model
 * runs and correcting them toward what is observed. What can be established
 * here is that a state the machine cannot sense is produced at all, that it
 * moves toward the truth the model holds rather than away from it, and that the
 * difference the correction acted on is the one anything downstream will read.
 *
 * What cannot be established here is whether the reconstruction is close enough
 * to control a real machine with. That waits on measured coefficients, and the
 * structure's own support status records that nothing has been on the bench.
 */
#include <unity.h>

#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "estimator.h"
#include "estimator_limits.h"
#include "hw_interface.h"
#include "hw_sim.h"
#include "plant_model.h"

/* The interval every step in this suite advances by. */
#define STEP_INTERVAL_MS 10u

static plant_parameters_t parameters;
static estimator_limits_t limits;

static void load_the_reference_description(void)
{
    static char text[32768];

    FILE *const handle = fopen(REFERENCE_DESCRIPTION_PATH, "rb");
    TEST_ASSERT_NOT_NULL_MESSAGE(handle, "could not open the reference description");

    const size_t used = fread(text, 1u, sizeof(text) - 1u, handle);
    (void)fclose(handle);
    TEST_ASSERT_TRUE(used > 0u);
    TEST_ASSERT_TRUE(used < sizeof(text) - 1u);

    plant_parameter_error_t fault;
    TEST_ASSERT_TRUE(plant_parameters_load(text, used, &parameters, &fault));
}

/*
 * The limits declaration beside that description, read from the same place for
 * the same reason: a suite carrying its own bounds would keep passing after the
 * declaration the machine actually ships drifted away from it.
 */
static void load_the_reference_limits(void)
{
    static char text[32768];

    FILE *const handle = fopen(REFERENCE_LIMITS_PATH, "rb");
    TEST_ASSERT_NOT_NULL_MESSAGE(handle, "could not open the reference limits declaration");

    const size_t used = fread(text, 1u, sizeof(text) - 1u, handle);
    (void)fclose(handle);
    TEST_ASSERT_TRUE(used > 0u);
    TEST_ASSERT_TRUE(used < sizeof(text) - 1u);

    estimator_limits_error_t fault;
    TEST_ASSERT_TRUE(estimator_limits_load(text, used, &limits, &fault));
}

/* Stand every channel the hardware seam reports up from a model's quantities. */
static void report_from(const plant_model_t *model)
{
    static const plant_quantity_t QUANTITY_FOR_CHANNEL[HW_SENSOR_CHANNEL_COUNT] = {
        [HW_SENSOR_BREW_TEMPERATURE] = PLANT_QUANTITY_BREW_TEMPERATURE_C,
        [HW_SENSOR_STEAM_TEMPERATURE] = PLANT_QUANTITY_STEAM_TEMPERATURE_C,
        [HW_SENSOR_BREW_PRESSURE] = PLANT_QUANTITY_BREW_PRESSURE_BAR,
        [HW_SENSOR_STEAM_PRESSURE] = PLANT_QUANTITY_STEAM_PRESSURE_BAR,
        /*
         * A meter reporting exactly what the model was commanded to move. That
         * is this helper's job -- it stands every channel up from the model, so
         * a suite not interested in the difference has one -- and it is not a
         * claim that the two agree on a machine. Where they come apart is
         * asserted separately, by injecting a rate that differs from the
         * command.
         */
        [HW_SENSOR_FLOW] = PLANT_QUANTITY_BREW_FLOW_ML_PER_S,
        /*
         * The steam knob's channel measures no quantity, so there is none to
         * stand it up from and it is answered here with the count rather than
         * left to take the zeroth entry -- which is a real quantity, and would
         * have the knob report the brew casting's temperature. The loop below
         * skips exactly that entry and stands the channel up at the seam's own
         * cleared value instead: a suite that has not turned the knob has a
         * machine whose knob is not turned, which is a different statement
         * from a channel nobody stood up.
         */
        [HW_SENSOR_STEAM_KNOB] = PLANT_QUANTITY_COUNT,
        /*
         * The supply voltage and current measure no quantity of the plant
         * model, which has no electrical side, so they are answered with the
         * count for the same reason and stood up at zero, inside their spans.
         */
        [HW_SENSOR_MAINS_VOLTAGE] = PLANT_QUANTITY_COUNT,
        [HW_SENSOR_MAINS_CURRENT] = PLANT_QUANTITY_COUNT,
    };

    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        float value = 0.0f;

        if (QUANTITY_FOR_CHANNEL[channel] == PLANT_QUANTITY_COUNT) {
            hw_sim_set_sensor((hw_sensor_channel_t)channel, HW_READING_VALID,
                              HW_READING_DISCRETE_CLEAR);
            continue;
        }
        TEST_ASSERT_TRUE(plant_model_quantity(model, QUANTITY_FOR_CHANNEL[channel], &value));
        hw_sim_set_sensor((hw_sensor_channel_t)channel, HW_READING_VALID, (int32_t)lroundf(value * 1000.0f));
    }
}

/* An actuation this structure answers, at a level that visibly heats. */
static plant_actuation_t heating(void)
{
    plant_actuation_t actuation = {{0u}};

    actuation.level_permille[ACTUATION_CHANNEL_BREW_HEATER] = 600u;
    return actuation;
}

static plant_actuation_t idle(void)
{
    const plant_actuation_t actuation = {{0u}};

    return actuation;
}

void setUp(void)
{
    hw_sim_reset();
    load_the_reference_description();
    load_the_reference_limits();
}

void tearDown(void) {}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C2: The estimator reconstructs a state
/// no sensor channel reports.
///
/// Stepped against readings drawn only from the channels that exist, it answers
/// a state that is none of them. The readings are held at one temperature while
/// the reconstruction starts at another, so a reconstruction that was merely a
/// channel passed through would equal one of the four and is caught.
static void test_a_state_no_channel_reports_is_reconstructed(void)
{
    estimator_t estimator;
    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));

    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        hw_sim_set_sensor((hw_sensor_channel_t)channel, HW_READING_VALID, 80000);
    }

    const plant_actuation_t actuation = heating();
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

    float reconstructed = 0.0f;
    TEST_ASSERT_TRUE(
        estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &reconstructed));
    TEST_ASSERT_TRUE(isfinite(reconstructed));

    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        const hw_reading_t reading = hw_sensor_read((hw_sensor_channel_t)channel);
        TEST_ASSERT_EQUAL_INT(HW_READING_VALID, reading.status);
        TEST_ASSERT_NOT_EQUAL(reading.value_milli, (int32_t)lroundf(reconstructed * 1000.0f));
    }
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C2: The estimator reconstructs a state
/// no sensor channel reports.
///
/// Read before an instance has been initialised, the answer is a refusal rather
/// than a default. A default is indistinguishable from a machine that happens
/// to be at that temperature, and the caller cannot tell it has reconstructed
/// nothing.
static void test_a_state_read_before_initialisation_is_refused(void)
{
    estimator_t estimator;
    float value = -1.0f;

    estimator.ready = false;
    TEST_ASSERT_FALSE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));
    TEST_ASSERT_EQUAL_FLOAT(-1.0f, value);

    TEST_ASSERT_FALSE(estimator_state(NULL, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));
    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    TEST_ASSERT_FALSE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, NULL));
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C2: The estimator reconstructs a state
/// no sensor channel reports.
///
/// A state outside the enumerated set is refused rather than answered, so a
/// caller that has drifted out of the vocabulary finds out rather than reading
/// past the end of it.
static void test_a_state_outside_the_enumerated_set_is_refused(void)
{
    estimator_t estimator;
    float value = -1.0f;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    TEST_ASSERT_FALSE(estimator_state(&estimator, (estimator_state_t)ESTIMATOR_STATE_COUNT, &value));
    TEST_ASSERT_FALSE(
        estimator_state(&estimator, (estimator_state_t)(ESTIMATOR_STATE_COUNT + 1), &value));
    TEST_ASSERT_EQUAL_FLOAT(-1.0f, value);
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C12: The estimator refuses a structure
/// that lacks the state it reconstructs.
///
/// The half of that criterion this build can show: the structure describing the
/// reference machine keeps the state, so initialisation is accepted. The
/// refusal is shown by the suites built against the structures that do not,
/// because a build compiles one structure and this one compiles this.
///
/// SOL-ADMISSION-PROVES-FULL-PAIRING.C2: Every structure the estimator
/// already admits keeps being admitted, unchanged. The structure describing
/// the reference machine answers both names a reconstructed value is reached
/// by, so the widened reachability check that also probes the
/// correction-target state does not newly refuse it here.
///
/// SOL-ADMISSION-PROVES-CORRECTION-WRITABLE.C2: Every structure the estimator
/// already admits keeps being admitted, unchanged. The same structure answers
/// a write of the correction-target state as well as a read of it, so the
/// probe that now writes back what it read does not newly refuse it either.
///
/// SOL-ADMISSION-PROVES-CORRECTION-TAKEN.C2: Every structure the estimator
/// already admits keeps being admitted, and is left as its initialisation set
/// it. The same structure stores what a write gives it, so the probe that now
/// writes a differing value and reads it back is passed, and the held value it
/// restores leaves every state the structure keeps exactly where
/// plant_model_init put it.
static void test_a_structure_that_keeps_the_state_is_accepted(void)
{
    estimator_t estimator;
    plant_model_t initialised;
    float reconstructed = 0.0f;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    TEST_ASSERT_TRUE(
        estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &reconstructed));

    /*
     * Compared as stored patterns rather than as numbers, state by state, for
     * every state the structure keeps: a probe that restored a value equal to
     * the held one but not identical to it, or that restored the state it
     * probed and moved a neighbour, would leave the model somewhere
     * initialisation never put it.
     */
    TEST_ASSERT_TRUE(plant_model_init(&initialised, &parameters));
    unsigned compared = 0u;
    for (unsigned state = 0u; state < (unsigned)PLANT_STATE_COUNT; state++) {
        float admitted = 0.0f;
        float expected = 0.0f;
        char message[96];

        if (!plant_model_state(&initialised, (plant_state_t)state, &expected)) {
            continue;
        }
        (void)snprintf(message, sizeof(message),
                       "state %u was not answered after admission that answered it before", state);
        TEST_ASSERT_TRUE_MESSAGE(
            plant_model_state(&estimator.model, (plant_state_t)state, &admitted), message);
        (void)snprintf(message, sizeof(message),
                       "state %u was displaced by admission from where initialisation put it",
                       state);
        TEST_ASSERT_EQUAL_MEMORY_MESSAGE(&expected, &admitted, sizeof(expected), message);
        compared++;
    }
    TEST_ASSERT_TRUE_MESSAGE(compared > 0u, "no state was compared, so nothing was shown");
}

/// SOL-ADMISSION-PROVES-CORRECTION-TAKEN.C1: A structure is refused admission
/// if the correction-target state does not carry the value written to it.
///
/// The half of that criterion that does not depend on a structure: the value
/// admission writes differs from the held one bit for bit, for every value a
/// state can hold. No structure can be seeded with several of these -- a
/// description's values are finite and in range -- so the derivation is asked
/// directly. A value equal to the held one, or a fixed constant, would let a
/// state that discards what it is given read back as what it was given.
static void test_the_value_admission_writes_differs_from_the_held_one_bit_for_bit(void)
{
    uint32_t signalling_nan_bits = 0x7fa00001u;
    uint32_t negative_nan_bits = 0xffc00000u;
    uint32_t denormal_bits = 0x00000001u;
    float signalling_nan = 0.0f;
    float negative_nan = 0.0f;
    float denormal = 0.0f;
    memcpy(&signalling_nan, &signalling_nan_bits, sizeof(signalling_nan));
    memcpy(&negative_nan, &negative_nan_bits, sizeof(negative_nan));
    memcpy(&denormal, &denormal_bits, sizeof(denormal));

    const float held_values[] = {
        0.0f,     -0.0f,          1.0f,         21.5f,     -21.5f,       FLT_MAX,       -FLT_MAX,
        FLT_MIN,  denormal,       INFINITY,     -INFINITY, NAN,          signalling_nan, negative_nan,
    };

    for (size_t at = 0u; at < sizeof(held_values) / sizeof(held_values[0]); at++) {
        const float held = held_values[at];
        const float probe = estimator_admission_probe_value(held);
        char message[80];

        (void)snprintf(message, sizeof(message), "the value written for held value %zu matches it",
                       at);
        TEST_ASSERT_NOT_EQUAL_MESSAGE(0, memcmp(&held, &probe, sizeof(held)), message);
    }

    /* A held not-a-number stays one: a structure is never handed a value of a
     * kind it was not holding. */
    TEST_ASSERT_TRUE(isnan(estimator_admission_probe_value(NAN)));
    TEST_ASSERT_FALSE(isnan(estimator_admission_probe_value(0.0f)));
    TEST_ASSERT_TRUE(isinf(estimator_admission_probe_value(INFINITY)));
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C12: The estimator refuses a structure
/// that lacks the state it reconstructs.
///
/// A record it cannot initialise a model from is refused on the same terms, and
/// leaves the instance answering nothing rather than half-built.
static void test_an_instance_with_no_record_is_refused_and_answers_nothing(void)
{
    estimator_t estimator;
    float value = -1.0f;

    TEST_ASSERT_FALSE(estimator_init(&estimator, NULL, &limits));
    TEST_ASSERT_FALSE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));
    TEST_ASSERT_FALSE(estimator_init(NULL, &parameters, &limits));

    const plant_actuation_t actuation = idle();
    TEST_ASSERT_FALSE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C3: A reconstructed state converges on
/// the truth the plant model holds.
///
/// A reference instance is run as the truth and reports only what the hardware
/// seam exposes as channels; the estimator is started from a state deliberately
/// displaced from it and is given nothing else. What is asserted is the
/// direction of travel: the error in the state no channel reports falls, and
/// stays fallen rather than growing or ringing. An accuracy figure against a
/// real machine is not asserted, and none could be before coefficients are
/// measured.
static void test_the_reconstruction_converges_on_the_models_own_truth(void)
{
    plant_model_t truth;
    estimator_t estimator;

    TEST_ASSERT_TRUE(plant_model_init(&truth, &parameters));

    /*
     * Displace the truth from where an estimator would start: both settle at
     * the declared ambient, so run the truth away from it first.
     *
     * This stretch is longer than it once was, and the reason is in the plant
     * rather than here. The state being displaced is the water on its way to the
     * group, and with the pump closed the only thing bringing it up is now
     * conduction from the casting -- a far slower path than the residence time
     * the description used to carry a single constant for. Four seconds of
     * heating no longer moves it a degree. Nothing about what this test asserts
     * changed; it just has to wait for the machine it is asserting about.
     */
    const plant_actuation_t actuation = heating();
    for (int i = 0; i < 2000; i++) {
        TEST_ASSERT_TRUE(plant_model_step(&truth, &actuation, 0.0f, STEP_INTERVAL_MS));
    }

    report_from(&truth);
    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));

    float truth_outlet = 0.0f;
    float estimated_outlet = 0.0f;
    TEST_ASSERT_TRUE(plant_model_state(&truth, PLANT_STATE_BREW_OUTLET_TEMPERATURE_C, &truth_outlet));
    TEST_ASSERT_TRUE(
        estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &estimated_outlet));

    const float displaced = fabsf(truth_outlet - estimated_outlet);
    TEST_ASSERT_TRUE_MESSAGE(displaced > 1.0f, "the estimator did not start away from the truth");

    /*
     * And the run has to be long enough for the slowest path the correction
     * reaches this state through. The sensor is on the casting; the water is
     * brought to the casting by conduction while nothing is drawn, and that is
     * the constant the error decays on once the casting itself is right. A run
     * of a few of those constants is what "converged" can be asserted over, and
     * the settling stretch below is half of it for the same reason.
     */
    static const int STEPS = 12000;
    float worst_after_settling = 0.0f;
    float error = displaced;
    for (int step = 0; step < STEPS; step++) {
        TEST_ASSERT_TRUE(plant_model_step(&truth, &actuation, 0.0f, STEP_INTERVAL_MS));
        report_from(&truth);
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

        TEST_ASSERT_TRUE(
            plant_model_state(&truth, PLANT_STATE_BREW_OUTLET_TEMPERATURE_C, &truth_outlet));
        TEST_ASSERT_TRUE(
            estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &estimated_outlet));
        error = fabsf(truth_outlet - estimated_outlet);
        TEST_ASSERT_TRUE_MESSAGE(isfinite(error), "the reconstruction left the finite numbers");

        /* Once past the settling stretch, the error must stay down rather than
         * dip through the truth and climb out the far side. */
        if (step >= STEPS / 2 && error > worst_after_settling) {
            worst_after_settling = error;
        }
    }

    TEST_ASSERT_TRUE_MESSAGE(error < displaced / 10.0f, "the reconstruction did not converge");
    TEST_ASSERT_TRUE_MESSAGE(worst_after_settling < displaced / 10.0f,
                             "the reconstruction did not stay converged");
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C8: The estimator reports the difference
/// between each predicted and observed measurement.
///
/// The sign and the magnitude follow the discrepancy that was imposed rather
/// than sitting at zero. Both directions are driven, so a residual that
/// reported a magnitude without a sign would be caught.
static void test_the_residual_follows_the_imposed_discrepancy(void)
{
    static const int32_t OBSERVED[] = {15000, 25000};
    static const int STANDS[] = {1, -1};

    for (unsigned i = 0u; i < sizeof(OBSERVED) / sizeof(OBSERVED[0]); i++) {
        estimator_t estimator;
        hw_sim_reset();
        TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));

        /* The model settles at the declared ambient of 20 degrees; the reading
         * is stood up either side of it. */
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, OBSERVED[i]);

        const plant_actuation_t actuation = idle();
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

        int32_t residual = 0;
        TEST_ASSERT_TRUE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));
        TEST_ASSERT_EQUAL_INT(STANDS[i], (residual > 0) ? 1 : -1);
        TEST_ASSERT_INT32_WITHIN(50, 20000 - OBSERVED[i], residual);
    }
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C8: The estimator reports the difference
/// between each predicted and observed measurement.
///
/// A channel the step did not correct against reports no residual at all, which
/// is a different answer from a residual of zero: the first says the estimator
/// has nothing to say about that channel, the second says the prediction and
/// the observation agreed. A caller acting on drift needs to tell them apart.
static void test_a_channel_not_corrected_against_reports_no_residual(void)
{
    estimator_t estimator;
    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));

    /* The brew channel agrees with the model exactly; the rest report nothing. */
    float predicted = 0.0f;
    TEST_ASSERT_TRUE(
        plant_model_quantity(&estimator.model, PLANT_QUANTITY_BREW_TEMPERATURE_C, &predicted));
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, (int32_t)lroundf(predicted * 1000.0f));

    const plant_actuation_t actuation = idle();
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

    int32_t residual = -1;
    TEST_ASSERT_TRUE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));
    TEST_ASSERT_EQUAL_INT32(0, residual);

    for (unsigned channel = 1u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        int32_t untouched = 12345;
        TEST_ASSERT_FALSE(
            estimator_residual(&estimator, (hw_sensor_channel_t)channel, &untouched));
        TEST_ASSERT_EQUAL_INT32(12345, untouched);
    }

    int32_t beyond = 0;
    TEST_ASSERT_FALSE(estimator_residual(&estimator, (hw_sensor_channel_t)HW_SENSOR_CHANNEL_COUNT,
                                         &beyond));
    TEST_ASSERT_FALSE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, NULL));
    TEST_ASSERT_FALSE(estimator_residual(NULL, HW_SENSOR_BREW_TEMPERATURE, &beyond));
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C9: The reported residual is the one the
/// correction step used.
///
/// A second instance is advanced identically and left uncorrected, which is what
/// the estimator predicted before it corrected anything. The reported residual
/// has to be that prediction minus the observation, and the amount taken out of
/// the state has to be that same residual scaled -- established by driving two
/// different discrepancies and requiring the same proportion of each to have
/// been acted on. A residual recomputed for the report would agree with the one
/// used only by coincidence, and only until either was touched.
static void test_the_reported_residual_is_the_one_the_correction_used(void)
{
    static const int32_t OBSERVED[] = {15000, 25000};
    float acted_on_fraction[2] = {0.0f, 0.0f};

    for (unsigned i = 0u; i < sizeof(OBSERVED) / sizeof(OBSERVED[0]); i++) {
        estimator_t estimator;
        plant_model_t uncorrected;

        hw_sim_reset();
        TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
        TEST_ASSERT_TRUE(plant_model_init(&uncorrected, &parameters));
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, OBSERVED[i]);

        const plant_actuation_t actuation = heating();
        TEST_ASSERT_TRUE(plant_model_step(&uncorrected, &actuation, 0.0f, STEP_INTERVAL_MS));
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

        float predicted = 0.0f;
        TEST_ASSERT_TRUE(
            plant_model_quantity(&uncorrected, PLANT_QUANTITY_BREW_TEMPERATURE_C, &predicted));

        int32_t residual = 0;
        TEST_ASSERT_TRUE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));
        TEST_ASSERT_EQUAL_INT32((int32_t)lroundf(predicted * 1000.0f) - OBSERVED[i], residual);
        TEST_ASSERT_NOT_EQUAL(0, residual);

        float corrected = 0.0f;
        TEST_ASSERT_TRUE(plant_model_state(
            &estimator.model, PLANT_STATE_BREW_HEATED_MASS_TEMPERATURE_C, &corrected));

        acted_on_fraction[i] = (predicted - corrected) / ((float)residual / 1000.0f);
    }

    /* Some of the reported difference was taken out, in the direction that
     * closes it, and the same proportion of each. */
    TEST_ASSERT_TRUE(acted_on_fraction[0] > 0.0f);
    TEST_ASSERT_TRUE(acted_on_fraction[0] <= 1.0f);
    TEST_ASSERT_FLOAT_WITHIN(0.001f, acted_on_fraction[0], acted_on_fraction[1]);
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C9: The reported residual is the one the
/// correction step used.
///
/// A step that corrects nothing reports nothing, rather than the difference the
/// step before it acted on. A stale residual read as a fresh one reports a
/// disagreement the machine is no longer in.
static void test_a_step_that_corrects_nothing_reports_no_residual(void)
{
    estimator_t estimator;
    int32_t residual = 0;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, 15000);

    const plant_actuation_t actuation = idle();
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    TEST_ASSERT_TRUE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));

    /* The reading is withdrawn: the model still advances, and corrects nothing. */
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 15000);
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    TEST_ASSERT_FALSE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));

    /* And a step the seam refuses leaves none behind either. */
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, 15000);
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    TEST_ASSERT_TRUE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));
    TEST_ASSERT_FALSE(estimator_step(&estimator, &actuation, 0u));
    TEST_ASSERT_FALSE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C2: The estimator reconstructs a state
/// no sensor channel reports.
///
/// The reconstruction keeps running when a reading is withdrawn: the model is
/// what carries it, and the correction is what a reading contributes. This is
/// the regression guard on the estimator being a model that is corrected rather
/// than a reading that is passed through.
static void test_the_reconstruction_survives_a_withdrawn_reading(void)
{
    estimator_t estimator;
    float before = 0.0f;
    float after = 0.0f;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);

    /*
     * Kept inside the declared tolerance window, which is what makes this a
     * statement about the model carrying the reconstruction rather than about
     * how long it may do so. Where the window runs out is a different property
     * with its own tests; running past it here would fail this one for a reason
     * it is not asserting.
     */
    const plant_actuation_t actuation = heating();
    TEST_ASSERT_TRUE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &before));
    for (int i = 0; i < 40; i++) {
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    }
    TEST_ASSERT_TRUE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &after));

    TEST_ASSERT_TRUE(isfinite(after));
    TEST_ASSERT_TRUE_MESSAGE(after > before, "the heated water did not warm without a reading");
}


/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C8: The estimator reports the difference
/// between each predicted and observed measurement.
///
/// Every channel, not the one the control law happens to read. Each is stood
/// away from what the model predicts by a different amount and in a different
/// direction, in that channel's own unit, so a correspondence that had two
/// channels crossed, or that corrected against one and reported the rest as
/// absent, is caught rather than passing on the strength of the brew channel
/// alone.
static void test_every_channel_reports_its_own_difference(void)
{
    /*
     * Each offset is large enough to be unmistakable and small enough that the
     * reading it produces is still one the machine could plausibly report. A
     * discrepancy is what this test imposes; an absurdity is not, and a channel
     * driven outside its declared bounds would be skipped rather than corrected
     * against -- which would make this test fail for the plausibility rule's
     * reason instead of its own.
     */
    static const int32_t OFFSET_MILLI[HW_SENSOR_CHANNEL_COUNT] = {
        [HW_SENSOR_BREW_TEMPERATURE] = -4000,
        [HW_SENSOR_STEAM_TEMPERATURE] = 9000,
        [HW_SENSOR_BREW_PRESSURE] = -2500,
        [HW_SENSOR_STEAM_PRESSURE] = 750,
        [HW_SENSOR_FLOW] = -1200,
        /*
         * The knob's channel is offset by nothing, because there is nothing it
         * could be offset from: it carries one of two answers rather than a
         * figure, and moving it a little would produce a reading the seam does
         * not admit rather than a discrepancy. It is still driven below, at the
         * seam's cleared value, so it is not the one channel this test leaves
         * alone.
         */
        [HW_SENSOR_STEAM_KNOB] = 0,
        [HW_SENSOR_MAINS_VOLTAGE] = 0,
        [HW_SENSOR_MAINS_CURRENT] = 0,
    };
    static const plant_quantity_t QUANTITY_FOR_CHANNEL[HW_SENSOR_CHANNEL_COUNT] = {
        [HW_SENSOR_BREW_TEMPERATURE] = PLANT_QUANTITY_BREW_TEMPERATURE_C,
        [HW_SENSOR_STEAM_TEMPERATURE] = PLANT_QUANTITY_STEAM_TEMPERATURE_C,
        [HW_SENSOR_BREW_PRESSURE] = PLANT_QUANTITY_BREW_PRESSURE_BAR,
        [HW_SENSOR_STEAM_PRESSURE] = PLANT_QUANTITY_STEAM_PRESSURE_BAR,
        [HW_SENSOR_FLOW] = PLANT_QUANTITY_BREW_FLOW_ML_PER_S,
        /*
         * Answered with the count rather than left to take the zeroth entry,
         * which is a real quantity: the knob's channel measures none, and the
         * loop below reads that answer and stands the channel up at the seam's
         * own cleared value instead of at a prediction that does not exist.
         */
        [HW_SENSOR_STEAM_KNOB] = PLANT_QUANTITY_COUNT,
        /*
         * The supply voltage and current measure no quantity of the plant
         * model, which has no electrical side, so they are answered with the
         * count for the same reason and stood up at zero, inside their spans.
         */
        [HW_SENSOR_MAINS_VOLTAGE] = PLANT_QUANTITY_COUNT,
        [HW_SENSOR_MAINS_CURRENT] = PLANT_QUANTITY_COUNT,
    };
    /*
     * Whether each channel is one a residual can exist for at all. Every
     * channel is still driven -- a channel left undriven here would be one
     * nothing in this suite stands away from its prediction -- but a channel
     * nothing is corrected against reports no difference rather than a wrong
     * one, and requiring a residual of it would fail this test for a property
     * it is not asserting.
     */
    static const bool CORRECTED_AGAINST[HW_SENSOR_CHANNEL_COUNT] = {
        [HW_SENSOR_BREW_TEMPERATURE] = true,
        [HW_SENSOR_STEAM_TEMPERATURE] = true,
        [HW_SENSOR_BREW_PRESSURE] = true,
        [HW_SENSOR_STEAM_PRESSURE] = true,
        [HW_SENSOR_FLOW] = false,
        [HW_SENSOR_STEAM_KNOB] = false,
        [HW_SENSOR_MAINS_VOLTAGE] = false,
        [HW_SENSOR_MAINS_CURRENT] = false,
    };

    estimator_t estimator;
    plant_model_t uncorrected;
    int32_t predicted_milli[HW_SENSOR_CHANNEL_COUNT];

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    TEST_ASSERT_TRUE(plant_model_init(&uncorrected, &parameters));

    /*
     * The reading each channel will be stood up at is the prediction it is about
     * to make, moved by that channel's offset. The prediction comes from a second
     * instance advanced identically and left uncorrected, so the expected
     * difference is known before the estimator is asked for it.
     */
    const plant_actuation_t actuation = heating();
    TEST_ASSERT_TRUE(plant_model_step(&uncorrected, &actuation, 0.0f, STEP_INTERVAL_MS));

    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        float predicted = 0.0f;

        if (QUANTITY_FOR_CHANNEL[channel] == PLANT_QUANTITY_COUNT) {
            predicted_milli[channel] = HW_READING_DISCRETE_CLEAR;
            hw_sim_set_sensor((hw_sensor_channel_t)channel, HW_READING_VALID,
                              HW_READING_DISCRETE_CLEAR);
            continue;
        }
        TEST_ASSERT_TRUE(
            plant_model_quantity(&uncorrected, QUANTITY_FOR_CHANNEL[channel], &predicted));
        predicted_milli[channel] = (int32_t)lroundf(predicted * 1000.0f);
        hw_sim_set_sensor((hw_sensor_channel_t)channel, HW_READING_VALID,
                          predicted_milli[channel] - OFFSET_MILLI[channel]);
    }

    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        char message[96];
        int32_t residual = 0;

        if (!CORRECTED_AGAINST[channel]) {
            (void)snprintf(message, sizeof(message),
                           "channel %u reported a residual with nothing corrected against it",
                           channel);
            TEST_ASSERT_FALSE_MESSAGE(
                estimator_residual(&estimator, (hw_sensor_channel_t)channel, &residual), message);
            continue;
        }

        (void)snprintf(message, sizeof(message), "channel %u reported no residual", channel);
        TEST_ASSERT_TRUE_MESSAGE(
            estimator_residual(&estimator, (hw_sensor_channel_t)channel, &residual), message);

        (void)snprintf(message, sizeof(message), "channel %u reported the wrong difference",
                       channel);
        TEST_ASSERT_EQUAL_INT32_MESSAGE(OFFSET_MILLI[channel], residual, message);
    }
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C8: The estimator reports the difference
/// between each predicted and observed measurement.
///
/// A channel's correction lands on the state that channel observes and on no
/// other. A correspondence with two entries crossed would subtract a
/// disagreement measured in one unit from a state held in another, on every
/// step, and go on reporting residuals that look ordinary -- so the states that
/// were not observed are required to be exactly where the uncorrected model
/// left them.
static void test_a_channels_correction_lands_on_its_own_state_and_no_other(void)
{
    static const plant_state_t OBSERVED_BY_A_CHANNEL[] = {
        PLANT_STATE_BREW_HEATED_MASS_TEMPERATURE_C,
        PLANT_STATE_STEAM_TEMPERATURE_C,
        PLANT_STATE_BREW_PRESSURE_BAR,
        PLANT_STATE_STEAM_PRESSURE_BAR,
    };

    estimator_t estimator;
    plant_model_t uncorrected;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    TEST_ASSERT_TRUE(plant_model_init(&uncorrected, &parameters));

    /* Only the brew temperature is observed; every other channel stays silent. */
    float predicted_brew = 0.0f;
    const plant_actuation_t actuation = heating();
    TEST_ASSERT_TRUE(plant_model_step(&uncorrected, &actuation, 0.0f, STEP_INTERVAL_MS));
    TEST_ASSERT_TRUE(
        plant_model_quantity(&uncorrected, PLANT_QUANTITY_BREW_TEMPERATURE_C, &predicted_brew));
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID,
                      (int32_t)lroundf(predicted_brew * 1000.0f) + 6000);

    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

    /* The state that channel observes moved, and moved toward the reading. */
    float corrected = 0.0f;
    TEST_ASSERT_TRUE(plant_model_state(&estimator.model,
                                       PLANT_STATE_BREW_HEATED_MASS_TEMPERATURE_C, &corrected));
    TEST_ASSERT_TRUE(corrected > predicted_brew);

    /* Every state no channel reported stayed exactly where the equations left it. */
    for (unsigned i = 1u; i < sizeof(OBSERVED_BY_A_CHANNEL) / sizeof(OBSERVED_BY_A_CHANNEL[0]);
         i++) {
        float untouched = 0.0f;
        float advanced = 0.0f;
        char message[96];

        TEST_ASSERT_TRUE(plant_model_state(&estimator.model, OBSERVED_BY_A_CHANNEL[i], &advanced));
        TEST_ASSERT_TRUE(plant_model_state(&uncorrected, OBSERVED_BY_A_CHANNEL[i], &untouched));

        (void)snprintf(message, sizeof(message), "state %d moved with no channel reporting it",
                       (int)OBSERVED_BY_A_CHANNEL[i]);
        TEST_ASSERT_EQUAL_FLOAT_MESSAGE(untouched, advanced, message);
    }

    /* And the state no channel observes at all is the reconstruction itself. */
    float reconstructed = 0.0f;
    float unreconstructed = 0.0f;
    TEST_ASSERT_TRUE(
        estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &reconstructed));
    TEST_ASSERT_TRUE(
        plant_model_state(&uncorrected, PLANT_STATE_BREW_OUTLET_TEMPERATURE_C, &unreconstructed));
    TEST_ASSERT_EQUAL_FLOAT(unreconstructed, reconstructed);
}

/// SOL-UNMEASURED-STATE-RECONSTRUCTION.C2: The estimator reconstructs a state
/// no sensor channel reports.
///
/// A reconstruction that is not a number is refused rather than handed back. It
/// is reached by writing one into the model through the seam, which is the same
/// route the correction takes, so this is the shape a correction driven somewhere
/// absurd would arrive in.
static void test_a_reconstruction_that_is_not_a_number_is_refused(void)
{
    estimator_t estimator;
    float value = -1.0f;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    TEST_ASSERT_TRUE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));

    TEST_ASSERT_TRUE(plant_model_set_state(&estimator.model,
                                           PLANT_STATE_BREW_OUTLET_TEMPERATURE_C, (float)NAN));
    value = -1.0f;
    TEST_ASSERT_FALSE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));
    TEST_ASSERT_EQUAL_FLOAT(-1.0f, value);

    TEST_ASSERT_TRUE(plant_model_set_state(&estimator.model,
                                           PLANT_STATE_BREW_OUTLET_TEMPERATURE_C, (float)INFINITY));
    TEST_ASSERT_FALSE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));

    /* And it comes back when the model holds a number again. */
    TEST_ASSERT_TRUE(
        plant_model_set_state(&estimator.model, PLANT_STATE_BREW_OUTLET_TEMPERATURE_C, 42.0f));
    TEST_ASSERT_TRUE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));
    TEST_ASSERT_EQUAL_FLOAT(42.0f, value);
}


/*
 * A limits record built from text the test writes, for the cases that need
 * bounds or a window the shipped declaration does not have. The shipped one is
 * exercised by every other test in this suite through setUp; these are for
 * asking what happens at a boundary, which means choosing where the boundary
 * is.
 */
static estimator_limits_t limits_from(const char *text)
{
    estimator_limits_t built;
    estimator_limits_error_t fault;

    TEST_ASSERT_TRUE_MESSAGE(estimator_limits_load(text, strlen(text), &built, &fault),
                             "the suite's own limits declaration was refused");
    return built;
}

/* Stand every channel up at one reading, so a test varies only the one it means to. */
static void report_everything_at(int32_t milli)
{
    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        hw_sim_set_sensor((hw_sensor_channel_t)channel, HW_READING_VALID, milli);
    }
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C2: A reading outside its declared bounds is
/// not corrected against.
///
/// The absurd reading and the absent one must land in the same place, which is
/// what "treated exactly as one the seam could not obtain" means. Two instances
/// are advanced identically and differ only in whether the brew channel reports
/// nine hundred degrees or reports nothing; a reconstruction that had been
/// dragged toward the absurd value would end somewhere the other did not.
static void test_a_reading_outside_its_declared_bounds_is_not_corrected_against(void)
{
    estimator_t dragged;
    estimator_t withheld;

    TEST_ASSERT_TRUE(estimator_init(&dragged, &parameters, &limits));
    TEST_ASSERT_TRUE(estimator_init(&withheld, &parameters, &limits));

    const plant_actuation_t actuation = heating();

    for (unsigned step = 0u; step < 8u; step++) {
        report_everything_at(40000);
        /* Far above the declared high for a temperature channel. */
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, 900000);
        TEST_ASSERT_TRUE(estimator_step(&dragged, &actuation, STEP_INTERVAL_MS));

        report_everything_at(40000);
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);
        TEST_ASSERT_TRUE(estimator_step(&withheld, &actuation, STEP_INTERVAL_MS));
    }

    float from_absurd = 0.0f;
    float from_absent = 0.0f;
    TEST_ASSERT_TRUE(estimator_state(&dragged, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &from_absurd));
    TEST_ASSERT_TRUE(estimator_state(&withheld, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &from_absent));
    TEST_ASSERT_EQUAL_FLOAT(from_absent, from_absurd);

    /* And it reports no residual for the channel it did not correct against. */
    int32_t residual = 0;
    TEST_ASSERT_FALSE(estimator_residual(&dragged, HW_SENSOR_BREW_TEMPERATURE, &residual));
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C2: A reading outside its declared bounds is
/// not corrected against.
///
/// The bounds themselves and the values immediately beyond them, rather than
/// one convenient value well inside the span. A boundary is the cheapest place
/// for the comparison to be written the wrong way round, and the cheapest place
/// to notice that it was: an inclusive bound tested only at the middle passes
/// whether it is inclusive or not.
static void test_each_declared_bound_is_believed_and_the_step_beyond_it_is_not(void)
{
    static const char DECLARATION[] = "@describes-no-machine\n"
                                      "brew-temperature = 20000 .. 60000\n"
                                      "steam-temperature = -10000 .. 250000\n"
                                      "brew-pressure = -1000 .. 20000\n"
                                      "steam-pressure = -1000 .. 20000\n"
                                      "flow = -1000 .. 20000\n"
                                      "steam-knob = 0 .. 1000\n"
                                      "mains-voltage = 0 .. 1441200\n"
                                      "mains-current = 0 .. 37500\n"
                                      "loss-tolerance-window-ms = 500\n"
                                      "excursion-bound-milli-c = 15000\n";
    static const struct {
        int32_t reading;
        bool believed;
        const char *what;
    } CASES[] = {
        {20000, true, "the declared low"},
        {60000, true, "the declared high"},
        {19999, false, "one thousandth below the declared low"},
        {60001, false, "one thousandth above the declared high"},
    };

    const estimator_limits_t narrow = limits_from(DECLARATION);
    const plant_actuation_t actuation = heating();

    for (size_t i = 0u; i < sizeof(CASES) / sizeof(CASES[0]); i++) {
        estimator_t estimator;
        int32_t residual = 0;

        TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &narrow));
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, CASES[i].reading);
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

        const bool corrected =
            estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual);
        TEST_ASSERT_EQUAL_MESSAGE(CASES[i].believed, corrected, CASES[i].what);
    }
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C3: A reconstructed state stays usable across
/// a gap in the observations it depends on.
///
/// Inside the window the reconstruction runs on prediction and is still
/// answered, and it is still the model's own trajectory rather than a held
/// value: a reference instance advanced identically with no correction to apply
/// is where it should be, and an estimator that had frozen instead of predicting
/// would part company with it.
static void test_a_state_stays_usable_across_a_gap_in_what_it_depends_on(void)
{
    estimator_t estimator;
    plant_model_t predicted;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));
    TEST_ASSERT_TRUE(plant_model_init(&predicted, &parameters));

    const plant_actuation_t actuation = heating();

    /* Withdrawn for a run well inside the shipped window of five hundred. */
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_BREW_PRESSURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_STEAM_PRESSURE, HW_READING_FAILED, 0);

    for (unsigned step = 0u; step < 20u; step++) {
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
        TEST_ASSERT_TRUE(plant_model_step(&predicted, &actuation, 0.0f, STEP_INTERVAL_MS));
    }

    float reconstructed = 0.0f;
    float expected = 0.0f;
    TEST_ASSERT_TRUE(
        estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &reconstructed));
    TEST_ASSERT_TRUE(
        plant_model_state(&predicted, PLANT_STATE_BREW_OUTLET_TEMPERATURE_C, &expected));
    TEST_ASSERT_EQUAL_FLOAT(expected, reconstructed);
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C3: A reconstructed state stays usable across
/// a gap in the observations it depends on.
///
/// A channel this state does not rest on cannot starve it. The steam channels
/// and the brew pressure reach no state the caller asked for, so withdrawing
/// them for far longer than the window leaves the brew temperature answering --
/// a rule keyed on channels rather than on states would have stopped the
/// machine for a sensor that has nothing to do with what it was controlling.
static void test_a_gap_in_a_channel_the_state_does_not_depend_on_leaves_it_answering(void)
{
    estimator_t estimator;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));

    const plant_actuation_t actuation = heating();

    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_BREW_PRESSURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_STEAM_PRESSURE, HW_READING_FAILED, 0);

    /* Far beyond the window, so a channel-keyed rule would certainly have fired. */
    for (unsigned step = 0u; step < 200u; step++) {
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, 40000);
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    }

    float reconstructed = 0.0f;
    TEST_ASSERT_TRUE(
        estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &reconstructed));
    TEST_ASSERT_TRUE(isfinite(reconstructed));
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C4: The reconstruction is refused once it has
/// travelled past its declared excursion bound.
///
/// The distance and the window are separate refusals, and this is the one that
/// establishes it: the window is set far wider than the run lasts, so a refusal
/// arriving here is the distance and cannot be the window. The bound is small
/// enough that ordinary heating reaches it, which is what makes the arrival
/// observable at all -- on the shipped declaration the excursion bound is
/// reached by a model that has diverged rather than by one that is merely warm.
static void test_the_reconstruction_is_refused_past_its_declared_excursion_bound(void)
{
    static const char DECLARATION[] = "@describes-no-machine\n"
                                      "brew-temperature = -10000 .. 250000\n"
                                      "steam-temperature = -10000 .. 250000\n"
                                      "brew-pressure = -1000 .. 20000\n"
                                      "steam-pressure = -1000 .. 20000\n"
                                      "flow = -1000 .. 20000\n"
                                      "steam-knob = 0 .. 1000\n"
                                      "mains-voltage = 0 .. 1441200\n"
                                      "mains-current = 0 .. 37500\n"
                                      "loss-tolerance-window-ms = 4000000\n"
                                      "excursion-bound-milli-c = 1000\n";
    const estimator_limits_t tight = limits_from(DECLARATION);

    estimator_t estimator;
    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &tight));

    /* One observation, to establish where the travel is measured from. */
    report_everything_at(20000);
    const plant_actuation_t actuation = heating();
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

    float anchored_at = 0.0f;
    TEST_ASSERT_TRUE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &anchored_at));

    /* Then the observations stop and the heater stays on. */
    for (unsigned channel = 0u; channel < (unsigned)HW_SENSOR_CHANNEL_COUNT; channel++) {
        hw_sim_set_sensor((hw_sensor_channel_t)channel, HW_READING_FAILED, 0);
    }

    bool refused = false;
    float last_answered = anchored_at;
    float when_refused = anchored_at;
    unsigned elapsed_ms = 0u;
    for (unsigned step = 0u; step < 4000u && !refused; step++) {
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
        elapsed_ms += STEP_INTERVAL_MS;

        float value = 0.0f;
        if (estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value)) {
            last_answered = value;
        } else {
            refused = true;
            /*
             * Read through the plant seam rather than through the estimator,
             * because the estimator is exactly what has just declined to answer.
             * This is where the reconstruction stood on the step that was
             * refused, which is the other side of the bound.
             */
            TEST_ASSERT_TRUE(plant_model_state(&estimator.model,
                                               PLANT_STATE_BREW_OUTLET_TEMPERATURE_C,
                                               &when_refused));
        }
    }

    TEST_ASSERT_TRUE_MESSAGE(refused, "the reconstruction was never refused");

    /* The window had not run out, so the distance is what refused it. */
    TEST_ASSERT_TRUE_MESSAGE(elapsed_ms < tight.tolerance_window_ms,
                             "the window expired first, so this establishes nothing about the "
                             "excursion bound");

    /*
     * Both sides of the declared distance, so the refusal is pinned to it
     * rather than merely shown to arrive eventually. The last answer given was
     * still inside the bound, and the step that was refused had travelled past
     * it: a refusal at half the declared distance fails the first of these, and
     * one arriving late fails the second. Asserting only the first would pass
     * for every threshold at or below the one declared.
     */
    const float bound = (float)tight.excursion_bound_milli / 1000.0f;
    TEST_ASSERT_TRUE_MESSAGE(fabsf(last_answered - anchored_at) <= bound,
                             "a reconstruction inside the declared distance was refused");
    TEST_ASSERT_TRUE_MESSAGE(fabsf(when_refused - anchored_at) > bound,
                             "the refusal arrived before the declared distance was passed");
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C5: A state whose observations stop for longer
/// than the declared window becomes unusable.
///
/// The window is carried to its edge and one interval past it, so the test says
/// where the refusal arrives rather than only that one eventually does. Then the
/// channel is restored, and the elapsed figure clearing is shown by the state
/// answering again on the next accepted observation -- a figure that only ever
/// grew would leave a machine that had recovered permanently refused.
static void test_a_state_becomes_unusable_past_the_window_and_recovers_after_it(void)
{
    static const char DECLARATION[] = "@describes-no-machine\n"
                                      "brew-temperature = -10000 .. 250000\n"
                                      "steam-temperature = -10000 .. 250000\n"
                                      "brew-pressure = -1000 .. 20000\n"
                                      "steam-pressure = -1000 .. 20000\n"
                                      "flow = -1000 .. 20000\n"
                                      "steam-knob = 0 .. 1000\n"
                                      "mains-voltage = 0 .. 1441200\n"
                                      "mains-current = 0 .. 37500\n"
                                      "loss-tolerance-window-ms = 100\n"
                                      "excursion-bound-milli-c = 250000\n";
    const estimator_limits_t brief = limits_from(DECLARATION);

    estimator_t estimator;
    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &brief));

    report_everything_at(20000);
    const plant_actuation_t actuation = idle();
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);

    /* Ten steps of ten milliseconds is exactly the window, and still answered. */
    float value = 0.0f;
    for (unsigned step = 0u; step < 10u; step++) {
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
        TEST_ASSERT_TRUE_MESSAGE(
            estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value),
            "the state was refused inside the declared window");
    }

    /* One interval past it, and it is not. */
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    TEST_ASSERT_FALSE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));

    /* Restored, and the next accepted observation clears it. */
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, 20000);
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    TEST_ASSERT_TRUE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));

    int32_t residual = 0;
    TEST_ASSERT_TRUE(estimator_residual(&estimator, HW_SENSOR_BREW_TEMPERATURE, &residual));
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C5: A state whose observations stop for longer
/// than the declared window becomes unusable.
///
/// An implausible reading starves the state exactly as an absent one does. It is
/// the same path by construction, and this is what would notice if the two were
/// ever separated -- a channel reading absurdly for a minute must not read as
/// freshly observed.
static void test_a_persistently_implausible_reading_starves_the_state_too(void)
{
    estimator_t estimator;

    TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));

    const plant_actuation_t actuation = idle();

    report_everything_at(20000);
    TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

    /* Arriving intact every step, and absurd every step. */
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, 900000);
    for (unsigned step = 0u; step < 60u; step++) {
        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
    }

    float value = 0.0f;
    TEST_ASSERT_FALSE(estimator_state(&estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value));
}

/// SOL-USABLE-ESTIMATE-EVERY-STEP.C1: Every plant description declares plausible
/// bounds for the channels it is corrected against.
///
/// The two figures that are not about any one channel, at and either side of
/// what each admits. A window is a span of time, so a negative one is not a
/// shorter one; an excursion bound is a distance the estimate may travel, so a
/// bound of nothing admits no movement at all and would refuse every
/// reconstruction it was asked about rather than bounding one.
///
/// The upper end of the window is here because the arithmetic that judges it is
/// the kind that reads correctly and compiles differently: the figure arrives as
/// a long, the bound it is compared against is unsigned, and a comparison
/// written across that line behaves one way where long is 64 bits and another
/// where it is 32. This suite runs on the host and cannot tell those apart, so
/// what it pins is the meaning; that the target agrees is the emulation tier's
/// to establish against the shipping binary.
static void test_a_window_or_a_distance_outside_what_it_admits_is_refused(void)
{
    static const struct {
        const char *figures;
        bool admitted;
        const char *what;
    } CASES[] = {
        {"loss-tolerance-window-ms = 0\nexcursion-bound-milli-c = 15000\n", true,
         "a window of nothing tolerates no gap and is a declaration somebody may mean"},
        {"loss-tolerance-window-ms = -1\nexcursion-bound-milli-c = 15000\n", false,
         "a negative span of time"},
        {"loss-tolerance-window-ms = 4294967295\nexcursion-bound-milli-c = 15000\n", true,
         "the widest window the figure is held in can carry"},
        {"loss-tolerance-window-ms = 500\nexcursion-bound-milli-c = 0\n", false,
         "a distance of nothing, which no moving estimate could satisfy"},
        {"loss-tolerance-window-ms = 500\nexcursion-bound-milli-c = -1\n", false,
         "a negative distance"},
        {"loss-tolerance-window-ms = 500\nexcursion-bound-milli-c = 1\n", true,
         "the smallest distance that still admits a stationary estimate"},
    };

    for (size_t i = 0u; i < sizeof(CASES) / sizeof(CASES[0]); i++) {
        char text[512];
        (void)snprintf(text, sizeof(text),
                       "@describes-no-machine\n"
                       "brew-temperature = -10000 .. 250000\n"
                       "steam-temperature = -10000 .. 250000\n"
                       "brew-pressure = -1000 .. 20000\n"
                       "steam-pressure = -1000 .. 20000\n"
                       "flow = -1000 .. 20000\n"
                       "steam-knob = 0 .. 1000\n"
                       "mains-voltage = 0 .. 1441200\n"
                       "mains-current = 0 .. 37500\n"
                       "%s",
                       CASES[i].figures);

        estimator_limits_t built;
        estimator_limits_error_t fault;
        const bool loaded = estimator_limits_load(text, strlen(text), &built, &fault);

        TEST_ASSERT_EQUAL_MESSAGE(CASES[i].admitted, loaded, CASES[i].what);
        if (!loaded) {
            TEST_ASSERT_NOT_EQUAL(ESTIMATOR_LIMITS_OK, fault.fault);
        }
    }
}

/// SOL-PLANT-FLOW-REPORTED.C5: A quantity no state observes cannot read as the
/// first state.
///
/// SOL-PLANT-STEAM-DRAW-REPORTED.C3: ...and the rate steam is drawn is refused
/// on the same grounds. Every channel correcting its own state is the
/// behavioural half of that refusal: a channel paired with a quantity the
/// estimator declines would stop correcting and report no residual, which is
/// what this catches. The static half -- that the refusal is written down, is
/// reasoned, and covers a quantity no channel measures -- is held by
/// tools/check_estimator_pairing.py, because a refusal no channel reaches
/// cannot be reached from a test either.
///
/// The failure this guards is not a crash. A quantity paired with a state it is
/// not read from leaves the estimator correcting the wrong state against a
/// reading and going on running: the reported residual looks ordinary, the
/// correction never reaches the prediction it was computed from, and the
/// machine presents as one that has drifted rather than as one that is
/// miswired. Telling those two apart is the whole job of the residual, so it is
/// the one failure the pairing must not have.
///
/// Held by driving one channel at a time with a reading that disagrees with the
/// model, and requiring that channel's own residual to close over successive
/// steps. A correction landing on the state the reading is measured against
/// moves the prediction the next residual is computed from, so the disagreement
/// shrinks; one landing on any other state -- the first among them -- leaves
/// that prediction where it was, and the residual stands still while every step
/// goes on reporting a correction that happened.
///
/// The steam pressure channel is driven and checked for a residual but not for
/// closure, and that is the structure's answer rather than a gap here. This
/// structure does not integrate steam pressure: every step recomputes it from
/// the steam mass through the saturation relation, so a correction written into
/// it is overwritten before the next residual is taken. The correction was
/// offered and the equations decided, which is a different thing from the
/// correction never arriving.
static void test_each_channel_corrects_the_state_its_own_reading_is_measured_against(void)
{
    struct driven {
        hw_sensor_channel_t channel;
        int32_t reading_milli;
        bool corrected_against;
        bool correction_sticks;
    };

    /*
     * A reading per channel that disagrees with a model sitting at ambient and
     * is still inside the span the limits declaration admits -- an implausible
     * one is refused before any correction is reached, which would leave this
     * passing for the wrong reason.
     */
    static const struct driven DRIVEN[] = {
        {HW_SENSOR_BREW_TEMPERATURE, 60000, true, true},
        {HW_SENSOR_STEAM_TEMPERATURE, 60000, true, true},
        {HW_SENSOR_BREW_PRESSURE, 5000, true, true},
        {HW_SENSOR_STEAM_PRESSURE, 5000, true, false},
        /*
         * The flow channel is corrected against nothing, and that is the
         * assertion rather than an exemption: the rate the brew path draws is
         * recomputed whole by the equations on every step from what the pump
         * was commanded, so there is no state a reading of it could correct.
         * A residual appearing here would mean a correction had been applied
         * to a state that does not accumulate it, which the next step would
         * silently throw away while reporting agreement.
         */
        {HW_SENSOR_FLOW, 3000, false, false},
        /*
         * The steam knob's channel is corrected against nothing either, and
         * for a reason that could never stop applying, unlike the flow
         * channel's above: it reports that a contact is made rather than how
         * much of a quantity there is, so there is no state for a correction
         * to land on and no unit the subtraction would be in. It is driven at
         * the seam's own set value, which is inside the span the limits
         * declaration admits for it, so what is asserted here is the absence
         * of a residual rather than the refusal of an implausible reading.
         */
        {HW_SENSOR_STEAM_KNOB, HW_READING_DISCRETE_SET, false, false},
        /*
         * The supply voltage and current are corrected against nothing: the
         * plant model has no electrical state for either to land on. Each is
         * driven at a figure inside its span, so what is asserted is the
         * absence of a residual rather than the refusal of an implausible
         * reading.
         */
        {HW_SENSOR_MAINS_VOLTAGE, 230000, false, false},
        {HW_SENSOR_MAINS_CURRENT, 4800, false, false},
    };

    /* Every channel the machine has is driven, not merely the ones listed. A
     * channel added to the vocabulary and not to this table would otherwise be
     * the one channel nobody checks, and its absence would look exactly like a
     * channel that passed. */
    TEST_ASSERT_EQUAL_INT_MESSAGE((int)HW_SENSOR_CHANNEL_COUNT,
                                  (int)(sizeof(DRIVEN) / sizeof(DRIVEN[0])),
                                  "a sensor channel exists that this test does not drive");

    for (size_t i = 0u; i < sizeof(DRIVEN) / sizeof(DRIVEN[0]); i++) {
        estimator_t estimator;
        TEST_ASSERT_TRUE(estimator_init(&estimator, &parameters, &limits));

        const plant_actuation_t actuation = idle();

        /* One channel at a time, so no other channel's correction can move the
         * prediction this one is being measured against. */
        hw_sim_reset();
        hw_sim_set_sensor(DRIVEN[i].channel, HW_READING_VALID, DRIVEN[i].reading_milli);

        TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));

        int32_t first = 0;
        if (!DRIVEN[i].corrected_against) {
            TEST_ASSERT_FALSE_MESSAGE(
                estimator_residual(&estimator, DRIVEN[i].channel, &first),
                "a channel nothing is corrected against reported a residual");
            continue;
        }

        TEST_ASSERT_TRUE_MESSAGE(estimator_residual(&estimator, DRIVEN[i].channel, &first),
                                 "a channel reporting a plausible reading produced no residual");
        TEST_ASSERT_TRUE_MESSAGE(first != 0, "the reading was chosen to disagree and did not");

        for (int step = 0; step < 8; step++) {
            TEST_ASSERT_TRUE(estimator_step(&estimator, &actuation, STEP_INTERVAL_MS));
        }

        int32_t later = 0;
        TEST_ASSERT_TRUE(estimator_residual(&estimator, DRIVEN[i].channel, &later));

        /* Compared as magnitudes, so a residual that closed by overshooting
         * through zero is not read as one that failed to close. */
        const int32_t opened = (first < 0) ? -first : first;
        const int32_t closed = (later < 0) ? -later : later;

        if (DRIVEN[i].correction_sticks) {
            char message[112];
            (void)snprintf(message, sizeof(message),
                           "channel %d: correcting left its own disagreement at %ld of %ld",
                           (int)DRIVEN[i].channel, (long)closed, (long)opened);
            TEST_ASSERT_TRUE_MESSAGE(closed < opened, message);
        }
    }
}

/*
 * The rate the model is commanded to move water at over one step, and the model
 * it was commanded on. Both are needed together in the tests below: what a meter
 * reports is only interesting against what was asked for, and a test that
 * hard-coded the commanded figure would stop being about the reference machine
 * the moment its pump coefficient changed.
 */
static int32_t commanded_flow_milli(plant_model_t *model, const plant_actuation_t *actuation)
{
    float commanded = 0.0f;

    TEST_ASSERT_TRUE(plant_model_step(model, actuation, 0.0f, STEP_INTERVAL_MS));
    TEST_ASSERT_TRUE(plant_model_quantity(model, PLANT_QUANTITY_BREW_FLOW_ML_PER_S, &commanded));
    return (int32_t)lroundf(commanded * 1000.0f);
}

/*
 * The pump commanded at full duty, which is what makes the commanded rate large
 * enough for a meter to be stood well below it and still report a rate the
 * machine could be at.
 */
static plant_actuation_t pumping(void)
{
    plant_actuation_t actuation = {{0u}};

    actuation.level_permille[ACTUATION_CHANNEL_PUMP] = ACTUATION_FULL_SCALE;
    return actuation;
}

/// SOL-FLOW-SENSED-CHANNEL.C1: What moved is read at the hardware seam and is
/// not the quantity the plant was commanded.
///
/// The two are driven apart on purpose: the pump is commanded at full duty and
/// the meter reports a rate well below what that commands. What a consumer reads
/// through the seam has to follow the meter, and what the model reports as the
/// commanded rate has to be untouched by the meter having reported anything at
/// all. A seam that answered the flow channel out of the model would pass every
/// other test in this suite and fail this one, which is the whole reason it is
/// written this way round: a machine whose meter disagrees with its command is
/// indistinguishable from one whose meter agrees, otherwise.
static void test_the_flow_channel_reports_the_meter_and_not_the_command(void)
{
    plant_model_t model;
    TEST_ASSERT_TRUE(plant_model_init(&model, &parameters));

    const plant_actuation_t actuation = pumping();
    const int32_t commanded_milli = commanded_flow_milli(&model, &actuation);
    TEST_ASSERT_TRUE_MESSAGE(commanded_milli > 3000,
                             "the commanded rate is too small to stand a meter below it");

    /*
     * A puck the equations carry no term for is one reason a real machine's two
     * figures come apart; which reason it is does not matter here, only that the
     * seam is able to carry the difference at all.
     */
    const int32_t sensed_milli = commanded_milli - 2500;
    hw_sim_set_sensor(HW_SENSOR_FLOW, HW_READING_VALID, sensed_milli);

    const hw_reading_t reading = hw_sensor_read(HW_SENSOR_FLOW);
    TEST_ASSERT_EQUAL_INT(HW_READING_VALID, reading.status);
    TEST_ASSERT_EQUAL_INT32_MESSAGE(sensed_milli, reading.value_milli,
                                    "the seam did not report what the meter reported");
    TEST_ASSERT_TRUE_MESSAGE(reading.value_milli != commanded_milli,
                             "the seam reported the commanded rate as a measurement");

    /*
     * And the model's own account of what it was commanded to move is exactly
     * where it was, so the two are independent rather than merely different
     * once.
     */
    float after = 0.0f;
    TEST_ASSERT_TRUE(plant_model_quantity(&model, PLANT_QUANTITY_BREW_FLOW_ML_PER_S, &after));
    TEST_ASSERT_EQUAL_INT32(commanded_milli, (int32_t)lroundf(after * 1000.0f));
}

/// SOL-FLOW-SENSED-CHANNEL.C2: A rate is injected into the flow channel through
/// the same seam call every other channel is injected through.
///
/// Exact readback rather than approximate: the harness is not a model and does
/// nothing to a figure on its way through, so a rate that arrived rounded or
/// scaled would mean a suite could not state what the machine had been told. The
/// injected rate is below the commanded one, which is the direction a real path
/// with resistance in it comes apart, and the model's computation of the
/// commanded rate is asserted to be untouched by the injection.
static void test_a_rate_below_the_command_is_injected_and_read_back_exactly(void)
{
    plant_model_t model;
    TEST_ASSERT_TRUE(plant_model_init(&model, &parameters));

    const plant_actuation_t actuation = pumping();
    const int32_t commanded_milli = commanded_flow_milli(&model, &actuation);

    const int32_t injected_milli = commanded_milli / 3;
    TEST_ASSERT_TRUE_MESSAGE(injected_milli < commanded_milli,
                             "the injected rate was not below the commanded one");

    hw_sim_set_sensor(HW_SENSOR_FLOW, HW_READING_VALID, injected_milli);

    const hw_reading_t reading = hw_sensor_read(HW_SENSOR_FLOW);
    TEST_ASSERT_EQUAL_INT(HW_READING_VALID, reading.status);
    TEST_ASSERT_EQUAL_INT32(injected_milli, reading.value_milli);

    /*
     * Read twice, because a harness that consumed the injected value on the
     * first read would leave a second consumer with nothing and would look
     * exactly like a meter that had stopped.
     */
    const hw_reading_t again = hw_sensor_read(HW_SENSOR_FLOW);
    TEST_ASSERT_EQUAL_INT(HW_READING_VALID, again.status);
    TEST_ASSERT_EQUAL_INT32(injected_milli, again.value_milli);

    float commanded_now = 0.0f;
    TEST_ASSERT_TRUE(
        plant_model_quantity(&model, PLANT_QUANTITY_BREW_FLOW_ML_PER_S, &commanded_now));
    TEST_ASSERT_EQUAL_INT32_MESSAGE(commanded_milli, (int32_t)lroundf(commanded_now * 1000.0f),
                                    "injecting a reading moved the model's commanded rate");
}

/// SOL-FLOW-SENSED-CHANNEL.C3: A channel with nothing fitted and a channel whose
/// sample failed are both left out of the correction, exactly as one flag's
/// false was.
///
/// Widening the flag into a status widened what the seam can say without
/// widening what this consumer does about it, and the failure worth catching is
/// a correction that now runs on one of the two. Three instances are advanced
/// identically and differ only in what the brew temperature channel says:
/// nothing fitted, a failed sample, and a reading. The first two must end in the
/// same place and report no residual; the third must end somewhere else, or this
/// would pass on an estimator that had stopped correcting altogether.
static void test_an_absent_reading_and_a_failed_one_are_both_skipped(void)
{
    estimator_t unfitted;
    estimator_t failed;
    estimator_t reading;

    TEST_ASSERT_TRUE(estimator_init(&unfitted, &parameters, &limits));
    TEST_ASSERT_TRUE(estimator_init(&failed, &parameters, &limits));
    TEST_ASSERT_TRUE(estimator_init(&reading, &parameters, &limits));

    const plant_actuation_t actuation = heating();

    for (unsigned step = 0u; step < 8u; step++) {
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_ABSENT, 0);
        TEST_ASSERT_TRUE(estimator_step(&unfitted, &actuation, STEP_INTERVAL_MS));

        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);
        TEST_ASSERT_TRUE(estimator_step(&failed, &actuation, STEP_INTERVAL_MS));

        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, 90000);
        TEST_ASSERT_TRUE(estimator_step(&reading, &actuation, STEP_INTERVAL_MS));
    }

    int32_t residual = 0;
    TEST_ASSERT_FALSE_MESSAGE(estimator_residual(&unfitted, HW_SENSOR_BREW_TEMPERATURE, &residual),
                              "a channel with nothing fitted was corrected against");
    TEST_ASSERT_FALSE_MESSAGE(estimator_residual(&failed, HW_SENSOR_BREW_TEMPERATURE, &residual),
                              "a channel whose sample failed was corrected against");
    TEST_ASSERT_TRUE_MESSAGE(estimator_residual(&reading, HW_SENSOR_BREW_TEMPERATURE, &residual),
                             "a channel reporting a plausible reading was not corrected against");

    float from_absent = 0.0f;
    float from_failed = 0.0f;
    float from_reading = 0.0f;
    TEST_ASSERT_TRUE(estimator_state(&unfitted, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &from_absent));
    TEST_ASSERT_TRUE(estimator_state(&failed, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &from_failed));
    TEST_ASSERT_TRUE(estimator_state(&reading, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &from_reading));

    TEST_ASSERT_EQUAL_FLOAT_MESSAGE(from_absent, from_failed,
                                    "the two untrustworthy statuses were not skipped alike");
    TEST_ASSERT_TRUE_MESSAGE(fabsf(from_reading - from_absent) > 0.0f,
                             "correcting against a reading changed nothing, so this test would "
                             "pass on an estimator that had stopped correcting");
}

/// SOL-FLOW-SENSED-CHANNEL.C4: Nothing fitted, a failed sample, a genuine zero
/// and a rate equal to the command are four distinguishable answers on the flow
/// channel.
///
/// They are the four conditions a machine can actually present, and collapsing
/// any pair of them is a real defect with no symptom: a variant built without a
/// meter would read as a broken one, a stopped path would read as an unfitted
/// channel, and a commanded rate substituted for a measured one would make the
/// very disagreement a meter is fitted to reveal unobservable. Each case is
/// asserted against the other three rather than against a description of itself,
/// so no two can become the same answer without this failing.
static void test_the_flow_channel_tells_its_four_conditions_apart(void)
{
    struct condition {
        const char *what;
        hw_reading_status_t injected; /* what the harness stands the channel at */
        int32_t injected_milli;
        bool inject; /* false: nothing is stood up at all */
        hw_reading_status_t expected;
        int32_t expected_milli;
    };

    plant_model_t model;
    TEST_ASSERT_TRUE(plant_model_init(&model, &parameters));

    const plant_actuation_t actuation = pumping();
    const int32_t commanded_milli = commanded_flow_milli(&model, &actuation);
    TEST_ASSERT_TRUE_MESSAGE(commanded_milli != 0,
                             "the commanded rate is zero, so a genuine zero could not be told "
                             "apart from a reading equal to the command");

    /*
     * The unfitted case is not injected. What a machine built without a meter
     * presents is what the harness reports having been told nothing about the
     * channel, so standing "absent" up explicitly would test the injection
     * rather than the condition.
     */
    const struct condition CONDITIONS[] = {
        {"nothing fitted", HW_READING_ABSENT, 0, false, HW_READING_ABSENT, 0},
        {"a failed sample", HW_READING_FAILED, 0, true, HW_READING_FAILED, 0},
        {"a genuine zero", HW_READING_VALID, 0, true, HW_READING_VALID, 0},
        {"the commanded rate", HW_READING_VALID, commanded_milli, true, HW_READING_VALID,
         commanded_milli},
    };
    const size_t count = sizeof(CONDITIONS) / sizeof(CONDITIONS[0]);
    hw_reading_t seen[sizeof(CONDITIONS) / sizeof(CONDITIONS[0])];

    for (size_t i = 0u; i < count; i++) {
        char message[128];

        hw_sim_reset();
        if (CONDITIONS[i].inject) {
            hw_sim_set_sensor(HW_SENSOR_FLOW, CONDITIONS[i].injected,
                              CONDITIONS[i].injected_milli);
        }

        seen[i] = hw_sensor_read(HW_SENSOR_FLOW);

        (void)snprintf(message, sizeof(message), "%s was not reported as itself",
                       CONDITIONS[i].what);
        TEST_ASSERT_EQUAL_INT_MESSAGE((int)CONDITIONS[i].expected, (int)seen[i].status, message);
        TEST_ASSERT_EQUAL_INT32_MESSAGE(CONDITIONS[i].expected_milli, seen[i].value_milli, message);

        /*
         * No condition but the last hands back the commanded rate as though it
         * had been measured.
         */
        if (CONDITIONS[i].expected_milli != commanded_milli) {
            (void)snprintf(message, sizeof(message), "%s reported the commanded rate",
                           CONDITIONS[i].what);
            TEST_ASSERT_FALSE_MESSAGE(
                seen[i].status == HW_READING_VALID && seen[i].value_milli == commanded_milli,
                message);
        }
    }

    /* And every pair differs in the status, in the value, or in both. */
    for (size_t i = 0u; i < count; i++) {
        for (size_t j = i + 1u; j < count; j++) {
            char message[128];

            (void)snprintf(message, sizeof(message), "%s and %s are the same answer",
                           CONDITIONS[i].what, CONDITIONS[j].what);
            TEST_ASSERT_FALSE_MESSAGE(
                seen[i].status == seen[j].status && seen[i].value_milli == seen[j].value_milli,
                message);
        }
    }
}

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_each_channel_corrects_the_state_its_own_reading_is_measured_against);
    RUN_TEST(test_a_state_no_channel_reports_is_reconstructed);
    RUN_TEST(test_a_state_read_before_initialisation_is_refused);
    RUN_TEST(test_a_state_outside_the_enumerated_set_is_refused);
    RUN_TEST(test_a_structure_that_keeps_the_state_is_accepted);
    RUN_TEST(test_the_value_admission_writes_differs_from_the_held_one_bit_for_bit);
    RUN_TEST(test_an_instance_with_no_record_is_refused_and_answers_nothing);
    RUN_TEST(test_the_reconstruction_converges_on_the_models_own_truth);
    RUN_TEST(test_the_residual_follows_the_imposed_discrepancy);
    RUN_TEST(test_a_channel_not_corrected_against_reports_no_residual);
    RUN_TEST(test_the_reported_residual_is_the_one_the_correction_used);
    RUN_TEST(test_a_step_that_corrects_nothing_reports_no_residual);
    RUN_TEST(test_the_reconstruction_survives_a_withdrawn_reading);
    RUN_TEST(test_every_channel_reports_its_own_difference);
    RUN_TEST(test_a_channels_correction_lands_on_its_own_state_and_no_other);
    RUN_TEST(test_a_reconstruction_that_is_not_a_number_is_refused);
    RUN_TEST(test_a_reading_outside_its_declared_bounds_is_not_corrected_against);
    RUN_TEST(test_each_declared_bound_is_believed_and_the_step_beyond_it_is_not);
    RUN_TEST(test_a_state_stays_usable_across_a_gap_in_what_it_depends_on);
    RUN_TEST(test_a_gap_in_a_channel_the_state_does_not_depend_on_leaves_it_answering);
    RUN_TEST(test_the_reconstruction_is_refused_past_its_declared_excursion_bound);
    RUN_TEST(test_a_state_becomes_unusable_past_the_window_and_recovers_after_it);
    RUN_TEST(test_a_persistently_implausible_reading_starves_the_state_too);
    RUN_TEST(test_a_window_or_a_distance_outside_what_it_admits_is_refused);
    RUN_TEST(test_the_flow_channel_reports_the_meter_and_not_the_command);
    RUN_TEST(test_a_rate_below_the_command_is_injected_and_read_back_exactly);
    RUN_TEST(test_an_absent_reading_and_a_failed_one_are_both_skipped);
    RUN_TEST(test_the_flow_channel_tells_its_four_conditions_apart);
    return UNITY_END();
}
