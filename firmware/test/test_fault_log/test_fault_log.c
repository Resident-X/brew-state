/*
 * The fault log and the start log, on the host: what is written to the flash
 * sectors behind the store seam, where, in what order, and what is read back as
 * the newest fault entry and the last accepted baseline.
 *
 * The simulated seam's backing sectors are read here byte by byte with the
 * entry layout written out as literal offsets, so a module that moved a field
 * cannot move the expectation with it. The flash behaviour a record's survival
 * depends on is the simulation's: an erase that lasts several polls and is
 * left part-done by a restart, a program cut off part-way whose word then reads
 * as an error, and a count of the accesses made while an erase runs.
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include <unity.h>

#include "hw_interface.h"
#include "hw_sim.h"
#include "mains_calibration.h"
#include "nv_store.h"

#define SLOTS 4096u
/* The entries a log holds for an erase: what fault_log.h derives. */
#define FAULT_LOG_HELD_MAX_FOR_TEST 4u
#define WORD 32u

/* The entry's layout, as written out from the decision. */
#define AT_TYPE 0u
#define AT_VERSION 4u
#define AT_KIND 5u
#define AT_CONDITION 6u
#define AT_FLAGS 7u
#define AT_SEQUENCE 8u
#define AT_START 12u
#define AT_SECONDS 16u
#define AT_MEASURED 20u
#define AT_BASELINE 24u
#define AT_CHECK 28u

#define KIND_FAULT 1u
#define KIND_ACKNOWLEDGEMENT 2u
#define KIND_START 3u
#define KIND_BASELINE 4u

typedef struct {
    bool blank;
    bool verifies;
    uint8_t kind;
    uint8_t condition;
    uint8_t flags;
    uint32_t sequence;
    uint32_t start;
    uint32_t seconds;
    int32_t measured;
    int32_t baseline;
} entry_t;

void setUp(void)
{
    hw_sim_store_erase_all();
    hw_sim_reset();
}

void tearDown(void)
{
    hw_sim_store_erase_all();
    hw_sim_reset();
}

static uint32_t word_at(const uint8_t *at)
{
    return (uint32_t)at[0] | ((uint32_t)at[1] << 8) | ((uint32_t)at[2] << 16) |
           ((uint32_t)at[3] << 24);
}

static entry_t entry_at(nv_store_region_t region, uint32_t sector, uint32_t slot)
{
    const uint8_t *const at = &hw_sim_region(region)[sector * NV_STORE_SECTOR_BYTES + slot * WORD];
    entry_t entry;
    bool erased = true;

    memset(&entry, 0, sizeof entry);
    for (uint32_t i = 0u; i < WORD; i++) {
        erased = erased && at[i] == 0xFFu;
    }
    entry.blank = erased;
    entry.verifies = !erased && word_at(&at[AT_TYPE]) == 0x474F4C46u && at[AT_VERSION] == 1u &&
                     word_at(&at[AT_CHECK]) == mains_record_check_value(at, AT_CHECK);
    entry.kind = at[AT_KIND];
    entry.condition = at[AT_CONDITION];
    entry.flags = at[AT_FLAGS];
    entry.sequence = word_at(&at[AT_SEQUENCE]);
    entry.start = word_at(&at[AT_START]);
    entry.seconds = word_at(&at[AT_SECONDS]);
    entry.measured = (int32_t)word_at(&at[AT_MEASURED]);
    entry.baseline = (int32_t)word_at(&at[AT_BASELINE]);
    return entry;
}

static uint32_t occupied(nv_store_region_t region, uint32_t sector)
{
    uint32_t count = 0u;

    for (uint32_t slot = 0u; slot < SLOTS; slot++) {
        count += entry_at(region, sector, slot).blank ? 0u : 1u;
    }
    return count;
}

static hw_fault_observation_t observation(hw_fault_condition_t condition, bool in_service,
                                          int32_t measured, int32_t baseline)
{
    const hw_fault_observation_t made = { HW_FAULT_KIND_FAULT, condition, in_service, measured,
                                          baseline, HW_CALIBRATION_CALIBRATED, true };
    return made;
}

static void pass(bool load_power);

static void record(hw_fault_condition_t condition, int32_t measured)
{
    const hw_fault_observation_t made = observation(condition, true, measured, 55);

    hw_fault_record(&made);
    pass(false);
}

/* One pass: the log serviced as the switch-on step does at the end of its pass. */
static void pass(bool load_power)
{
    hw_sim_advance_millis(10u);
    hw_fault_service(load_power);
}

static void passes(uint32_t count)
{
    for (uint32_t i = 0u; i < count; i++) {
        pass(false);
    }
}

/* Fault entries written to the fault log until its first sector is full. */
static void fill_fault_sector(hw_fault_condition_t condition, int32_t first)
{
    for (uint32_t i = 0u; i < SLOTS; i++) {
        record(condition, first + (int32_t)i);
    }
}

/* Baselines written to the start log, load power kept, until both its sectors are
 * full. */
