#include "hw_sim.h"

#include <string.h>

#include "fault_log.h"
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
 * The backing stores, and whether they have been brought to their erased state
 * yet: a zero-filled array is not an erased store, so they are erased on first
 * use rather than read as records of zeros. The calibration region is a small
 * array; each log is the two sectors of flash the target gives it.
 */
#define SIM_LOG_BYTES (2u * NV_STORE_SECTOR_BYTES)
#define SIM_TORN_MAX 16u

static uint8_t sim_store[HW_SIM_STORE_BYTES];
static uint8_t sim_fault_log[SIM_LOG_BYTES];
static uint8_t sim_start_log[SIM_LOG_BYTES];
static bool sim_store_formatted;
static bool sim_store_read_failing;
static int32_t sim_store_programs_left = -1;
static int32_t sim_store_tear_after = -1;
static void (*sim_store_program_hook)(void);

/* Words a program was cut off in: flash reports a read of one as an error. */
static struct {
    nv_store_region_t region;
    uint32_t offset;
} sim_torn[SIM_TORN_MAX];
static uint32_t sim_torn_count;

/* The erase started last: which sector, and how many polls are left before it
 * ends. */
static bool sim_erase_running;
static nv_store_region_t sim_erase_region;
static uint32_t sim_erase_sector;
static uint32_t sim_erase_polls_left;
static uint32_t sim_erase_polls = 1u;
static bool sim_erase_leaves_last_slot;
static uint32_t sim_accesses_during_erase;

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

static uint8_t *region_bytes(nv_store_region_t region, size_t *length)
{
    switch (region) {
    case NV_STORE_CALIBRATION:
        *length = sizeof sim_store;
        return sim_store;
    case NV_STORE_FAULT_LOG:
        *length = sizeof sim_fault_log;
        return sim_fault_log;
    case NV_STORE_START_LOG:
        *length = sizeof sim_start_log;
        return sim_start_log;
    default:
        *length = 0u;
        return NULL;
    }
}

static void store_ready(void)
{
    if (!sim_store_formatted) {
        memset(sim_store, 0xFF, sizeof sim_store);
        memset(sim_fault_log, 0xFF, sizeof sim_fault_log);
        memset(sim_start_log, 0xFF, sizeof sim_start_log);
        sim_store_formatted = true;
    }
}

static void clear_torn(nv_store_region_t region, uint32_t from, uint32_t to)
{
    uint32_t kept = 0u;

    for (uint32_t i = 0u; i < sim_torn_count; i++) {
        if (sim_torn[i].region != region || sim_torn[i].offset < from || sim_torn[i].offset >= to) {
            sim_torn[kept++] = sim_torn[i];
        }
    }
    sim_torn_count = kept;
}

static void mark_torn(nv_store_region_t region, uint32_t offset)
{
    if (sim_torn_count < SIM_TORN_MAX) {
        sim_torn[sim_torn_count].region = region;
        sim_torn[sim_torn_count].offset = offset;
        sim_torn_count++;
    }
}

static bool torn_in(nv_store_region_t region, uint32_t offset, size_t length)
{
    for (uint32_t i = 0u; i < sim_torn_count; i++) {
        if (sim_torn[i].region == region && sim_torn[i].offset + NV_STORE_WORD_BYTES > offset &&
            (size_t)sim_torn[i].offset < (size_t)offset + length) {
            return true;
        }
    }
    return false;
}

uint8_t *hw_sim_store(void)
{
    store_ready();
    return sim_store;
}

uint8_t *hw_sim_region(nv_store_region_t region)
{
    size_t length = 0u;

    store_ready();
    return region_bytes(region, &length);
}

void hw_sim_store_erase_all(void)
{
    store_ready();
    memset(sim_store, 0xFF, sizeof sim_store);
    memset(sim_fault_log, 0xFF, sizeof sim_fault_log);
    memset(sim_start_log, 0xFF, sizeof sim_start_log);
    sim_torn_count = 0u;
    sim_erase_running = false;
    sim_erase_leaves_last_slot = false;
}

void hw_sim_store_inject_read_error(bool failing)
{
    sim_store_read_failing = failing;
}

void hw_sim_store_cut_after(int32_t programs)
{
    sim_store_programs_left = programs < 0 ? -1 : programs;
}

void hw_sim_store_tear_after(int32_t programs)
{
    sim_store_tear_after = programs < 0 ? -1 : programs;
}

void hw_sim_store_on_program(void (*hook)(void))
{
    sim_store_program_hook = hook;
}

void hw_sim_store_erase_polls(uint32_t polls)
{
    sim_erase_polls = polls;
}

void hw_sim_store_erase_leaves_last_slot(void)
{
    sim_erase_leaves_last_slot = true;
}

bool hw_sim_store_erase_running(void)
{
    return sim_erase_running;
}

uint32_t hw_sim_store_accesses_during_erase(void)
{
    return sim_accesses_during_erase;
}

static bool store_range(nv_store_region_t region, uint32_t offset, size_t length)
{
    size_t bytes = 0u;

    if (region_bytes(region, &bytes) == NULL) {
        return false;
    }
    return (size_t)offset <= bytes && length <= bytes - (size_t)offset;
}

