#include "hw_sim.h"

#include <string.h>

#include "mains_calibration.h"
#include "nv_store.h"

typedef struct {
    hw_reading_status_t status;
    int32_t value_milli;
} sim_channel_t;

static sim_channel_t sim_sensors[HW_SENSOR_CHANNEL_COUNT];
static uint16_t sim_outputs[ACTUATION_CHANNEL_COUNT];
static uint32_t sim_output_writes[ACTUATION_CHANNEL_COUNT];
static uint32_t sim_millis;
static bool sim_output_refused;
static bool sim_output_channel_refused[ACTUATION_CHANNEL_COUNT];
static bool sim_proof_of_life;
static uint32_t sim_proof_of_life_rises;
static uint32_t sim_zero_crosses;
static hw_reading_t (*sim_cycles_reading)(uint32_t cycles);
static bool sim_key_down[HW_PANEL_KEY_COUNT];
static uint32_t sim_indicators;
static bool sim_buzzer;

/*
 * The backing store, and whether it has been brought to its erased state yet:
 * a zero-filled array is not an erased store, so it is erased on first use
 * rather than read as a record of zeros.
 */
static uint8_t sim_store[HW_SIM_STORE_BYTES];
static bool sim_store_formatted;
static bool sim_store_read_failing;
static int32_t sim_store_programs_left = -1;
static void (*sim_store_program_hook)(void);

/*
 * The enumerations have no negative enumerator, so a compiler is free to give
 * them an unsigned underlying type. Comparing as unsigned is therefore the
 * range check that holds either way: a negative value converted to the
 * enumeration lands above the count rather than below zero.
 */
static bool sensor_channel_in_range(hw_sensor_channel_t channel)
{
    return (unsigned)channel < (unsigned)HW_SENSOR_CHANNEL_COUNT;
}

static bool output_channel_in_range(hw_output_channel_t channel)
{
    return (unsigned)channel < (unsigned)ACTUATION_CHANNEL_COUNT;
}

static void store_ready(void)
{
    if (!sim_store_formatted) {
        memset(sim_store, 0xFF, sizeof sim_store);
        sim_store_formatted = true;
    }
}

uint8_t *hw_sim_store(void)
{
    store_ready();
    return sim_store;
}

void hw_sim_store_erase_all(void)
{
    store_ready();
    memset(sim_store, 0xFF, sizeof sim_store);
}

void hw_sim_store_inject_read_error(bool failing)
{
    sim_store_read_failing = failing;
}

void hw_sim_store_cut_after(int32_t programs)
{
    sim_store_programs_left = programs < 0 ? -1 : programs;
}

void hw_sim_store_on_program(void (*hook)(void))
{
    sim_store_program_hook = hook;
}

static bool store_range(uint32_t offset, size_t length)
{
    return (size_t)offset <= sizeof sim_store && length <= sizeof sim_store - (size_t)offset;
}

bool nv_store_erase(void)
{
    store_ready();
    if (sim_store_programs_left == 0) {
        return false;
    }
    memset(sim_store, 0xFF, sizeof sim_store);
    return true;
}

bool nv_store_program(uint32_t offset, const uint8_t *data, size_t length)
{
    store_ready();
    if (!store_range(offset, length) || offset % NV_STORE_WORD_BYTES != 0u ||
        length % NV_STORE_WORD_BYTES != 0u) {
        return false;
    }
    if (sim_store_programs_left == 0) {
        return false;
    }
    if (sim_store_programs_left > 0) {
        sim_store_programs_left--;
    }
    /* Programming clears bits and never sets them, as flash does. */
    for (size_t i = 0u; i < length; i++) {
        sim_store[(size_t)offset + i] &= data[i];
    }
    if (sim_store_program_hook != NULL) {
        sim_store_program_hook();
    }
    return true;
}

bool nv_store_read(uint32_t offset, uint8_t *data, size_t length)
{
    store_ready();
    if (!store_range(offset, length) || sim_store_read_failing) {
        return false;
    }
    memcpy(data, &sim_store[offset], length);
    return true;
}

static void restart(void)
{
    /*
     * Every channel comes up with nothing fitted to it rather than with a
     * failed sample, because that is what a harness that has said nothing about
     * a channel is entitled to claim: a sample cannot have failed on an
     * instrument nobody stood up. A suite wanting a channel that samples and
     * cannot be trusted asks for it.
     */
    for (int i = 0; i < (int)HW_SENSOR_CHANNEL_COUNT; i++) {
        sim_sensors[i].status = HW_READING_ABSENT;
        sim_sensors[i].value_milli = 0;
    }
    for (int i = 0; i < (int)ACTUATION_CHANNEL_COUNT; i++) {
        sim_outputs[i] = 0u;
        sim_output_writes[i] = 0u;
        sim_output_channel_refused[i] = false;
    }
    sim_millis = 0u;
    sim_output_refused = false;
    sim_proof_of_life = false;
    sim_proof_of_life_rises = 0u;
    sim_zero_crosses = 0u;
    sim_cycles_reading = NULL;
    for (uint32_t key = 0u; key < HW_PANEL_KEY_COUNT; key++) {
        sim_key_down[key] = false;
    }
    sim_indicators = 0u;
    sim_buzzer = false;
    mains_calibration_start();
}