static void fill_start_log(int32_t first_baseline, int32_t last_baseline)
{
    pass(false);
    for (uint32_t i = 0u; i < 2u * SLOTS; i++) {
        if (!entry_at(NV_STORE_START_LOG, 1u, SLOTS - 1u).blank) {
            return;
        }
        hw_fault_baseline_accept(i < 2u * SLOTS - 4u ? first_baseline : last_baseline,
                                 HW_CALIBRATION_CALIBRATED);
        pass(true);
    }
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_an_entry_is_one_32_byte_word_with_its_type_version_check_and_the_observed_fields(void)
{
    const hw_fault_observation_t made = { HW_FAULT_KIND_FAULT, HW_FAULT_WELDED_OR_BYPASS, true,
                                          1234, 55, HW_CALIBRATION_UNCALIBRATED, true };

    hw_sim_advance_millis(7500u);
    hw_fault_record(&made);
    pass(false);

    const uint8_t *const at = hw_sim_region(NV_STORE_FAULT_LOG);
    TEST_ASSERT_EQUAL_UINT32(0x474F4C46u, word_at(&at[AT_TYPE]));
    TEST_ASSERT_EQUAL_UINT8(1u, at[AT_VERSION]);
    TEST_ASSERT_EQUAL_UINT8(KIND_FAULT, at[AT_KIND]);
    TEST_ASSERT_EQUAL_UINT8(4u, at[AT_CONDITION]);
    /* In service, load power commanded, calibration state uncalibrated (1). */
    TEST_ASSERT_EQUAL_UINT8(0x01u | 0x02u | (1u << 2), at[AT_FLAGS]);
    TEST_ASSERT_EQUAL_UINT32(1u, word_at(&at[AT_SEQUENCE]));
    TEST_ASSERT_EQUAL_UINT32(hw_fault_start_number(), word_at(&at[AT_START]));
    TEST_ASSERT_EQUAL_UINT32(7u, word_at(&at[AT_SECONDS]));
    TEST_ASSERT_EQUAL_INT32(1234, (int32_t)word_at(&at[AT_MEASURED]));
    TEST_ASSERT_EQUAL_INT32(55, (int32_t)word_at(&at[AT_BASELINE]));
    TEST_ASSERT_EQUAL_UINT32(mains_record_check_value(at, AT_CHECK), word_at(&at[AT_CHECK]));
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_FAULT_LOG, 1u));
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_found_at_switch_on_record_with_no_reading_carries_the_no_reading_value(void)
{
    const hw_fault_observation_t made = { HW_FAULT_KIND_FAULT, HW_FAULT_CHECKS_CANNOT_RUN, false,
                                          HW_FAULT_NO_READING, HW_FAULT_NO_READING,
                                          HW_CALIBRATION_NOT_APPLICABLE, false };

    hw_fault_record(&made);
    pass(false);
    const entry_t entry = entry_at(NV_STORE_FAULT_LOG, 0u, 0u);
    TEST_ASSERT_TRUE(entry.verifies);
    TEST_ASSERT_EQUAL_UINT8(0u, entry.flags);
    TEST_ASSERT_EQUAL_INT32(INT32_MIN, entry.measured);
    TEST_ASSERT_EQUAL_INT32(INT32_MIN, entry.baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_the_three_welded_or_bypass_and_weld_outcomes_carry_distinct_condition_values(void)
{
    const hw_fault_observation_t in_service =
        observation(HW_FAULT_WELDED_OR_BYPASS, true, 90, 55);
    const hw_fault_observation_t refused = observation(HW_FAULT_WELDED_OR_BYPASS, false, 90, 55);
    const hw_fault_observation_t weld = observation(HW_FAULT_SWITCH_ON_WELD, false, 1400, 55);

    hw_fault_record(&in_service);
    pass(false);
    hw_fault_record(&refused);
    pass(false);
    hw_fault_record(&weld);
    pass(false);

    const entry_t first = entry_at(NV_STORE_FAULT_LOG, 0u, 0u);
    const entry_t second = entry_at(NV_STORE_FAULT_LOG, 0u, 1u);
    const entry_t third = entry_at(NV_STORE_FAULT_LOG, 0u, 2u);
    TEST_ASSERT_EQUAL_UINT8(4u, first.condition);
    TEST_ASSERT_EQUAL_UINT8(4u, second.condition);
    TEST_ASSERT_EQUAL_UINT8(5u, third.condition);
    TEST_ASSERT_NOT_EQUAL(first.condition, third.condition);
    /* Where it was found tells the two welded-or-bypass cases apart. */
    TEST_ASSERT_EQUAL_UINT8(1u, first.flags & 0x01u);
    TEST_ASSERT_EQUAL_UINT8(0u, second.flags & 0x01u);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_an_observation_that_is_not_a_fault_or_acknowledgement_of_a_known_condition_writes_nothing(void)
{
    hw_fault_observation_t made = observation(HW_FAULT_LOAD_DRAWS, true, 90, 55);

    hw_fault_record(NULL);
    pass(false);
    made.kind = (hw_fault_kind_t)0;
    hw_fault_record(&made);
    pass(false);
    made.kind = (hw_fault_kind_t)3;
    hw_fault_record(&made);
    pass(false);
    made = observation((hw_fault_condition_t)0, true, 90, 55);
    hw_fault_record(&made);
    pass(false);
    made = observation((hw_fault_condition_t)6, true, 90, 55);
    hw_fault_record(&made);
    pass(false);
    made = observation(HW_FAULT_LOAD_DRAWS, true, 90, 55);
    made.calibration = (hw_calibration_state_t)3;
    hw_fault_record(&made);
    pass(false);

    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_FALSE(hw_fault_newest().present);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_write_that_fails_leaving_its_slot_blank_is_retried_in_that_slot_and_the_next_record_follows(void)
{
    hw_sim_store_cut_after(0);
    record(HW_FAULT_LOAD_DRAWS, 1);
    TEST_ASSERT_TRUE(entry_at(NV_STORE_FAULT_LOG, 0u, 0u).blank);
    hw_sim_store_cut_after(-1);
    record(HW_FAULT_LOAD_DRAWS, 2);
    passes(2u);

    TEST_ASSERT_EQUAL_INT32(1, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).measured);
    TEST_ASSERT_EQUAL_INT32(2, entry_at(NV_STORE_FAULT_LOG, 0u, 1u).measured);
    TEST_ASSERT_TRUE(entry_at(NV_STORE_FAULT_LOG, 0u, 0u).verifies);
    TEST_ASSERT_TRUE(entry_at(NV_STORE_FAULT_LOG, 0u, 1u).verifies);
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_FAULT_LOG, 0u));
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_write_cut_off_part_way_uses_its_slot_and_the_next_record_lands_after_it(void)
{
    hw_sim_store_tear_after(0);
    record(HW_FAULT_LOAD_DRAWS, 1);
    record(HW_FAULT_LOAD_DRAWS, 2);

    TEST_ASSERT_FALSE(entry_at(NV_STORE_FAULT_LOG, 0u, 0u).blank);
    TEST_ASSERT_FALSE(entry_at(NV_STORE_FAULT_LOG, 0u, 0u).verifies);
    TEST_ASSERT_EQUAL_INT32(2, entry_at(NV_STORE_FAULT_LOG, 0u, 1u).measured);
    TEST_ASSERT_TRUE(hw_fault_newest().verifies);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_a_sector_filled_past_its_4096_slots_moves_to_the_other_and_the_older_is_erased_only_when_both_are_full(void)
{
    fill_fault_sector(HW_FAULT_NOT_CONFIRMED, 0);
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());

    record(HW_FAULT_LOAD_DRAWS, 5000);
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_FAULT_LOG, 1u));
    TEST_ASSERT_EQUAL_INT32(5000, entry_at(NV_STORE_FAULT_LOG, 1u, 0u).measured);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());

    for (uint32_t i = 1u; i < SLOTS - 1u; i++) {
        record(HW_FAULT_LOAD_DRAWS, 5000 + (int32_t)i);
    }
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_FAULT_LOG, 0u));
    record(HW_FAULT_LOAD_DRAWS, 5000 + (int32_t)SLOTS - 1);
    /* The newest sector has just filled, load power is released: the erase of the
     * older starts, the oldest entries still standing until it ends. */
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_FAULT_LOG, 0u));

    passes(3u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_FAULT_LOG, 1u));

    /* The next entry lands in the sector just erased, and the newest 4096 stand. */
    record(HW_FAULT_LOAD_DRAWS, 9999);
    TEST_ASSERT_EQUAL_INT32(9999, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).measured);
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_FAULT_LOG, 0u));
    for (uint32_t slot = 0u; slot < SLOTS; slot++) {
        const entry_t entry = entry_at(NV_STORE_FAULT_LOG, 1u, slot);
        TEST_ASSERT_TRUE(entry.verifies);
        TEST_ASSERT_EQUAL_INT32(5000 + (int32_t)slot, entry.measured);
        TEST_ASSERT_EQUAL_UINT32(SLOTS + 1u + slot, entry.sequence);
    }
    TEST_ASSERT_EQUAL_UINT32(2u * SLOTS + 1u, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).sequence);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_the_start_log_erases_its_older_sector_only_at_a_pass_with_load_power_released(void)
{
    fill_start_log(500, 500);
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_START_LOG, 1u));
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());

    /* Load power kept: no erase starts, however many passes go by. */
    for (uint32_t i = 0u; i < 50u; i++) {
        pass(true);
    }
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_START_LOG, 0u));

    pass(false);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    passes(3u);
    /* Only the baseline carried into the sector just erased stands in it. */
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, entry_at(NV_STORE_START_LOG, 0u, 0u).kind);
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_START_LOG, 1u));
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_the_calibration_record_is_unchanged_byte_for_byte_by_everything_the_logs_do(void)
{
    TEST_ASSERT_TRUE(mains_calibration_write(1100000, 5, 900000, -7));
    uint8_t before[HW_SIM_STORE_BYTES];
    memcpy(before, hw_sim_store(), sizeof before);

    fill_fault_sector(HW_FAULT_NOT_CONFIRMED, 0);
    fill_fault_sector(HW_FAULT_LOAD_DRAWS, 0);
    passes(5u);
    fill_start_log(1, 2);
    passes(5u);
    hw_sim_restart();
    passes(5u);

    TEST_ASSERT_EQUAL_MEMORY(before, hw_sim_store(), sizeof before);
    TEST_ASSERT_EQUAL_INT(HW_STORE_VERIFIED, hw_calibration_store_state());
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_no_read_or_program_is_made_while_an_erase_runs_and_every_pass_returns(void)
{
    hw_sim_store_erase_polls(40u);
    fill_fault_sector(HW_FAULT_NOT_CONFIRMED, 0);
    fill_fault_sector(HW_FAULT_LOAD_DRAWS, 0);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());

    /* The erase takes forty polls; each pass returns with it still running, the
     * store untouched, and an entry due meanwhile held. */
    const uint32_t before = hw_sim_store_accesses_during_erase();
    for (uint32_t i = 0u; i < 20u; i++) {
        pass(false);
        TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    }
    record(HW_FAULT_LOAD_DRAWS, 7777);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(before, hw_sim_store_accesses_during_erase());
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_store_accesses_during_erase());
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_FAULT_LOG, 0u));

    passes(30u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_INT32(7777, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).measured);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_two_entries_due_during_one_erase_are_both_written_after_it_in_the_order_they_fell_due(void)
{
    hw_sim_store_erase_polls(6u);
    fill_fault_sector(HW_FAULT_NOT_CONFIRMED, 0);
    fill_fault_sector(HW_FAULT_LOAD_DRAWS, 0);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());

    record(HW_FAULT_CHECKS_CANNOT_RUN, 111);
    hw_sim_advance_millis(2000u);
    record(HW_FAULT_WELDED_OR_BYPASS, 222);
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_FAULT_LOG, 0u));

    passes(10u);
    const entry_t first = entry_at(NV_STORE_FAULT_LOG, 0u, 0u);
    const entry_t second = entry_at(NV_STORE_FAULT_LOG, 0u, 1u);
    TEST_ASSERT_TRUE(first.verifies);
    TEST_ASSERT_TRUE(second.verifies);
    TEST_ASSERT_EQUAL_INT32(111, first.measured);
    TEST_ASSERT_EQUAL_INT32(222, second.measured);
    TEST_ASSERT_EQUAL_UINT32(first.sequence + 1u, second.sequence);
    /* Each carries the time it fell due, not the time it was written. */
    TEST_ASSERT_TRUE(second.seconds >= first.seconds + 2u);
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT8(4u, hw_fault_newest().condition);
}