static void note_access(void)
{
    if (sim_erase_running) {
        sim_accesses_during_erase++;
    }
}

bool nv_store_erase(nv_store_region_t region)
{
    size_t length = 0u;
    uint8_t *bytes;

    store_ready();
    note_access();
    bytes = region_bytes(region, &length);
    if (bytes == NULL || sim_store_programs_left == 0) {
        return false;
    }
    memset(bytes, 0xFF, length);
    clear_torn(region, 0u, (uint32_t)length);
    return true;
}

bool nv_store_erase_start(nv_store_region_t region, uint32_t sector)
{
    size_t length = 0u;

    store_ready();
    if (sim_erase_running) {
        return false;
    }
    if (region_bytes(region, &length) == NULL ||
        (size_t)(sector + 1u) * NV_STORE_SECTOR_BYTES > length) {
        return false;
    }
    if (sim_store_programs_left == 0) {
        return false;
    }
    sim_erase_running = true;
    sim_erase_region = region;
    sim_erase_sector = sector;
    sim_erase_polls_left = sim_erase_polls;
    return true;
}

nv_store_erase_state_t nv_store_erase_poll(void)
{
    size_t length = 0u;
    uint8_t *bytes;

    if (!sim_erase_running) {
        return NV_STORE_ERASE_IDLE;
    }
    if (sim_erase_polls_left > 0u) {
        sim_erase_polls_left--;
        return NV_STORE_ERASE_RUNNING;
    }
    bytes = region_bytes(sim_erase_region, &length);
    memset(&bytes[(size_t)sim_erase_sector * NV_STORE_SECTOR_BYTES], 0xFF,
           NV_STORE_SECTOR_BYTES - (sim_erase_leaves_last_slot ? NV_STORE_WORD_BYTES : 0u));
    sim_erase_leaves_last_slot = false;
    clear_torn(sim_erase_region, sim_erase_sector * NV_STORE_SECTOR_BYTES,
               (sim_erase_sector + 1u) * NV_STORE_SECTOR_BYTES);
    sim_erase_running = false;
    return NV_STORE_ERASE_DONE;
}

bool nv_store_program(nv_store_region_t region, uint32_t offset, const uint8_t *data, size_t length)
{
    size_t bytes_length = 0u;
    uint8_t *bytes;

    store_ready();
    note_access();
    if (!store_range(region, offset, length) || offset % NV_STORE_WORD_BYTES != 0u ||
        length % NV_STORE_WORD_BYTES != 0u) {
        return false;
    }
    if (sim_store_programs_left == 0) {
        return false;
    }
    if (sim_store_programs_left > 0) {
        sim_store_programs_left--;
    }
    bytes = region_bytes(region, &bytes_length);
    if (sim_store_tear_after == 0) {
        /* Cut off part-way: half the word is programmed and the flash reports a
         * read of it as an error. */
        for (size_t i = 0u; i < length / 2u; i++) {
            bytes[(size_t)offset + i] &= data[i];
        }
        mark_torn(region, offset);
        sim_store_tear_after = -1;
        return false;
    }
    if (sim_store_tear_after > 0) {
        sim_store_tear_after--;
    }
    /* Programming clears bits and never sets them, as flash does. */
    for (size_t i = 0u; i < length; i++) {
        bytes[(size_t)offset + i] &= data[i];
    }
    if (sim_store_program_hook != NULL) {
        sim_store_program_hook();
    }
    return true;
}

bool nv_store_read(nv_store_region_t region, uint32_t offset, uint8_t *data, size_t length)
{
    size_t bytes_length = 0u;
    const uint8_t *bytes;

    store_ready();
    note_access();
    if (!store_range(region, offset, length) || sim_store_read_failing ||
        torn_in(region, offset, length)) {
        return false;
    }
    bytes = region_bytes(region, &bytes_length);
    memcpy(data, &bytes[offset], length);
    return true;
}

/*
 * A start while an erase runs leaves the sector partly erased: its first half
 * erased, the word at the edge of what was reached unreadable, the rest as it
 * was.
 */
static void interrupt_erase(void)
{
    size_t length = 0u;
    uint8_t *bytes;

    if (!sim_erase_running) {
        return;
    }
    bytes = region_bytes(sim_erase_region, &length);
    memset(&bytes[(size_t)sim_erase_sector * NV_STORE_SECTOR_BYTES], 0xFF,
           NV_STORE_SECTOR_BYTES / 2u);
    mark_torn(sim_erase_region,
              sim_erase_sector * NV_STORE_SECTOR_BYTES + NV_STORE_SECTOR_BYTES / 2u);
    sim_erase_running = false;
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
    interrupt_erase();
    mains_calibration_start();
    fault_log_start();
}

void hw_sim_reset(void)
{
    sim_store_read_failing = false;
    sim_store_programs_left = -1;
    sim_store_tear_after = -1;
    sim_store_program_hook = NULL;
    sim_erase_polls = 1u;
    sim_accesses_during_erase = 0u;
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

bool hw_outputs_commanded_off(void)
{
    for (int channel = 0; channel < (int)ACTUATION_CHANNEL_COUNT; channel++) {
        if (sim_outputs[channel] != 0u) {
            return false;
        }
    }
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