void hw_sim_reset(void)
{
    sim_store_read_failing = false;
    sim_store_programs_left = -1;
    sim_store_program_hook = NULL;
    restart();
}

void hw_sim_restart(void)
{
    restart();
}

void hw_sim_set_sensor(hw_sensor_channel_t channel, hw_reading_status_t status,
                       int32_t value_milli)
{
    if (!sensor_channel_in_range(channel)) {
        return;
    }
    sim_sensors[channel].status = status;
    sim_sensors[channel].value_milli = value_milli;
}

uint16_t hw_sim_output(hw_output_channel_t channel)
{
    if (!output_channel_in_range(channel)) {
        return 0u;
    }
    return sim_outputs[channel];
}

uint32_t hw_sim_output_write_count(hw_output_channel_t channel)
{
    if (!output_channel_in_range(channel)) {
        return 0u;
    }
    return sim_output_writes[channel];
}

void hw_sim_advance_millis(uint32_t delta_millis)
{
    sim_millis += delta_millis;
}

void hw_sim_set_output_refused(bool refused)
{
    sim_output_refused = refused;
}

void hw_sim_set_output_channel_refused(hw_output_channel_t channel, bool refused)
{
    if (!output_channel_in_range(channel)) {
        return;
    }
    sim_output_channel_refused[channel] = refused;
}

hw_store_state_t hw_calibration_store_state(void)
{
    return mains_calibration_store_state();
}

hw_reading_t hw_sensor_read(hw_sensor_channel_t channel)
{
    hw_reading_t reading = { HW_READING_ABSENT, 0, HW_CALIBRATION_NOT_APPLICABLE };

    if (!sensor_channel_in_range(channel)) {
        return reading;
    }

    /* The mains channels carry the store's calibration state whatever their
     * status; every other channel takes no stored calibration. */
    if (channel == HW_SENSOR_MAINS_VOLTAGE || channel == HW_SENSOR_MAINS_CURRENT) {
        reading.calibration = mains_calibration_now().state;
    }

    /*
     * The value is carried only by a reading that has one. A channel standing
     * absent or failed reports zero rather than whatever was last injected, so
     * that no consumer can read a stale figure out of a reading that is not
     * offering one.
     */
    reading.status = sim_sensors[channel].status;
    reading.value_milli =
        (sim_sensors[channel].status == HW_READING_VALID) ? sim_sensors[channel].value_milli : 0;
    return reading;
}

bool hw_output_set(hw_output_channel_t channel, uint16_t level_permille)
{
    if (!output_channel_in_range(channel) || level_permille > ACTUATION_FULL_SCALE) {
        return false;
    }
    if (sim_output_refused || sim_output_channel_refused[channel]) {
        return false;
    }

    sim_outputs[channel] = level_permille;
    sim_output_writes[channel]++;
    return true;
}

uint32_t hw_monotonic_millis(void)
{
    return sim_millis;
}

void hw_proof_of_life_set(bool high)
{
    if (high && !sim_proof_of_life) {
        sim_proof_of_life_rises++;
    }
    sim_proof_of_life = high;
}

bool hw_sim_proof_of_life(void)
{
    return sim_proof_of_life;
}

uint32_t hw_sim_proof_of_life_rises(void)
{
    return sim_proof_of_life_rises;
}

uint32_t hw_zero_cross_count(void)
{
    return sim_zero_crosses;
}

void hw_sim_zero_cross(void)
{
    sim_zero_crosses++;
}

hw_reading_t hw_mains_current_over_cycles(uint32_t cycles)
{
    hw_reading_t reading = { HW_READING_ABSENT, 0, mains_calibration_now().state };

    if (sim_cycles_reading != NULL && cycles != 0u) {
        const hw_reading_t answered = sim_cycles_reading(cycles);
        reading.status = answered.status;
        reading.value_milli = answered.status == HW_READING_VALID ? answered.value_milli : 0;
    }
    return reading;
}

void hw_sim_on_cycles_read(hw_reading_t (*answer)(uint32_t cycles))
{
    sim_cycles_reading = answer;
}

bool hw_panel_key_down(uint32_t key)
{
    return key < HW_PANEL_KEY_COUNT && sim_key_down[key];
}

void hw_sim_set_key(uint32_t key, bool down)
{
    if (key < HW_PANEL_KEY_COUNT) {
        sim_key_down[key] = down;
    }
}

void hw_panel_indicators_set(uint32_t lit)
{
    sim_indicators = lit & ((1u << HW_PANEL_KEY_COUNT) - 1u);
}

uint32_t hw_sim_indicators(void)
{
    return sim_indicators;
}

void hw_buzzer_set(bool sounding)
{
    sim_buzzer = sounding;
}

bool hw_sim_buzzer(void)
{
    return sim_buzzer;
}