/* An erase of the fault log's older sector in progress when the machine comes up
 * again: the newest sector holds `newest_condition` entries, the older sector's
 * surviving second half holds entries of another condition. */
static void fault_log_with_an_erase_in_progress(void)
{
    hw_sim_store_erase_polls(50u);
    fill_fault_sector(HW_FAULT_NOT_CONFIRMED, 0);
    fill_fault_sector(HW_FAULT_LOAD_DRAWS, 0);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
}

static void assert_fault_log_comes_up_with_the_newest_sectors_entry_and_erases_before_writing(void)
{
    /* Half the older sector is erased, and the rest still holds entries that
     * verify: none is read as the newest entry. */
    TEST_ASSERT_TRUE(entry_at(NV_STORE_FAULT_LOG, 0u, 0u).blank);
    TEST_ASSERT_TRUE(entry_at(NV_STORE_FAULT_LOG, 0u, SLOTS - 1u).verifies);
    TEST_ASSERT_EQUAL_UINT8(1u, entry_at(NV_STORE_FAULT_LOG, 0u, SLOTS - 1u).condition);

    hw_fault_newest_t newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.present);
    TEST_ASSERT_TRUE(newest.verifies);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_LOAD_DRAWS, newest.condition);

    /* An entry due before the erase ends is held, and nothing is written until
     * the erase has been run again to its end. */
    record(HW_FAULT_CHECKS_CANNOT_RUN, 4242);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_store_accesses_during_erase());
    TEST_ASSERT_TRUE(entry_at(NV_STORE_FAULT_LOG, 0u, SLOTS - 1u).verifies);
    passes(60u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_EQUAL_INT32(4242, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).measured);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_CHECKS_CANNOT_RUN, hw_fault_newest().condition);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_a_controller_reset_during_an_erase_is_followed_by_a_start_that_completes_it_before_writing(void)
{
    fault_log_with_an_erase_in_progress();
    hw_sim_restart();
    assert_fault_log_comes_up_with_the_newest_sectors_entry_and_erases_before_writing();
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_a_loss_of_mains_with_flash_retained_during_an_erase_is_followed_by_a_start_that_completes_it_before_writing(void)
{
    fault_log_with_an_erase_in_progress();
    hw_sim_reset();
    assert_fault_log_comes_up_with_the_newest_sectors_entry_and_erases_before_writing();
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_the_start_log_keeps_the_last_baseline_through_an_erase_cut_by_a_reset_and_never_reads_the_debris(void)
{
    hw_sim_store_erase_polls(50u);
    fill_start_log(1000, 500);
    pass(false);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    hw_sim_restart();

    /* The surviving half of the older sector still holds baselines of 1000. */
    TEST_ASSERT_EQUAL_INT32(1000, entry_at(NV_STORE_START_LOG, 0u, SLOTS - 1u).baseline);
    int32_t baseline = 0;
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(500, baseline);

    /* The start's own entry waits for the erase, and the number is already held. */
    TEST_ASSERT_TRUE(hw_fault_start_number() > 1u);
    pass(false);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    passes(60u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    /* The baseline of the sector before is carried in ahead of the start's own entry. */
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, entry_at(NV_STORE_START_LOG, 0u, 0u).kind);
    TEST_ASSERT_EQUAL_UINT8(KIND_START, entry_at(NV_STORE_START_LOG, 0u, 1u).kind);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(500, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_a_sector_that_reads_as_entries_after_an_erase_is_not_entered_into_by_the_next_start(void)
{
    /* A start that finds the older sector part-way erased, with the newest sector
     * not yet full, erases it before writing anything. */
    for (uint32_t i = 0u; i < 100u; i++) {
        record(HW_FAULT_LOAD_DRAWS, (int32_t)i);
    }
    uint8_t *const second = &hw_sim_region(NV_STORE_FAULT_LOG)[NV_STORE_SECTOR_BYTES];
    memset(second, 0xFF, NV_STORE_SECTOR_BYTES);
    /* Stand the first sector in the state of an older sector left part-erased:
     * entries, a blank run, then entries again. */
    uint8_t *const first = hw_sim_region(NV_STORE_FAULT_LOG);
    for (uint32_t slot = 100u; slot < 200u; slot++) {
        memcpy(&first[slot * WORD], &first[(slot - 100u) * WORD], WORD);
    }
    memset(&first[10u * WORD], 0xFF, 50u * WORD);
    hw_sim_restart();

    /* Nothing of the sector is the newest entry. */
    TEST_ASSERT_FALSE(hw_fault_newest().present);
    record(HW_FAULT_NOT_CONFIRMED, 31337);
    passes(5u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_FAULT_LOG, 0u) + occupied(NV_STORE_FAULT_LOG, 1u));
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C3: The start counter advances once per start of the firmware, its number one more than the highest start number in any verifying entry of either log and held from the first pass, its own start-log entry written with every load commanded off, so a record carries the number even while the start's own entry waits for an erase and no number a record carries is used again after a torn or unwritten start entry, and each record carries that start number and the non-wrapping seconds since it, so the builder can order records and tell a fault today from one months old without a retained clock. Tests run three starts with faults in the first and third and show the decoded order, start numbers and seconds, and a start after a torn newest start-log entry following a fault record takes a number above that record's. Out of scope: time of day, which the boards cannot hold.
void test_the_start_counter_advances_once_per_start_and_records_carry_the_start_and_seconds(void)
{
    TEST_ASSERT_EQUAL_UINT32(1u, hw_fault_start_number());
    hw_sim_advance_millis(2500u);
    record(HW_FAULT_LOAD_DRAWS, 11);
    passes(2u);
    hw_sim_reset();
    TEST_ASSERT_EQUAL_UINT32(2u, hw_fault_start_number());
    passes(2u);
    hw_sim_reset();
    TEST_ASSERT_EQUAL_UINT32(3u, hw_fault_start_number());
    hw_sim_advance_millis(61000u);
    record(HW_FAULT_WELDED_OR_BYPASS, 22);
    passes(2u);

    const entry_t first = entry_at(NV_STORE_FAULT_LOG, 0u, 0u);
    const entry_t second = entry_at(NV_STORE_FAULT_LOG, 0u, 1u);
    TEST_ASSERT_EQUAL_UINT32(1u, first.start);
    TEST_ASSERT_EQUAL_UINT32(2u, first.seconds);
    TEST_ASSERT_EQUAL_UINT32(3u, second.start);
    TEST_ASSERT_EQUAL_UINT32(61u, second.seconds);
    /* Each start wrote its own entry to the start log, in order. */
    for (uint32_t slot = 0u; slot < 3u; slot++) {
        const entry_t entry = entry_at(NV_STORE_START_LOG, 0u, slot);
        TEST_ASSERT_TRUE(entry.verifies);
        TEST_ASSERT_EQUAL_UINT8(KIND_START, entry.kind);
        TEST_ASSERT_EQUAL_UINT32(slot + 1u, entry.start);
        TEST_ASSERT_EQUAL_UINT32(slot + 1u, entry.sequence);
    }
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C3: The start counter advances once per start of the firmware, its number one more than the highest start number in any verifying entry of either log and held from the first pass, its own start-log entry written with every load commanded off, so a record carries the number even while the start's own entry waits for an erase and no number a record carries is used again after a torn or unwritten start entry, and each record carries that start number and the non-wrapping seconds since it, so the builder can order records and tell a fault today from one months old without a retained clock. Tests run three starts with faults in the first and third and show the decoded order, start numbers and seconds, and a start after a torn newest start-log entry following a fault record takes a number above that record's. Out of scope: time of day, which the boards cannot hold.
void test_the_seconds_since_a_start_do_not_wrap_with_the_32_bit_millisecond_clock(void)
{
    uint64_t total = 0u;

    for (uint32_t i = 0u; i < 9u; i++) {
        hw_sim_advance_millis(500000000u);
        total += 500000000u;
        pass(false);
    }
    TEST_ASSERT_TRUE(total > 4294967296ull);
    record(HW_FAULT_LOAD_DRAWS, 1);
    TEST_ASSERT_EQUAL_UINT32((uint32_t)(total / 1000u), entry_at(NV_STORE_FAULT_LOG, 0u, 0u).seconds);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C3: The start counter advances once per start of the firmware, its number one more than the highest start number in any verifying entry of either log and held from the first pass, its own start-log entry written with every load commanded off, so a record carries the number even while the start's own entry waits for an erase and no number a record carries is used again after a torn or unwritten start entry, and each record carries that start number and the non-wrapping seconds since it, so the builder can order records and tell a fault today from one months old without a retained clock. Tests run three starts with faults in the first and third and show the decoded order, start numbers and seconds, and a start after a torn newest start-log entry following a fault record takes a number above that record's. Out of scope: time of day, which the boards cannot hold.
void test_a_start_after_a_torn_newest_start_entry_takes_a_number_above_a_fault_records(void)
{
    record(HW_FAULT_LOAD_DRAWS, 1);
    passes(2u);
    hw_sim_restart();
    TEST_ASSERT_EQUAL_UINT32(2u, hw_fault_start_number());
    /* This start's own entry is cut off, and a fault is recorded in the start. */
    hw_sim_store_tear_after(0);
    passes(2u);
    TEST_ASSERT_FALSE(entry_at(NV_STORE_START_LOG, 0u, 1u).verifies);
    record(HW_FAULT_LOAD_DRAWS, 2);
    TEST_ASSERT_EQUAL_UINT32(2u, entry_at(NV_STORE_FAULT_LOG, 0u, 1u).start);

    hw_sim_restart();
    TEST_ASSERT_EQUAL_UINT32(3u, hw_fault_start_number());
    passes(2u);
    /* No number a record carries is used again. */
    TEST_ASSERT_EQUAL_UINT32(3u, entry_at(NV_STORE_START_LOG, 0u, 2u).start);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C3: The start counter advances once per start of the firmware, its number one more than the highest start number in any verifying entry of either log and held from the first pass, its own start-log entry written with every load commanded off, so a record carries the number even while the start's own entry waits for an erase and no number a record carries is used again after a torn or unwritten start entry, and each record carries that start number and the non-wrapping seconds since it, so the builder can order records and tell a fault today from one months old without a retained clock. Tests run three starts with faults in the first and third and show the decoded order, start numbers and seconds, and a start after a torn newest start-log entry following a fault record takes a number above that record's. Out of scope: time of day, which the boards cannot hold.
void test_a_record_made_while_the_starts_own_entry_waits_for_an_erase_carries_the_number(void)
{
    hw_sim_store_erase_polls(30u);
    fill_start_log(1, 2);
    const uint32_t before = hw_fault_start_number();
    hw_sim_restart();
    TEST_ASSERT_EQUAL_UINT32(before + 1u, hw_fault_start_number());
    record(HW_FAULT_LOAD_DRAWS, 5);
    TEST_ASSERT_EQUAL_UINT32(before + 1u, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).start);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C3: The start counter advances once per start of the firmware, its number one more than the highest start number in any verifying entry of either log and held from the first pass, its own start-log entry written with every load commanded off, so a record carries the number even while the start's own entry waits for an erase and no number a record carries is used again after a torn or unwritten start entry, and each record carries that start number and the non-wrapping seconds since it, so the builder can order records and tell a fault today from one months old without a retained clock. Tests run three starts with faults in the first and third and show the decoded order, start numbers and seconds, and a start after a torn newest start-log entry following a fault record takes a number above that record's. Out of scope: time of day, which the boards cannot hold.
void test_a_blank_log_starts_counting_at_one_and_an_unverifying_entry_gives_no_number(void)
{
    TEST_ASSERT_EQUAL_UINT32(1u, hw_fault_start_number());
    hw_sim_region(NV_STORE_FAULT_LOG)[0] = 0x00u; /* an entry that fails its type and check */
    hw_sim_region(NV_STORE_FAULT_LOG)[AT_START + 3u] = 0x7Fu;
    hw_sim_restart();
    TEST_ASSERT_EQUAL_UINT32(1u, hw_fault_start_number());
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_baseline_entry_holds_the_start_number_and_the_accepted_baseline_and_is_the_last_accepted(void)
{
    int32_t baseline = 0;

    TEST_ASSERT_FALSE(hw_fault_last_baseline(&baseline));
    hw_fault_baseline_accept(61, HW_CALIBRATION_CALIBRATED);
    pass(false);
    hw_fault_baseline_accept(64, HW_CALIBRATION_UNCALIBRATED);
    pass(false);

    const entry_t start = entry_at(NV_STORE_START_LOG, 0u, 0u);
    const entry_t first = entry_at(NV_STORE_START_LOG, 0u, 1u);
    const entry_t second = entry_at(NV_STORE_START_LOG, 0u, 2u);
    TEST_ASSERT_EQUAL_UINT8(KIND_START, start.kind);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, first.kind);
    TEST_ASSERT_EQUAL_UINT32(hw_fault_start_number(), first.start);
    TEST_ASSERT_EQUAL_INT32(61, first.baseline);
    TEST_ASSERT_EQUAL_INT32(64, second.baseline);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(64, baseline);

    /* After a reset, a loss of mains with flash retained: still the last. */
    hw_sim_restart();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(64, baseline);
    hw_sim_reset();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(64, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_corrupted_or_torn_newest_start_entry_yields_the_previous_verifying_baseline(void)
{
    int32_t baseline = 0;

    hw_fault_baseline_accept(61, HW_CALIBRATION_CALIBRATED);
    pass(false);
    hw_fault_baseline_accept(70, HW_CALIBRATION_CALIBRATED);
    pass(false);
    hw_sim_region(NV_STORE_START_LOG)[2u * WORD + AT_BASELINE] ^= 0x01u;
    hw_sim_restart();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);

    /* A torn one, which reads as an error rather than as contents. */
    pass(false);
    hw_sim_store_tear_after(0);
    hw_fault_baseline_accept(80, HW_CALIBRATION_CALIBRATED);
    pass(false);
    hw_sim_restart();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_baseline_due_with_the_start_log_full_waits_and_the_previous_one_stands(void)
{
    int32_t baseline = 0;

    fill_start_log(1000, 500);
    hw_fault_baseline_accept(777, HW_CALIBRATION_CALIBRATED);
    pass(true);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(500, baseline);

    pass(true);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    pass(false);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(500, baseline);
    passes(5u);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(777, baseline);
    TEST_ASSERT_EQUAL_INT32(500, entry_at(NV_STORE_START_LOG, 0u, 0u).baseline);
    TEST_ASSERT_EQUAL_INT32(777, entry_at(NV_STORE_START_LOG, 0u, 1u).baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_the_start_log_moves_to_its_other_sector_and_the_older_one_still_holds_the_baseline(void)
{
    int32_t baseline = 0;

    pass(false);
    while (entry_at(NV_STORE_START_LOG, 0u, SLOTS - 1u).blank) {
        hw_fault_baseline_accept(321, HW_CALIBRATION_CALIBRATED);
        pass(false);
    }
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_START_LOG, 1u));

    hw_fault_baseline_accept(654, HW_CALIBRATION_CALIBRATED);
    pass(false);
    /* The baseline the old sector held is carried in as the new one's first entry,
     * the one just accepted following it. */
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_START_LOG, 1u));
    TEST_ASSERT_EQUAL_INT32(654, entry_at(NV_STORE_START_LOG, 1u, 1u).baseline);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(654, baseline);

    /* After a restart the log is appended to in the other sector, and with its
     * newest entry unverifying the older sector's baseline is the last accepted. */
    hw_sim_region(NV_STORE_START_LOG)[NV_STORE_SECTOR_BYTES + WORD + AT_BASELINE] ^= 0x01u;
    hw_sim_reset();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(321, baseline);
    hw_fault_baseline_accept(900, HW_CALIBRATION_CALIBRATED);
    pass(false);
    /* The torn-away entry stays, the new start's entry and the baseline follow. */
    TEST_ASSERT_EQUAL_UINT32(4u, occupied(NV_STORE_START_LOG, 1u));
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(900, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C6: For SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD, an acknowledgement record is written through the same record writer with the fields of C1, and a reader serves the newest fault-log entry: whether the log holds one, whether it verifies, its kind (fault or acknowledgement) and, for a fault, its condition value and whether it was found at switch-on or in service; a partly erased slot is never served as the newest entry. This leaf builds neither the start-up latch nor the acknowledgement at the panel. Tests cover a fault followed by its acknowledgement, an unacknowledged welded-or-bypass fault found in service, an unlatched switch-on weld-check weld, a torn newest entry, which is served as not verifying, and an empty log, and the decoder's text and JSON output of an acknowledgement record. 
void test_the_newest_fault_entry_is_served_with_its_kind_condition_and_where_found(void)
{
    hw_fault_newest_t newest = hw_fault_newest();
    TEST_ASSERT_FALSE(newest.present);
    TEST_ASSERT_FALSE(newest.verifies);

    record(HW_FAULT_WELDED_OR_BYPASS, 90);
    newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.present);
    TEST_ASSERT_TRUE(newest.verifies);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_KIND_FAULT, newest.kind);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_WELDED_OR_BYPASS, newest.condition);
    TEST_ASSERT_TRUE(newest.in_service);

    hw_fault_observation_t acknowledgement = observation(HW_FAULT_WELDED_OR_BYPASS, true, 0, 55);
    acknowledgement.kind = HW_FAULT_KIND_ACKNOWLEDGEMENT;
    hw_fault_record(&acknowledgement);
    pass(false);
    newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.verifies);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_KIND_ACKNOWLEDGEMENT, newest.kind);
    TEST_ASSERT_EQUAL_UINT8(KIND_ACKNOWLEDGEMENT, entry_at(NV_STORE_FAULT_LOG, 0u, 1u).kind);

    /* Read again by a start. */
    hw_sim_restart();
    newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.verifies);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_KIND_ACKNOWLEDGEMENT, newest.kind);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C6: For SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD, an acknowledgement record is written through the same record writer with the fields of C1, and a reader serves the newest fault-log entry: whether the log holds one, whether it verifies, its kind (fault or acknowledgement) and, for a fault, its condition value and whether it was found at switch-on or in service; a partly erased slot is never served as the newest entry. This leaf builds neither the start-up latch nor the acknowledgement at the panel. Tests cover a fault followed by its acknowledgement, an unacknowledged welded-or-bypass fault found in service, an unlatched switch-on weld-check weld, a torn newest entry, which is served as not verifying, and an empty log, and the decoder's text and JSON output of an acknowledgement record. 
void test_an_unlatched_switch_on_weld_is_served_as_found_at_switch_on_and_not_in_service(void)
{
    const hw_fault_observation_t weld = observation(HW_FAULT_SWITCH_ON_WELD, false, 1400, 55);

    hw_fault_record(&weld);
    pass(false);
    hw_sim_restart();
    const hw_fault_newest_t newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.verifies);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_SWITCH_ON_WELD, newest.condition);
    TEST_ASSERT_FALSE(newest.in_service);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C6: For SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD, an acknowledgement record is written through the same record writer with the fields of C1, and a reader serves the newest fault-log entry: whether the log holds one, whether it verifies, its kind (fault or acknowledgement) and, for a fault, its condition value and whether it was found at switch-on or in service; a partly erased slot is never served as the newest entry. This leaf builds neither the start-up latch nor the acknowledgement at the panel. Tests cover a fault followed by its acknowledgement, an unacknowledged welded-or-bypass fault found in service, an unlatched switch-on weld-check weld, a torn newest entry, which is served as not verifying, and an empty log, and the decoder's text and JSON output of an acknowledgement record. 
void test_a_torn_or_corrupted_newest_fault_entry_is_served_as_not_verifying_and_an_empty_log_as_none(void)
{
    record(HW_FAULT_LOAD_DRAWS, 1);
    hw_sim_store_tear_after(0);
    record(HW_FAULT_WELDED_OR_BYPASS, 2);
    hw_fault_newest_t newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.present);
    TEST_ASSERT_FALSE(newest.verifies);

    hw_sim_restart();
    newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.present);
    TEST_ASSERT_FALSE(newest.verifies);

    /* Flipped in place rather than torn: it reads, and does not verify. */
    hw_sim_store_erase_all();
    hw_sim_reset();
    record(HW_FAULT_LOAD_DRAWS, 1);
    hw_sim_region(NV_STORE_FAULT_LOG)[AT_MEASURED] ^= 0x04u;
    hw_sim_restart();
    newest = hw_fault_newest();
    TEST_ASSERT_TRUE(newest.present);
    TEST_ASSERT_FALSE(newest.verifies);

    hw_sim_store_erase_all();
    hw_sim_reset();
    newest = hw_fault_newest();
    TEST_ASSERT_FALSE(newest.present);
}


/* An entry written straight into a log's sector, as the flash would hold it, with
 * its check value, for states that would take thousands of starts to reach. */
static void put_entry(nv_store_region_t region, uint32_t sector, uint32_t slot, uint8_t kind,
                      uint32_t sequence, uint32_t start, int32_t baseline)
{
    uint8_t *const at = &hw_sim_region(region)[sector * NV_STORE_SECTOR_BYTES + slot * WORD];
    const uint32_t type = 0x474F4C46u;

    memset(at, 0, WORD);
    for (uint32_t i = 0u; i < 4u; i++) {
        at[AT_TYPE + i] = (uint8_t)(type >> (8u * i));
        at[AT_SEQUENCE + i] = (uint8_t)(sequence >> (8u * i));
        at[AT_START + i] = (uint8_t)(start >> (8u * i));
        at[AT_BASELINE + i] = (uint8_t)((uint32_t)baseline >> (8u * i));
        at[AT_MEASURED + i] = 0x00u;
    }
    at[AT_MEASURED + 3u] = 0x80u;
    at[AT_VERSION] = 1u;
    at[AT_KIND] = kind;
    at[AT_FLAGS] = kind == KIND_BASELINE ? 0x02u | (2u << 2) : 0u;
    const uint32_t check = mains_record_check_value(at, AT_CHECK);
    for (uint32_t i = 0u; i < 4u; i++) {
        at[AT_CHECK + i] = (uint8_t)(check >> (8u * i));
    }
}

/* A start-log sector's first `count` slots as one passing start and then starts that
 * passed nothing: a start entry, a baseline of `baseline`, and start entries after. */
static void fill_start_sector(uint32_t sector, uint32_t first_sequence, uint32_t first_start,
                              uint32_t count, bool with_baseline, int32_t baseline)
{
    uint32_t slot = 0u;

    for (; slot < count; slot++) {
        if (with_baseline && slot == 1u) {
            put_entry(NV_STORE_START_LOG, sector, slot, KIND_BASELINE, first_sequence + slot,
                      first_start, baseline);
        } else {
            put_entry(NV_STORE_START_LOG, sector, slot, KIND_START, first_sequence + slot,
                      first_start + slot, HW_FAULT_NO_READING);
        }
    }
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_record_made_with_load_power_commanded_is_programmed_only_once_a_pass_finds_it_released(void)
{
    const hw_fault_observation_t made = observation(HW_FAULT_LOAD_DRAWS, true, 90, 55);

    hw_fault_record(&made);
    /* Nothing but the service of a pass programs a record, and the pass's own state
     * decides: with load power commanded, none is written however long it goes on. */
    for (uint32_t i = 0u; i < 20u; i++) {
        pass(true);
    }
    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_FALSE(hw_fault_newest().present);

    pass(false);
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_EQUAL_INT32(90, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).measured);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_baseline_accepted_with_a_load_commanded_on_is_programmed_only_once_every_load_is_off_and_in_order(void)
{
    int32_t baseline = 0;

    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 400u));
    hw_fault_baseline_accept(61, HW_CALIBRATION_CALIBRATED);
    /* The start's own entry and the baseline are both held while a load is on. */
    for (uint32_t i = 0u; i < 20u; i++) {
        pass(true);
        pass(false);
    }
    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_FALSE(hw_fault_last_baseline(&baseline));

    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 0u));
    pass(true);
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT8(KIND_START, entry_at(NV_STORE_START_LOG, 0u, 0u).kind);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, entry_at(NV_STORE_START_LOG, 0u, 1u).kind);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_an_off_command_the_seam_refused_leaves_the_load_on_and_blocks_every_start_log_program(void)
{
    int32_t baseline = 0;

    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 400u));
    hw_sim_set_output_channel_refused((hw_output_channel_t)0, true);
    /* The caller's own flags would say it commanded every load off. */
    TEST_ASSERT_FALSE(hw_output_set((hw_output_channel_t)0, 0u));
    hw_fault_baseline_accept(61, HW_CALIBRATION_CALIBRATED);
    for (uint32_t i = 0u; i < 20u; i++) {
        pass(false);
    }
    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_FALSE(hw_fault_last_baseline(&baseline));

    hw_sim_set_output_channel_refused((hw_output_channel_t)0, false);
    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 0u));
    pass(false);
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_the_baseline_survives_a_start_log_filled_by_starts_that_passed_nothing_by_being_carried_into_each_new_sector(void)
{
    int32_t baseline = 0;

    /* One passing start's baseline, then starts that passed nothing until the sector is full. */
    fill_start_sector(0u, 1u, 1u, SLOTS, true, 61);
    hw_sim_restart();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
    pass(false);

    /* The log moved to its other sector: the baseline is its first entry, with the
     * same start number and milliamps, marked carried, and the start's own follows. */
    const entry_t carried = entry_at(NV_STORE_START_LOG, 1u, 0u);
    TEST_ASSERT_TRUE(carried.verifies);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, carried.kind);
    TEST_ASSERT_EQUAL_UINT32(1u, carried.start);
    TEST_ASSERT_EQUAL_INT32(61, carried.baseline);
    TEST_ASSERT_EQUAL_UINT8(0x10u, carried.flags & 0x10u);
    TEST_ASSERT_EQUAL_UINT8(KIND_START, entry_at(NV_STORE_START_LOG, 1u, 1u).kind);

    /* The second sector fills with starts that passed nothing, and the sector that held
     * the original goes: erased, the baseline carried into it from the second. */
    hw_sim_store_erase_polls(50u);
    fill_start_sector(1u, 2u * SLOTS, 2u * SLOTS, SLOTS, false, 0);
    put_entry(NV_STORE_START_LOG, 1u, 0u, KIND_BASELINE, 2u * SLOTS, 1u, 61);
    hw_sim_region(NV_STORE_START_LOG)[NV_STORE_SECTOR_BYTES + AT_FLAGS] |= 0x10u;
    {
        uint8_t *const at = &hw_sim_region(NV_STORE_START_LOG)[NV_STORE_SECTOR_BYTES];
        const uint32_t check = mains_record_check_value(at, AT_CHECK);
        for (uint32_t i = 0u; i < 4u; i++) {
            at[AT_CHECK + i] = (uint8_t)(check >> (8u * i));
        }
    }
    hw_sim_restart();
    pass(false);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());

    /* A reset with the erase running, both sectors full and the older half erased:
     * the baseline is found in the sector appended to. */
    hw_sim_restart();
    baseline = 0;
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);

    passes(60u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
    const entry_t again = entry_at(NV_STORE_START_LOG, 0u, 0u);
    TEST_ASSERT_TRUE(again.verifies);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, again.kind);
    TEST_ASSERT_EQUAL_INT32(61, again.baseline);
    TEST_ASSERT_EQUAL_UINT8(0x10u, again.flags & 0x10u);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_carry_whose_program_keeps_failing_is_tried_once_a_pass_and_never_lets_the_older_sector_be_erased(void)
{
    int32_t baseline = 0;

    fill_start_sector(0u, 1u, 1u, SLOTS, true, 61);
    hw_sim_restart();
    hw_sim_store_cut_after(0);
    for (uint32_t i = 0u; i < 3u; i++) {
        pass(false);
    }
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
    hw_sim_restart();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);

    /* Each pass tried once and left the slot blank, so the carry lands in the first slot. */
    hw_sim_store_cut_after(0);
    for (uint32_t i = 0u; i < 3u; i++) {
        pass(false);
        TEST_ASSERT_TRUE(entry_at(NV_STORE_START_LOG, 1u, 0u).blank);
    }
    hw_sim_store_cut_after(-1);
    pass(false);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, entry_at(NV_STORE_START_LOG, 1u, 0u).kind);
    TEST_ASSERT_TRUE(entry_at(NV_STORE_START_LOG, 1u, 0u).verifies);
    TEST_ASSERT_EQUAL_UINT8(0x10u, entry_at(NV_STORE_START_LOG, 1u, 0u).flags & 0x10u);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_carry_cut_off_by_a_reset_is_retried_after_the_restart_and_the_baseline_stays_readable(void)
{
    int32_t baseline = 0;

    fill_start_sector(0u, 1u, 1u, SLOTS, true, 61);
    hw_sim_restart();
    hw_sim_store_tear_after(0);
    pass(false);
    TEST_ASSERT_FALSE(entry_at(NV_STORE_START_LOG, 1u, 0u).verifies);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);

    hw_sim_restart();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
    pass(false);
    const entry_t again = entry_at(NV_STORE_START_LOG, 1u, 1u);
    TEST_ASSERT_TRUE(again.verifies);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, again.kind);
    TEST_ASSERT_EQUAL_INT32(61, again.baseline);
    TEST_ASSERT_EQUAL_UINT8(0x10u, again.flags & 0x10u);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_baseline_written_with_the_entries_dropped_mark_is_carried_without_it(void)
{
    /* The original baseline bears the mark of entries dropped before it. */
    fill_start_sector(0u, 1u, 1u, SLOTS, true, 61);
    {
        uint8_t *const at = &hw_sim_region(NV_STORE_START_LOG)[1u * WORD];
        at[AT_FLAGS] |= 0x20u;
        const uint32_t check = mains_record_check_value(at, AT_CHECK);
        for (uint32_t i = 0u; i < 4u; i++) {
            at[AT_CHECK + i] = (uint8_t)(check >> (8u * i));
        }
    }
    TEST_ASSERT_TRUE(entry_at(NV_STORE_START_LOG, 0u, 1u).verifies);
    hw_sim_restart();
    pass(false);

    /* The copy carried into the other sector says it is carried, not that anything
     * was dropped before it, and the start's own entry after it carries no mark. */
    const entry_t carried = entry_at(NV_STORE_START_LOG, 1u, 0u);
    TEST_ASSERT_TRUE(carried.verifies);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, carried.kind);
    TEST_ASSERT_EQUAL_UINT8(0x10u, carried.flags & 0x10u);
    TEST_ASSERT_EQUAL_UINT8(0u, carried.flags & 0x20u);
    TEST_ASSERT_EQUAL_UINT8(0u, entry_at(NV_STORE_START_LOG, 1u, 1u).flags & 0x20u);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_baselines_accepted_while_held_beyond_the_queue_leave_the_newest_standing_and_drop_nothing(void)
{
    int32_t baseline = 0;

    /* Held while a load is on: the start's own entry, then more accepted baselines
     * than the queue has room for. */
    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 400u));
    for (int32_t i = 0; i < (int32_t)FAULT_LOG_HELD_MAX_FOR_TEST + 2; i++) {
        hw_fault_baseline_accept(61 + i, HW_CALIBRATION_CALIBRATED);
        pass(false);
    }
    TEST_ASSERT_EQUAL_UINT32(0u, occupied(NV_STORE_START_LOG, 0u));

    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 0u));
    pass(false);
    /* The newest supersedes the ones held before it: one baseline written, the
     * newest, and nothing marked as dropped. */
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_START_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT8(KIND_START, entry_at(NV_STORE_START_LOG, 0u, 0u).kind);
    const entry_t written = entry_at(NV_STORE_START_LOG, 0u, 1u);
    TEST_ASSERT_EQUAL_UINT8(KIND_BASELINE, written.kind);
    TEST_ASSERT_EQUAL_INT32(61 + (int32_t)FAULT_LOG_HELD_MAX_FOR_TEST + 1, written.baseline);
    TEST_ASSERT_EQUAL_UINT8(0u, written.flags & 0x20u);
    TEST_ASSERT_EQUAL_UINT8(0u, entry_at(NV_STORE_START_LOG, 0u, 0u).flags & 0x20u);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61 + (int32_t)FAULT_LOG_HELD_MAX_FOR_TEST + 1, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_failed_write_that_left_a_blank_slot_leaves_no_hole_for_the_next_start_to_read_as_debris(void)
{
    int32_t baseline = 0;

    /* The fault log: a record whose program fails, then good ones. */
    hw_sim_store_cut_after(0);
    record(HW_FAULT_LOAD_DRAWS, 1);
    hw_sim_store_cut_after(-1);
    passes(2u);
    record(HW_FAULT_WELDED_OR_BYPASS, 2);
    record(HW_FAULT_LOAD_DRAWS, 3);
    /* The start log: the baseline's program fails the first time it is tried. */
    hw_sim_store_cut_after(0);
    hw_fault_baseline_accept(61, HW_CALIBRATION_CALIBRATED);
    pass(false);
    hw_sim_store_cut_after(-1);
    passes(3u);
    TEST_ASSERT_EQUAL_UINT32(3u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_EQUAL_UINT32(2u, occupied(NV_STORE_START_LOG, 0u));

    hw_sim_restart();
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    passes(3u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(3u, occupied(NV_STORE_FAULT_LOG, 0u));
    TEST_ASSERT_TRUE(hw_fault_newest().verifies);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_LOAD_DRAWS, hw_fault_newest().condition);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(61, baseline);
    TEST_ASSERT_EQUAL_UINT32(1u, entry_at(NV_STORE_FAULT_LOG, 0u, 0u).measured == 1 ? 1u : 0u);
    TEST_ASSERT_EQUAL_UINT32(3u, entry_at(NV_STORE_FAULT_LOG, 0u, 2u).measured);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_a_start_that_finds_a_full_sector_and_the_remnant_of_a_cut_off_erase_appends_after_the_full_one(void)
{
    /* The older sector's erase was cut off after it began: its first entries, whose
     * sequence numbers are lower, are all that is left. The other is full. */
    fill_start_sector(1u, 1u, 1u, 100u, false, 0);
    fill_start_sector(0u, 5000u, 5000u, SLOTS, false, 0);
    hw_sim_store_erase_polls(50u);
    hw_sim_restart();
    pass(false);

    /* Nothing is appended to the remnant: the older sector is erased first. */
    TEST_ASSERT_TRUE(entry_at(NV_STORE_START_LOG, 1u, 100u).blank);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    passes(60u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(1u, occupied(NV_STORE_START_LOG, 1u));
    TEST_ASSERT_EQUAL_UINT8(KIND_START, entry_at(NV_STORE_START_LOG, 1u, 0u).kind);
    TEST_ASSERT_TRUE(entry_at(NV_STORE_START_LOG, 1u, 0u).start > 5000u);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_an_erase_reported_done_that_left_a_slot_not_erased_is_taken_as_not_done_and_is_started_again(void)
{
    fill_start_sector(0u, 1u, 1u, SLOTS, false, 0);
    fill_start_sector(1u, 5000u, 5000u, SLOTS, false, 0);
    hw_sim_restart();
    hw_sim_store_erase_polls(2u);
    hw_sim_store_erase_leaves_last_slot();
    pass(false);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    passes(4u);
    /* Done as the flash said, not blank as the read-back finds it: nothing is written
     * into the sector, and the erase is begun again. */
    TEST_ASSERT_FALSE(entry_at(NV_STORE_START_LOG, 0u, SLOTS - 1u).blank);
    TEST_ASSERT_EQUAL_UINT32(SLOTS, occupied(NV_STORE_START_LOG, 1u));
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    passes(6u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_TRUE(entry_at(NV_STORE_START_LOG, 0u, SLOTS - 1u).blank);
    TEST_ASSERT_EQUAL_UINT8(KIND_START, entry_at(NV_STORE_START_LOG, 0u, 0u).kind);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C2: Fault records form their own append-only log over two 128 KiB flash sectors in bank 2, and the older sector is erased only when the current one is full and only with load power released, the erase started and completed over later passes without stalling the control step and an entry due meanwhile written when it completes; the erase starts at the first pass with load power released after the current sector fills, a start that finds the older sector partly erased erases it again before any write, and the slots of a partly erased sector are never read as entries, as the newest fault entry or as a baseline; a start counter uses a second such log over two more sectors. They are reached through the existing store seam with a region argument rather than a parallel flash path, the image's memory layout reserves the four sectors, and the host and emulation flash models cover them. The calibration record's sector is never written or erased by the log. Tests fill a sector past its 4096 slots and show the oldest sector erased only then, the newest 4096 entries kept, the calibration record unchanged byte for byte, the control step still running while a sector is erased, two entries due during one erase both written after it in the order they fell due, and a controller reset and a loss of mains with flash retained each landing during an erase followed by a start that completes the erase before writing, reads no partly erased slot as an entry or a baseline, and keeps the newest entry and the last accepted baseline that were written before the erase. Out of scope: preserving records across a bank-2 or mass erase while programming the board.
void test_the_most_that_can_fall_due_during_one_erase_is_held_and_written_in_order_and_one_more_is_dropped_and_said_so(void)
{
    hw_sim_store_erase_polls(30u);
    fill_fault_sector(HW_FAULT_NOT_CONFIRMED, 0);
    fill_fault_sector(HW_FAULT_LOAD_DRAWS, 0);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());

    /* The longest chain and the entries after it: four, all held. */
    for (int32_t i = 1; i <= (int32_t)FAULT_LOG_HELD_MAX_FOR_TEST; i++) {
        record(HW_FAULT_CHECKS_CANNOT_RUN, 100 + i);
    }
    /* A fifth is dropped, and the one after the erase says so. */
    record(HW_FAULT_CHECKS_CANNOT_RUN, 999);
    passes(40u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    for (uint32_t slot = 0u; slot < FAULT_LOG_HELD_MAX_FOR_TEST; slot++) {
        TEST_ASSERT_EQUAL_INT32(101 + (int32_t)slot, entry_at(NV_STORE_FAULT_LOG, 0u, slot).measured);
        TEST_ASSERT_EQUAL_UINT8(0u, entry_at(NV_STORE_FAULT_LOG, 0u, slot).flags & 0x20u);
    }
    TEST_ASSERT_EQUAL_UINT32(FAULT_LOG_HELD_MAX_FOR_TEST, occupied(NV_STORE_FAULT_LOG, 0u));
    record(HW_FAULT_CHECKS_CANNOT_RUN, 777);
    record(HW_FAULT_CHECKS_CANNOT_RUN, 778);
    TEST_ASSERT_EQUAL_INT32(777, entry_at(NV_STORE_FAULT_LOG, 0u, 4u).measured);
    TEST_ASSERT_EQUAL_UINT8(0x20u, entry_at(NV_STORE_FAULT_LOG, 0u, 4u).flags & 0x20u);
    TEST_ASSERT_EQUAL_UINT8(0u, entry_at(NV_STORE_FAULT_LOG, 0u, 5u).flags & 0x20u);
}

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_an_entry_is_one_32_byte_word_with_its_type_version_check_and_the_observed_fields);
    RUN_TEST(test_a_found_at_switch_on_record_with_no_reading_carries_the_no_reading_value);
    RUN_TEST(test_the_three_welded_or_bypass_and_weld_outcomes_carry_distinct_condition_values);
    RUN_TEST(test_an_observation_that_is_not_a_fault_or_acknowledgement_of_a_known_condition_writes_nothing);
    RUN_TEST(test_a_write_that_fails_leaving_its_slot_blank_is_retried_in_that_slot_and_the_next_record_follows);
    RUN_TEST(test_a_sector_filled_past_its_4096_slots_moves_to_the_other_and_the_older_is_erased_only_when_both_are_full);
    RUN_TEST(test_the_start_log_erases_its_older_sector_only_at_a_pass_with_load_power_released);
    RUN_TEST(test_the_calibration_record_is_unchanged_byte_for_byte_by_everything_the_logs_do);
    RUN_TEST(test_no_read_or_program_is_made_while_an_erase_runs_and_every_pass_returns);
    RUN_TEST(test_two_entries_due_during_one_erase_are_both_written_after_it_in_the_order_they_fell_due);
    RUN_TEST(test_a_controller_reset_during_an_erase_is_followed_by_a_start_that_completes_it_before_writing);
    RUN_TEST(test_a_loss_of_mains_with_flash_retained_during_an_erase_is_followed_by_a_start_that_completes_it_before_writing);
    RUN_TEST(test_the_start_log_keeps_the_last_baseline_through_an_erase_cut_by_a_reset_and_never_reads_the_debris);
    RUN_TEST(test_a_sector_that_reads_as_entries_after_an_erase_is_not_entered_into_by_the_next_start);
    RUN_TEST(test_the_start_counter_advances_once_per_start_and_records_carry_the_start_and_seconds);
    RUN_TEST(test_the_seconds_since_a_start_do_not_wrap_with_the_32_bit_millisecond_clock);
    RUN_TEST(test_a_start_after_a_torn_newest_start_entry_takes_a_number_above_a_fault_records);
    RUN_TEST(test_a_record_made_while_the_starts_own_entry_waits_for_an_erase_carries_the_number);
    RUN_TEST(test_a_blank_log_starts_counting_at_one_and_an_unverifying_entry_gives_no_number);
    RUN_TEST(test_a_baseline_entry_holds_the_start_number_and_the_accepted_baseline_and_is_the_last_accepted);
    RUN_TEST(test_a_corrupted_or_torn_newest_start_entry_yields_the_previous_verifying_baseline);
    RUN_TEST(test_a_baseline_due_with_the_start_log_full_waits_and_the_previous_one_stands);
    RUN_TEST(test_the_start_log_moves_to_its_other_sector_and_the_older_one_still_holds_the_baseline);
    RUN_TEST(test_the_newest_fault_entry_is_served_with_its_kind_condition_and_where_found);
    RUN_TEST(test_an_unlatched_switch_on_weld_is_served_as_found_at_switch_on_and_not_in_service);
    RUN_TEST(test_a_torn_or_corrupted_newest_fault_entry_is_served_as_not_verifying_and_an_empty_log_as_none);
    RUN_TEST(test_a_record_made_with_load_power_commanded_is_programmed_only_once_a_pass_finds_it_released);
    RUN_TEST(test_a_baseline_accepted_with_a_load_commanded_on_is_programmed_only_once_every_load_is_off_and_in_order);
    RUN_TEST(test_an_off_command_the_seam_refused_leaves_the_load_on_and_blocks_every_start_log_program);
    RUN_TEST(test_the_baseline_survives_a_start_log_filled_by_starts_that_passed_nothing_by_being_carried_into_each_new_sector);
    RUN_TEST(test_a_carry_whose_program_keeps_failing_is_tried_once_a_pass_and_never_lets_the_older_sector_be_erased);
    RUN_TEST(test_a_carry_cut_off_by_a_reset_is_retried_after_the_restart_and_the_baseline_stays_readable);
    RUN_TEST(test_a_baseline_written_with_the_entries_dropped_mark_is_carried_without_it);
    RUN_TEST(test_baselines_accepted_while_held_beyond_the_queue_leave_the_newest_standing_and_drop_nothing);
    RUN_TEST(test_a_failed_write_that_left_a_blank_slot_leaves_no_hole_for_the_next_start_to_read_as_debris);
    RUN_TEST(test_a_start_that_finds_a_full_sector_and_the_remnant_of_a_cut_off_erase_appends_after_the_full_one);
    RUN_TEST(test_an_erase_reported_done_that_left_a_slot_not_erased_is_taken_as_not_done_and_is_started_again);
    RUN_TEST(test_the_most_that_can_fall_due_during_one_erase_is_held_and_written_in_order_and_one_more_is_dropped_and_said_so);
    RUN_TEST(test_a_write_cut_off_part_way_uses_its_slot_and_the_next_record_lands_after_it);
    return UNITY_END();
}
