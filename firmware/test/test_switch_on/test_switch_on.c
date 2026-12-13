/*
 * The switch-on sequence and the panel showing it, run against the simulated
 * seam with a small supply standing behind it.
 *
 * The supply presents a zero-crossing edge each half-cycle, switches a driven
 * heater at the crossings as the board's switching does, holds the load-power
 * contact closed only while the proof-of-life output keeps rising, and answers
 * the seam's current reading from the half-cycles that have actually passed. So
 * a pulse that is a half-cycle short, or a reading taken a half-cycle early,
 * reads differently here as it would on the machine.
 */
#include <unity.h>

#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "control.h"
#include "hw_interface.h"
#include "hw_sim.h"
#include "indication_declaration.h"
#include "indication_render.h"
#include "mains_calibration.h"
#include "steam_control.h"
#include "switch_on.h"

#define STANDING_MA 55
#define HISTORY 64u
#define PWR_BIT 1u
#define HOLD_MS 100u
#define PULSES_MAX 128u

static indication_table_t table;
static switch_on_t machine;

typedef struct {
    uint32_t channel;
    uint32_t half_cycles; /* crossings that found the pin high */
    bool contact_commanded; /* proof of life had risen by the time it started */
    uint32_t started_ms;
    uint32_t ended_halves; /* crossings seen when the pin went low */
} pulse_t;

static struct {
    double half_ms;
    double next_edge_ms;
    uint32_t now_ms;
    bool edges_lost;
    int32_t heater_ma[2];
    bool welded;
    bool never_makes;
    int32_t off_load_ma;
    /* A draw that flows whatever the contact's state. */
    int32_t bypass_ma;
    /* A load that draws only from the pulse this many have been started
     * (0: never), as a contact closing late behind one does. */
    int32_t late_load_ma;
    uint32_t late_load_after_pulses;
    hw_reading_status_t reading_status;
    int32_t history[HISTORY];
    uint32_t halves;
    int32_t conducting_ma;
    uint32_t rises;
    uint32_t last_rise_ms;
    uint32_t first_rise_ms;
    uint32_t longest_gap_ms;
    bool rose_with_a_load_on;
    /* Each attempt's first proof-of-life edge, and how many came with a load on. */
    uint32_t attempts;
    uint32_t attempts_with_a_load_on;
    /* Whether the attempt running has commanded load power yet. */
    bool commanded;
    pulse_t pulses[PULSES_MAX];
    uint32_t pulse_count;
    bool pin[2];
    uint32_t reads;
    uint32_t read_cycles[64];
    uint32_t read_ms[64];
    uint32_t read_halves[64];
    bool read_at_edge[64];
    uint32_t last_edge_ms;
    uint32_t passes;
    /* Time the contact-open all-off reading takes inside its pass, and how long
     * after that pass began the next crossing comes; 0 leaves both alone. */
    uint32_t open_read_ms;
    uint32_t next_edge_after_open_read_ms;
} supply;

static bool contact_closed(void)
{
    if (supply.welded) {
        return true;
    }
    return !supply.never_makes && supply.rises > 0u && supply.now_ms - supply.last_rise_ms < HOLD_MS;
}

static hw_reading_t answer_reading(uint32_t cycles)
{
    hw_reading_t reading = { supply.reading_status, 0, HW_CALIBRATION_NOT_APPLICABLE };
    const uint32_t halves = 2u * cycles;
    int64_t squares = 0;

    if (supply.reads < 64u) {
        supply.read_cycles[supply.reads] = cycles;
        supply.read_ms[supply.reads] = supply.now_ms;
        supply.read_halves[supply.reads] = supply.halves;
        supply.read_at_edge[supply.reads] = supply.now_ms == supply.last_edge_ms;
    }
    if (supply.reads == 4u && supply.open_read_ms != 0u) {
        supply.next_edge_ms = (double)(supply.now_ms + supply.next_edge_after_open_read_ms);
        hw_sim_advance_millis(supply.open_read_ms);
        supply.now_ms += supply.open_read_ms;
    }
    supply.reads++;
    if (halves > supply.halves) {
        reading.status = HW_READING_ABSENT;
        return reading;
    }
    for (uint32_t i = 1u; i <= halves; i++) {
        const int64_t value = supply.history[(supply.halves - i) % HISTORY];
        squares += value * value;
    }
    const int64_t mean = squares / (int64_t)halves;
    int32_t root = 0;
    while ((int64_t)(root + 1) * (root + 1) <= mean) {
        root++;
    }
    reading.value_milli = root;
    return reading;
}

static void crossing(void)
{
    /* The half-cycle just ended carried what was decided at the crossing that
     * began it. */
    supply.history[supply.halves % HISTORY] = supply.conducting_ma;
    supply.halves++;

    int32_t current = STANDING_MA + supply.bypass_ma;
    for (uint32_t heater = 0u; heater < 2u; heater++) {
        if (hw_sim_output((hw_output_channel_t)heater) != 0u) {
            if (contact_closed()) {
                current += supply.heater_ma[heater];
            }
            if (supply.pin[heater] && supply.pulse_count > 0u) {
                supply.pulses[supply.pulse_count - 1u].half_cycles++;
            }
        }
    }
    if (contact_closed()) {
        current += supply.off_load_ma;
        if (supply.late_load_after_pulses != 0u &&
            supply.pulse_count >= supply.late_load_after_pulses) {
            current += supply.late_load_ma;
        }
    }
    supply.conducting_ma = current;
}

static bool any_load_driven(void)
{
    for (int channel = 0; channel < (int)ACTUATION_CHANNEL_COUNT; channel++) {
        if (hw_sim_output((hw_output_channel_t)channel) != 0u) {
            return true;
        }
    }
    return false;
}

static void observe(void)
{
    const uint32_t rises = hw_sim_proof_of_life_rises();
    if (rises != supply.rises) {
        if (supply.rises == 0u) {
            supply.first_rise_ms = supply.now_ms;
            supply.rose_with_a_load_on = any_load_driven();
        }
        if (supply.rises == 0u || supply.now_ms - supply.last_rise_ms > HOLD_MS) {
            supply.attempts++;
            supply.commanded = true;
            if (any_load_driven()) {
                supply.attempts_with_a_load_on++;
            }
        } else if (supply.now_ms - supply.last_rise_ms > supply.longest_gap_ms) {
            supply.longest_gap_ms = supply.now_ms - supply.last_rise_ms;
        }
        supply.rises = rises;
        supply.last_rise_ms = supply.now_ms;
    }
    if (machine.state == SWITCH_ON_RETRY_WAIT || machine.state == SWITCH_ON_STANDBY) {
        supply.commanded = false;
    }
    for (uint32_t heater = 0u; heater < 2u; heater++) {
        const bool high = hw_sim_output((hw_output_channel_t)heater) != 0u;
        if (high && !supply.pin[heater] && supply.pulse_count < PULSES_MAX) {
            TEST_ASSERT_FALSE_MESSAGE(supply.pin[1u - heater], "two heaters driven at once");
            pulse_t *const pulse = &supply.pulses[supply.pulse_count++];
            pulse->channel = heater;
            pulse->half_cycles = 0u;
            pulse->contact_commanded = supply.commanded;
            pulse->started_ms = supply.now_ms;
        }
        if (!high && supply.pin[heater] && supply.pulse_count > 0u) {
            supply.pulses[supply.pulse_count - 1u].ended_halves = supply.halves;
        }
        supply.pin[heater] = high;
    }
}

static void run_ms(uint32_t millis)
{
    for (uint32_t i = 0u; i < millis; i++) {
        hw_sim_advance_millis(1u);
        supply.now_ms++;
        if ((double)supply.now_ms >= supply.next_edge_ms) {
            supply.next_edge_ms += supply.half_ms;
            if (!supply.edges_lost) {
                crossing();
                hw_sim_zero_cross();
                supply.last_edge_ms = supply.now_ms;
            }
        }
        if (switch_on_due(&machine)) {
            switch_on_step(&machine);
            supply.passes++;
            observe();
        }
    }
}

static void castings(int32_t brew_milli_c, int32_t steam_milli_c)
{
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID, brew_milli_c);
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_VALID, steam_milli_c);
}

static void start_supply(double hertz)
{
    memset(&supply, 0, sizeof supply);
    supply.half_ms = 500.0 / hertz;
    supply.next_edge_ms = supply.half_ms;
    supply.heater_ma[0] = 4360;
    supply.heater_ma[1] = 4890;
    supply.reading_status = HW_READING_VALID;
}

static void come_up(void)
{
    switch_on_init(&machine, &table);
}

static void service_key(bool down);

void setUp(void)
{
    static char text[32768];
    indication_declaration_error_t fault;
    FILE *const handle = fopen(REFERENCE_INDICATION_PATH, "rb");

    TEST_ASSERT_NOT_NULL(handle);
    const size_t length = fread(text, 1u, sizeof text, handle);
    (void)fclose(handle);
    TEST_ASSERT_TRUE(indication_declaration_load(text, length, &table, &fault));

    hw_sim_store_erase_all();
    hw_sim_reset();
    hw_sim_on_cycles_read(answer_reading);
    castings(20000, 20000);
    start_supply(50.0);
    come_up();
}

void tearDown(void)
{
}

static void press_power(void)
{
    run_ms(100u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(60u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
}

static uint32_t run_until(switch_on_state_t state, uint32_t limit_ms)
{
    for (uint32_t i = 0u; i < limit_ms && machine.state != state; i++) {
        run_ms(1u);
    }
    TEST_ASSERT_EQUAL_INT(state, machine.state);
    return supply.now_ms;
}

static uint32_t keys_in(uint32_t mask)
{
    uint32_t count = 0u;

    for (; mask != 0u; mask >>= 1) {
        count += mask & 1u;
    }
    return count;
}

static void assert_standby(void)
{
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    TEST_ASSERT_FALSE(hw_sim_buzzer());
}

static void assert_released(switch_on_state_t outcome, indication_condition_t condition)
{
    TEST_ASSERT_EQUAL_INT(outcome, machine.state);
    TEST_ASSERT_FALSE(any_load_driven());
    const uint32_t rises = hw_sim_proof_of_life_rises();
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_INT(condition, machine.render.condition);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: with no key pressed after it comes up, the firmware stays in standby: no proof-of-life edges, every load commanded off, every indicator and the buzzer off
void test_standby_is_held_with_no_press(void)
{
    run_ms(10000u);
    assert_standby();
    TEST_ASSERT_EQUAL_UINT32(0u, supply.reads);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: A power key already held when the controller comes up or is reset is not a press until it has been released and pressed again
void test_a_key_held_when_it_comes_up_is_not_a_press(void)
{
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    come_up();
    run_ms(2000u);
    assert_standby();

    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    run_ms(100u);
    assert_standby();
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(100u);
    TEST_ASSERT_NOT_EQUAL(SWITCH_ON_STANDBY, machine.state);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: A press and release of the power key starts the switch-on sequence; the machine stays in standby until then
void test_contact_bounce_and_other_keys_are_not_a_press(void)
{
    run_ms(100u);
    for (int i = 0; i < 20; i++) {
        hw_sim_set_key(HW_PANEL_KEY_POWER, true);
        run_ms(5u);
        hw_sim_set_key(HW_PANEL_KEY_POWER, false);
        run_ms(5u);
    }
    for (uint32_t key = 1u; key < HW_PANEL_KEY_COUNT; key++) {
        hw_sim_set_key(key, true);
        run_ms(100u);
        hw_sim_set_key(key, false);
        run_ms(100u);
    }
    assert_standby();
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: a controller reset returns the machine to standby, never to a point inside the sequence
void test_coming_up_again_inside_the_sequence_is_standby(void)
{
    press_power();
    run_ms(600u);
    TEST_ASSERT_NOT_EQUAL(SWITCH_ON_STANDBY, machine.state);

    hw_sim_restart();
    hw_sim_on_cycles_read(answer_reading);
    castings(20000, 20000);
    start_supply(50.0);
    come_up();
    run_ms(2000u);
    assert_standby();
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: the sequence runs in order: a brief pulse of each heater with the load-power contact commanded open, then load power commanded with every load commanded off, then after a 200 ms settle an all-off reading of equal length, then confirmation
void test_the_press_runs_the_sequence_in_order(void)
{
    press_power();
    run_until(SWITCH_ON_READY, 5000u);

    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[0].channel);
    TEST_ASSERT_FALSE(supply.pulses[0].contact_commanded);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[1].channel);
    TEST_ASSERT_FALSE(supply.pulses[1].contact_commanded);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[2].channel);
    TEST_ASSERT_TRUE(supply.pulses[2].contact_commanded);

    TEST_ASSERT_FALSE(supply.rose_with_a_load_on);
    TEST_ASSERT_TRUE(supply.first_rise_ms > supply.pulses[1].started_ms + 100u);
    /* Each open pulse's own baseline and reading, the contact-open all-off, the
     * post-close all-off, the confirming reading and the all-off after it, all
     * over four cycles. */
    TEST_ASSERT_EQUAL_UINT32(8u, supply.reads);
    for (uint32_t i = 0u; i < supply.reads; i++) {
        TEST_ASSERT_EQUAL_UINT32(4u, supply.read_cycles[i]);
        TEST_ASSERT_TRUE_MESSAGE(supply.read_at_edge[i], "a reading was not taken at a crossing");
    }
    TEST_ASSERT_TRUE(supply.read_ms[4] < supply.first_rise_ms + 1u);
    /* The post-close reading's four cycles lie wholly after the settle. */
    TEST_ASSERT_TRUE(supply.read_ms[5] >= supply.first_rise_ms + 200u + 80u);
}

static void assert_five_cycle_pulses(double hertz)
{
    start_supply(hertz);
    come_up();
    press_power();
    run_ms(2000u);

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
    for (uint32_t i = 0u; i < supply.pulse_count; i++) {
        TEST_ASSERT_EQUAL_UINT32(10u, supply.pulses[i].half_cycles);
    }
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A pulse commands one heater for five whole mains cycles starting at a supply zero crossing; cycles are counted from the zero-crossing edges, never assumed from a nominal supply frequency
void test_a_pulse_is_five_cycles_at_50_hz(void)
{
    assert_five_cycle_pulses(50.0);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: cycles are counted from the zero-crossing edges the main board presents, never assumed from a nominal supply frequency
void test_a_pulse_is_five_cycles_at_60_hz(void)
{
    assert_five_cycle_pulses(60.0);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: With the coffee heater injected open, load power is still confirmed by the steam heater where it was pulsed with the contact open
void test_an_open_coffee_heater_is_confirmed_by_the_steam_heater(void)
{
    supply.heater_ma[0] = 0;
    press_power();
    run_ms(2000u);

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(4u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[2].channel);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[3].channel);
    TEST_ASSERT_TRUE(supply.pulses[3].contact_commanded);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: Where no pulsed heater gives a confirming draw, load power is released and the ready entry is never shown
void test_no_draw_releases_load_power_and_never_shows_ready(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    for (int i = 0; i < 200; i++) {
        run_ms(10u);
        TEST_ASSERT_NOT_EQUAL(INDICATION_CONDITION_READY, machine.render.condition);
        TEST_ASSERT_FALSE(hw_sim_buzzer());
    }
    TEST_ASSERT_TRUE(supply.rises > 0u);
    assert_released(SWITCH_ON_RETRY_WAIT, INDICATION_CONDITION_CHECKING_OR_RETRYING);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A rise of at least 1.0 A over the post-close all-off reading of equal length is a confirming draw
void test_a_rise_of_exactly_one_amp_confirms_and_less_does_not(void)
{
    supply.heater_ma[0] = 1000;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);

    setUp();
    supply.heater_ma[0] = 990;
    supply.heater_ma[1] = 990;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_RETRY_WAIT, machine.state);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: a heater is pulsed only where its casting temperature is established and below the existing protection trip point; only the draw of a heater pulsed with the contact open confirms
void test_a_casting_not_established_or_at_its_trip_point_is_not_pulsed(void)
{
    const struct {
        hw_reading_status_t brew_status;
        int32_t brew;
        int32_t steam;
        uint32_t only;
    } cases[] = {
        { HW_READING_FAILED, 20000, 20000, 1u },
        { HW_READING_ABSENT, 20000, 20000, 1u },
        { HW_READING_VALID, (int32_t)(CONTROL_PROTECTION_TRIP_C * 1000.0f), 20000, 1u },
        { HW_READING_VALID, 20000, (int32_t)(STEAM_CONTROL_PROTECTION_TRIP_C * 1000.0f), 0u },
    };

    for (size_t i = 0u; i < sizeof cases / sizeof cases[0]; i++) {
        setUp();
        castings(cases[i].brew, cases[i].steam);
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, cases[i].brew_status, cases[i].brew);
        press_power();
        run_ms(2000u);
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
        TEST_ASSERT_EQUAL_UINT32(2u, supply.pulse_count);
        TEST_ASSERT_EQUAL_UINT32(cases[i].only, supply.pulses[0].channel);
        TEST_ASSERT_EQUAL_UINT32(cases[i].only, supply.pulses[1].channel);
    }

    /* Just under the trip points both are pulsed. */
    setUp();
    castings((int32_t)(CONTROL_PROTECTION_TRIP_C * 1000.0f) - 1,
             (int32_t)(STEAM_CONTROL_PROTECTION_TRIP_C * 1000.0f) - 1);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A pulse commands one heater for five whole mains cycles starting at a supply zero crossing, with every other load off, and the aggregate mains current is read over the last four cycles, ending at a zero crossing, by the same reading operation that takes the all-off readings. Cycles are counted from the zero-crossing edges the main board presents, two falling edges per mains cycle as its supply-timing front end records, so a whole cycle is two counted edges; they are never assumed from a nominal supply frequency, and a test holds the five-cycle pulse and the four-cycle reading to simulated time at the plant's supply frequency. A rise of at least 1.0 A over the post-close all-off reading of equal length, taken after load power is commanded and has settled, is a confirming draw. The heaters pulsed with the contact open are pulsed first to confirm, the coffee heater first and the steam heater only where the coffee heater does not draw, and only their draw confirms; a heater is pulsed only where its casting temperature is established (its reading carries a valid status) and below the existing protection trip point for that thermoblock; a heater not pulsed with the contact open is pulsed, if at all, only after none of those draws, and its draw never confirms (that later pulse and the outcome it gives are delivered by the cannot-run leaf). With the coffee heater injected open, load power is still confirmed by the steam heater where it was pulsed with the contact open. Where no pulsed heater gives a confirming draw (both heaters injected open), load power is released and the ready entry is never shown. A confirmed run ends with the ready entry shown on the indicator and buzzer pins: switched on, checks passed and load power confirmed with every load off, with no thermal claim. Out of scope: what follows when no heater draws, which the retry leaf delivers, and the cases where the checks cannot run.
void test_a_casting_lost_after_its_open_pulse_is_not_pulsed_to_confirm(void)
{
    const struct {
        hw_reading_status_t status;
        int32_t brew;
    } cases[] = {
        { HW_READING_VALID, (int32_t)(CONTROL_PROTECTION_TRIP_C * 1000.0f) },
        { HW_READING_FAILED, 20000 },
    };

    for (size_t i = 0u; i < sizeof cases / sizeof cases[0]; i++) {
        setUp();
        press_power();
        /* Load power is commanded only once the open pulses have passed. */
        for (int millis = 0; millis < 2000 && supply.rises == 0u; millis++) {
            run_ms(1u);
        }
        TEST_ASSERT_TRUE(supply.rises > 0u);
        TEST_ASSERT_EQUAL_UINT32(2u, supply.pulse_count);
        TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[0].channel);
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, cases[i].status, cases[i].brew);
        run_ms(2000u);

        TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
        TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
        TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[2].channel);
        TEST_ASSERT_TRUE(supply.pulses[2].contact_commanded);
    }
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A pulse commands one heater for five whole mains cycles starting at a supply zero crossing, with every other load off, and the aggregate mains current is read over the last four cycles, ending at a zero crossing, by the same reading operation that takes the all-off readings. Cycles are counted from the zero-crossing edges the main board presents, two falling edges per mains cycle as its supply-timing front end records, so a whole cycle is two counted edges; they are never assumed from a nominal supply frequency, and a test holds the five-cycle pulse and the four-cycle reading to simulated time at the plant's supply frequency. A rise of at least 1.0 A over the post-close all-off reading of equal length, taken after load power is commanded and has settled, is a confirming draw. The heaters pulsed with the contact open are pulsed first to confirm, the coffee heater first and the steam heater only where the coffee heater does not draw, and only their draw confirms; a heater is pulsed only where its casting temperature is established (its reading carries a valid status) and below the existing protection trip point for that thermoblock; a heater not pulsed with the contact open is pulsed, if at all, only after none of those draws, and its draw never confirms (that later pulse and the outcome it gives are delivered by the cannot-run leaf). With the coffee heater injected open, load power is still confirmed by the steam heater where it was pulsed with the contact open. Where no pulsed heater gives a confirming draw (both heaters injected open), load power is released and the ready entry is never shown. A confirmed run ends with the ready entry shown on the indicator and buzzer pins: switched on, checks passed and load power confirmed with every load off, with no thermal claim. Out of scope: what follows when no heater draws, which the retry leaf delivers, and the cases where the checks cannot run.
void test_a_casting_lost_during_the_quiet_wait_is_not_pulsed_open(void)
{
    const struct {
        hw_reading_status_t status;
        int32_t brew;
    } cases[] = {
        { HW_READING_FAILED, 20000 },
        { HW_READING_VALID, (int32_t)(CONTROL_PROTECTION_TRIP_C * 1000.0f) },
    };

    for (size_t i = 0u; i < sizeof cases / sizeof cases[0]; i++) {
        setUp();
        press_power();
        /* The coffee heater is chosen for its open pulse and waits its quiet
         * interval; its casting is lost or reaches the trip point during it. */
        for (int millis = 0; millis < 2000 && machine.state != SWITCH_ON_OPEN_PULSE_QUIET; millis++) {
            run_ms(1u);
        }
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_OPEN_PULSE_QUIET, machine.state);
        TEST_ASSERT_EQUAL_UINT32(0u, machine.heater);
        hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, cases[i].status, cases[i].brew);
        run_ms(2000u);

        for (uint32_t p = 0u; p < supply.pulse_count; p++) {
            TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[p].channel);
        }
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    }
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: a heater not pulsed with the contact open never confirms
void test_a_heater_not_pulsed_open_does_not_confirm(void)
{
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_ms(600u);
    castings(20000, 20000);
    run_ms(1500u);
    /* It was pulsed, and drew nothing: no heater drew at all. */
    assert_released(SWITCH_ON_RETRY_WAIT, INDICATION_CONDITION_CHECKING_OR_RETRYING);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[0].channel);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[1].channel);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[2].channel);
    TEST_ASSERT_TRUE(supply.pulses[2].contact_commanded);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: load power is commanded only after the open pulses: a heater that draws with the contact commanded open, or none that may be pulsed, leaves load power uncommanded
void test_load_power_is_never_commanded_without_a_passed_open_check(void)
{
    supply.welded = true;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
    assert_released(SWITCH_ON_WELDED, INDICATION_CONDITION_CONTACT_WELDED);

    setUp();
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulse_count);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: then load power commanded with every load commanded off, then after a 200 ms settle an all-off reading of equal length
void test_the_settle_runs_from_the_first_edge_not_from_the_pass_that_commanded_it(void)
{
    /* The first edge comes 5 ms into the commanding pass. Half-cycles of 11 ms
     * leave timer passes between crossings: crossings 191 and 202 ms after that
     * pass began, with a timer pass at 201, where a settle timed from the pass
     * would end and its reading would begin at 202, before the 205 that is due. */
    start_supply(500.0 / 11.0);
    supply.open_read_ms = 5u;
    supply.next_edge_after_open_read_ms = 15u;
    press_power();
    run_until(SWITCH_ON_READY, 5000u);

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(8u, supply.reads);
    TEST_ASSERT_EQUAL_UINT32(supply.read_ms[4] + 5u, supply.first_rise_ms);
    TEST_ASSERT_TRUE(supply.read_at_edge[5]);
    /* The reading's window is the four cycles, 88 ms, that end at it. */
    TEST_ASSERT_TRUE(supply.read_ms[5] - 88u >= supply.first_rise_ms + 200u);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: after a 200 ms settle an all-off reading of equal length is compared with the contact-open all-off reading, and only then confirmation
void test_the_post_close_reading_is_compared_with_the_contact_open_one(void)
{
    supply.off_load_ma = 50;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(2u, supply.pulse_count);
    assert_released(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);

    setUp();
    supply.off_load_ma = 49;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
void test_a_step_of_50_ma_after_load_power_is_made_is_a_load_drawing_and_49_is_not(void)
{
    const indication_entry_t *const entry = &table.entries[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF];
    bool sounded = false;

    supply.off_load_ma = 50;
    press_power();
    for (uint32_t i = 0u; i < 2000u; i++) {
        run_ms(1u);
        sounded = sounded || hw_sim_buzzer();
    }
    /* Found before any heater was pulsed to confirm: the two open pulses only. */
    TEST_ASSERT_EQUAL_UINT32(2u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.attempts_with_a_load_on);
    assert_released(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    /* The entry the table declares for it: PWR and PRG, a sound once. */
    TEST_ASSERT_EQUAL_UINT32(2u, keys_in(entry->keys));
    TEST_ASSERT_EQUAL_INT(INDICATION_SOUND_FAULT, entry->sound);
    TEST_ASSERT_TRUE(sounded);
    TEST_ASSERT_EQUAL_UINT32(entry->keys, hw_sim_indicators() | entry->keys);
    /* Held off, whatever time passes: nothing retried or commanded. */
    run_ms(60000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);
    TEST_ASSERT_EQUAL_UINT32(2u, supply.pulse_count);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());

    setUp();
    supply.off_load_ma = 49;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
void test_a_step_of_50_ma_after_a_confirming_draw_is_a_load_drawing_and_49_is_not(void)
{
    supply.late_load_ma = 50;
    supply.late_load_after_pulses = 3u;
    press_power();
    run_ms(2000u);
    /* The coffee heater confirmed the contact; the repeat reading then found the load. */
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[2].channel);
    assert_released(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    /* Load power was kept while the pulse ran and is released now. */
    TEST_ASSERT_TRUE(supply.pulses[2].contact_commanded);

    setUp();
    supply.late_load_ma = 49;
    supply.late_load_after_pulses = 3u;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life());
}

/// SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
void test_the_repeat_reading_waits_the_quiet_interval_from_the_confirming_heaters_switch_off(void)
{
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
    /* The confirming heater's 4.36 A is not in a reading that waited: it would
     * read as a load drawing had it been taken at the switch-off. The last
     * reading is the repeat one, 9 crossings (4 cycles and 1) after the heater
     * was switched off. */
    const uint32_t last = supply.reads - 1u;
    TEST_ASSERT_EQUAL_UINT32(4u, supply.read_cycles[last]);
    TEST_ASSERT_EQUAL_UINT32(9u, supply.read_halves[last] - supply.pulses[2].ended_halves);
    TEST_ASSERT_TRUE(supply.read_halves[last] > supply.read_halves[last - 1u]);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
void test_a_confirming_heater_still_conducting_one_crossing_after_switch_off_is_not_a_load_drawing(void)
{
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);

    /* The confirming heater, switched off at a crossing, still conducts to the end of the
     * half-cycle it was in, and the fixture carries that current in the supply history. */
    const uint32_t ended = supply.pulses[2].ended_halves;
    TEST_ASSERT_TRUE(ended != 0u);
    /* The repeat reading's window starts after that half-cycle, not on it. */
    const uint32_t last = supply.reads - 1u;
    TEST_ASSERT_TRUE(supply.read_halves[last] - 2u * supply.read_cycles[last] > ended);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
void test_a_load_found_after_a_confirming_draw_stays_held_and_is_found_again_at_the_next_switch_on(void)
{
    supply.late_load_ma = 80;
    supply.late_load_after_pulses = 3u;
    press_power();
    run_ms(2000u);
    assert_released(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    const uint32_t rises = hw_sim_proof_of_life_rises();
    run_ms(60000u);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);

    /* A reset brings it back unacknowledged, and the service key held releases
     * it; the press then finds it again. */
    come_up();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);
    service_key(true);
    run_until(SWITCH_ON_STANDBY, 2100u);
    service_key(false);
    run_ms(100u);
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    supply.late_load_after_pulses = 6u;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);
    TEST_ASSERT_EQUAL_UINT32(6u, supply.pulse_count);

    /* With the failure gone, the fault acknowledged, the next switch-on runs to
     * ready. */
    supply.late_load_ma = 0;
    come_up();
    run_ms(100u);
    service_key(true);
    run_until(SWITCH_ON_STANDBY, 2100u);
    service_key(false);
    run_ms(100u);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-LOAD-DRAWING-WHILE-COMMANDED-OFF-AT-SWITCH-ON.C1: With every load commanded off, a step of at least 50 mA in the aggregate mains current from the contact-open reading to an equal-length reading taken 200 ms after load power is commanded means a load draws while commanded off, and the same comparison with the contact-open reading is repeated after a confirming heater draw, over an equal-length reading that begins only after the quiet interval every other all-off reading waits, counted from the confirming heater's switch-off, so a heater still conducting its last half-cycle is not counted. Either finding releases load power by stopping the proof of life, keeps every load off and holds the machine off with the load-draws-while-commanded-off entry on the pins as that condition's entry in the indication table declares. It is found again at the next switch-on while the failure stands. The plant's shorted-switch and stuck-contact currents draw only while the contact is closed. Out of scope: detecting such a draw in service and the safe state that follows, which the heater-fault increment owns, and confirming the pump and valve while running.
void test_a_repeat_reading_that_cannot_be_had_does_not_show_ready(void)
{
    press_power();
    /* Run to the confirming pulse, then lose the reading. */
    while (supply.pulse_count < 3u) {
        run_ms(1u);
    }
    supply.reading_status = HW_READING_FAILED;
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: the aggregate mains current is read by the same reading operation that takes the all-off readings; with no reading to judge by, ready is never shown
void test_a_reading_that_cannot_be_trusted_ends_short_of_ready(void)
{
    const hw_reading_status_t statuses[] = { HW_READING_FAILED, HW_READING_ABSENT };

    for (size_t i = 0u; i < 2u; i++) {
        setUp();
        supply.reading_status = statuses[i];
        press_power();
        run_ms(2000u);
        TEST_ASSERT_EQUAL_UINT32(0u, supply.pulse_count);
        TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
        assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
    }

    setUp();
    press_power();
    while (supply.rises == 0u) {
        run_ms(1u);
    }
    supply.reading_status = HW_READING_FAILED;
    run_ms(1000u);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: a pulse is counted from zero-crossing edges, so edges that stop leave no heater commanded
void test_edges_lost_during_a_pulse_leave_no_heater_on(void)
{
    press_power();
    while (!(supply.pin[0] && supply.rises > 0u)) {
        run_ms(1u);
    }
    supply.edges_lost = true;
    run_ms(40u);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A pulse commands one heater with every other load off; a command the seam refuses ends the checks with nothing driven
void test_a_refused_heater_command_ends_the_checks(void)
{
    hw_sim_set_output_channel_refused(ACTUATION_CHANNEL_BREW_HEATER, true);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
}

/* Run until the machine is in `state`, for at most `limit_ms`; the time it was
 * first seen in it. */
/// SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C2: Where no heater draws on confirmation, load power is released by stopping the proof of life so that the contact's coil cools, the checking or retrying entry is shown, and about every 30 s the whole switch-on sequence runs again: the weld check with the contact open, the all-off check after closing, then confirmation. The retry interval runs from each release, and the 10 minutes run from the first release for want of a draw after the press. After about 10 minutes without confirmation the load power not confirmed entry is shown and the state line's documented condition field, which names the indication-table condition the decoded pins match, reads load power not confirmed, naming no failed part. Once that entry is shown no further attempt is made: load power stays released and the machine stays in that state until the power key leaves it. A retry that confirms ends in ready. The test steps simulated time and asserts the retry interval and the time to the fault within a tolerance the leaf's test states with its reason. Out of scope: the choice of a tighter figure for either time, which the load-power decision owns, and leaving these states by the power key, which the key leaf verifies.
void test_unconfirmed_load_power_is_released_and_the_whole_sequence_runs_again_every_30_s(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    const uint32_t first_release = run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    const uint32_t rises = hw_sim_proof_of_life_rises();
    TEST_ASSERT_TRUE(rises > 0u);
    TEST_ASSERT_EQUAL_UINT32(4u, supply.pulse_count);

    /* The wait: load power released, nothing driven, and the retrying entry, which
     * flashes. Left alone, a pump the sequence did not command stays off at the
     * retry because the sequence commands every load off before it begins. */
    bool lit = false;
    bool dark = false;
    while (supply.now_ms - first_release < SWITCH_ON_RETRY_INTERVAL_MS - 100u) {
        run_ms(10u);
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_RETRY_WAIT, machine.state);
        TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CHECKING_OR_RETRYING,
                              machine.render.condition);
        TEST_ASSERT_FALSE(hw_sim_proof_of_life());
        TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
        TEST_ASSERT_FALSE(any_load_driven());
        TEST_ASSERT_FALSE(hw_sim_buzzer());
        lit = lit || hw_sim_indicators() == PWR_BIT;
        dark = dark || hw_sim_indicators() == 0u;
    }
    TEST_ASSERT_TRUE(lit && dark);
    TEST_ASSERT_FALSE(contact_closed());
    (void)hw_output_set(ACTUATION_CHANNEL_PUMP, ACTUATION_FULL_SCALE);
    (void)hw_output_set(ACTUATION_CHANNEL_STEAM_PUMP, ACTUATION_FULL_SCALE);

    /* The retry begins 30 s after the release, within the pass that finds the
     * interval over: a pass is at most the control step interval, plus the
     * millisecond this test steps in. */
    uint32_t started = supply.now_ms;
    while (machine.state == SWITCH_ON_RETRY_WAIT) {
        run_ms(1u);
        started = supply.now_ms;
    }
    TEST_ASSERT_TRUE(started - first_release >= SWITCH_ON_RETRY_INTERVAL_MS);
    TEST_ASSERT_TRUE(started - first_release <= SWITCH_ON_RETRY_INTERVAL_MS + CONTROL_STEP_INTERVAL_MS + 1u);
    TEST_ASSERT_FALSE(any_load_driven());

    /* The second attempt is the whole sequence: the weld pulse of each heater with
     * the contact open, the all-off check after closing, then each confirmation. */
    const uint32_t second_release = run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    TEST_ASSERT_EQUAL_UINT32(8u, supply.pulse_count);
    for (uint32_t i = 4u; i < 8u; i++) {
        TEST_ASSERT_EQUAL_UINT32(i % 2u, supply.pulses[i].channel);
        TEST_ASSERT_EQUAL(i >= 6u, supply.pulses[i].contact_commanded);
    }
    TEST_ASSERT_EQUAL_UINT32(2u, supply.attempts);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.attempts_with_a_load_on);
    TEST_ASSERT_TRUE(second_release - started < 3000u);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life_rises() > rises);

    /* And the interval runs from this release, not from the first. */
    run_ms(SWITCH_ON_RETRY_INTERVAL_MS - 200u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_RETRY_WAIT, machine.state);
    run_ms(400u);
    TEST_ASSERT_NOT_EQUAL(SWITCH_ON_RETRY_WAIT, machine.state);
}

/// SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C2: Where no heater draws on confirmation, load power is released by stopping the proof of life so that the contact's coil cools, the checking or retrying entry is shown, and about every 30 s the whole switch-on sequence runs again: the weld check with the contact open, the all-off check after closing, then confirmation. The retry interval runs from each release, and the 10 minutes run from the first release for want of a draw after the press. After about 10 minutes without confirmation the load power not confirmed entry is shown and the state line's documented condition field, which names the indication-table condition the decoded pins match, reads load power not confirmed, naming no failed part. Once that entry is shown no further attempt is made: load power stays released and the machine stays in that state until the power key leaves it. A retry that confirms ends in ready. The test steps simulated time and asserts the retry interval and the time to the fault within a tolerance the leaf's test states with its reason. Out of scope: the choice of a tighter figure for either time, which the load-power decision owns, and leaving these states by the power key, which the key leaf verifies.
void test_the_report_comes_after_10_minutes_from_the_first_release_and_ends_the_retries(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    const uint32_t first_release = run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    const uint32_t reported = run_until(SWITCH_ON_NOT_CONFIRMED, 700000u);

    TEST_ASSERT_TRUE(reported - first_release >= SWITCH_ON_NOT_CONFIRMED_AFTER_MS);
    TEST_ASSERT_TRUE(reported - first_release <=
                     SWITCH_ON_NOT_CONFIRMED_AFTER_MS + CONTROL_STEP_INTERVAL_MS);
    /* An attempt about every 30 s and a half through the ten minutes. */
    TEST_ASSERT_TRUE(supply.attempts >= 19u && supply.attempts <= 20u);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.attempts_with_a_load_on);
    TEST_ASSERT_EQUAL_UINT32(4u * supply.attempts, supply.pulse_count);

    const indication_entry_t *const entry =
        &table.entries[INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED];
    const indication_sound_t *const sound = &table.sounds[entry->sound];
    TEST_ASSERT_EQUAL_INT(INDICATION_SOUND_NEEDS_YOU, entry->sound);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED, machine.render.condition);

    /* The needs-you pattern on the buzzer, sampled in the middle of each beep and
     * of each gap, played once; and the entry's keys on its rhythm. */
    const uint32_t period = sound->on_ms + sound->off_ms;
    bool lit = false;
    bool dark = false;
    uint32_t t = 0u;
    for (uint32_t beep = 0u; beep <= sound->beeps; beep++) {
        run_ms(beep * period + sound->on_ms / 2u - t);
        t = beep * period + sound->on_ms / 2u;
        TEST_ASSERT_EQUAL(beep < sound->beeps, hw_sim_buzzer());
        run_ms(sound->on_ms);
        t += sound->on_ms;
        TEST_ASSERT_FALSE(hw_sim_buzzer());
    }
    for (uint32_t i = 0u; i < 2u * (table.rhythms[entry->rhythm].on_ms + table.rhythms[entry->rhythm].off_ms); i++) {
        lit = lit || hw_sim_indicators() == entry->keys;
        dark = dark || hw_sim_indicators() == 0u;
        run_ms(1u);
    }
    TEST_ASSERT_TRUE(lit && dark);

    /* Nothing more is attempted, however long it is left. */
    const uint32_t rises = hw_sim_proof_of_life_rises();
    const uint32_t pulses = supply.pulse_count;
    for (int i = 0; i < 120; i++) {
        run_ms(1000u);
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_NOT_CONFIRMED, machine.state);
        TEST_ASSERT_FALSE(hw_sim_proof_of_life());
        TEST_ASSERT_FALSE(any_load_driven());
        TEST_ASSERT_FALSE(contact_closed());
    }
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(pulses, supply.pulse_count);
}

/// SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C2: Where no heater draws on confirmation, load power is released by stopping the proof of life so that the contact's coil cools, the checking or retrying entry is shown, and about every 30 s the whole switch-on sequence runs again: the weld check with the contact open, the all-off check after closing, then confirmation. The retry interval runs from each release, and the 10 minutes run from the first release for want of a draw after the press. After about 10 minutes without confirmation the load power not confirmed entry is shown and the state line's documented condition field, which names the indication-table condition the decoded pins match, reads load power not confirmed, naming no failed part. Once that entry is shown no further attempt is made: load power stays released and the machine stays in that state until the power key leaves it. A retry that confirms ends in ready. The test steps simulated time and asserts the retry interval and the time to the fault within a tolerance the leaf's test states with its reason. Out of scope: the choice of a tighter figure for either time, which the load-power decision owns, and leaving these states by the power key, which the key leaf verifies.
void test_a_retry_that_confirms_ends_in_ready_and_a_fresh_press_restarts_the_ten_minutes(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    run_ms(10000u);
    supply.heater_ma[0] = 4360;
    const uint32_t before = supply.pulse_count;
    run_until(SWITCH_ON_READY, 40000u);
    /* The retry's weld pulse came first, with the contact open. */
    TEST_ASSERT_FALSE(supply.pulses[before].contact_commanded);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[before].channel);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_READY, machine.render.condition);
    TEST_ASSERT_TRUE(contact_closed());

    /* A second unconfirmed run after a reset and press counts its ten minutes from
     * its own first release, not from an earlier one's. */
    come_up();
    supply.heater_ma[0] = 0;
    run_ms(100u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(60u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    const uint32_t release = run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    const uint32_t reported = run_until(SWITCH_ON_NOT_CONFIRMED, 700000u);
    TEST_ASSERT_TRUE(reported - release >= SWITCH_ON_NOT_CONFIRMED_AFTER_MS);
    TEST_ASSERT_TRUE(reported - release <= SWITCH_ON_NOT_CONFIRMED_AFTER_MS + CONTROL_STEP_INTERVAL_MS);
}

/// SOL-SIMULATED-MACHINE-RETRIES-UNCONFIRMED-LOAD-POWER-AND-REPORTS-IT.C1: On the first attempt and on every retry, proof-of-life edges begin only while every load output (both heaters, the pump and the valve) is commanded off. Once load power is confirmed it is kept available while the machine is switched on: over a duration the test states, long enough to span several of the retry intervals that would have run had load power been released, in ready no gap between proof-of-life edges exceeds 12 ms and the contact never opens, so load power is not switched for each use. Out of scope: running loads in service, which later increments deliver, and removal of load power by a fault or the power key, which the sibling leaves verify.
void test_confirmed_load_power_is_kept_across_several_retry_intervals(void)
{
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    const uint32_t rises = hw_sim_proof_of_life_rises();
    const uint32_t passes = supply.passes;
    const uint32_t pulses = supply.pulse_count;
    const uint32_t attempts = supply.attempts;
    uint32_t longest_gap_ms = 0u;
    uint32_t last_rise_ms = supply.now_ms;
    uint32_t seen = rises;

    for (uint32_t i = 0u; i < 4u * SWITCH_ON_RETRY_INTERVAL_MS; i++) {
        run_ms(1u);
        if (hw_sim_proof_of_life_rises() != seen) {
            seen = hw_sim_proof_of_life_rises();
            if (supply.now_ms - last_rise_ms > longest_gap_ms) {
                longest_gap_ms = supply.now_ms - last_rise_ms;
            }
            last_rise_ms = supply.now_ms;
        }
        TEST_ASSERT_TRUE(contact_closed());
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    }
    TEST_ASSERT_TRUE(longest_gap_ms <= 12u);
    TEST_ASSERT_EQUAL_UINT32(supply.passes - passes, hw_sim_proof_of_life_rises() - rises);
    TEST_ASSERT_EQUAL_UINT32(pulses, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(attempts, supply.attempts);
    TEST_ASSERT_FALSE(any_load_driven());
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C3: one rising edge per completed pass of the machine step and at least one every 12 ms, the output raised at the end of one pass and lowered at the start of the next
void test_each_pass_under_load_power_raises_the_proof_of_life_once(void)
{
    press_power();
    while (supply.rises == 0u) {
        run_ms(1u);
    }
    const uint32_t rises = hw_sim_proof_of_life_rises();
    const uint32_t passes = supply.passes;
    run_ms(3000u);
    TEST_ASSERT_EQUAL_UINT32(supply.passes - passes, hw_sim_proof_of_life_rises() - rises);
    TEST_ASSERT_TRUE(supply.passes - passes >= 300u);
    TEST_ASSERT_TRUE(supply.longest_gap_ms <= CONTROL_STEP_INTERVAL_MS);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life());
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C3: The firmware commands load power only by producing those edges from completed control steps; no timer or interrupt toggles the output
void test_no_edge_is_produced_without_a_pass(void)
{
    press_power();
    run_ms(2000u);
    const uint32_t rises = hw_sim_proof_of_life_rises();
    for (int i = 0; i < 200; i++) {
        hw_sim_advance_millis(1u);
        hw_sim_zero_cross();
    }
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: The checking entry of the indication table is shown while the sequence runs
void test_checking_is_shown_from_the_table_while_the_sequence_runs(void)
{
    const indication_entry_t *const entry =
        &table.entries[INDICATION_CONDITION_CHECKING_OR_RETRYING];
    bool lit = false;
    bool dark = false;

    press_power();
    while (machine.state != SWITCH_ON_READY) {
        TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CHECKING_OR_RETRYING, machine.render.condition);
        TEST_ASSERT_TRUE(hw_sim_indicators() == entry->keys || hw_sim_indicators() == 0u);
        lit = lit || hw_sim_indicators() != 0u;
        dark = dark || hw_sim_indicators() == 0u;
        TEST_ASSERT_FALSE(hw_sim_buzzer());
        run_ms(1u);
    }
    TEST_ASSERT_TRUE(lit);
    TEST_ASSERT_TRUE(dark);
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A confirmed run ends with the ready entry shown on the indicator and buzzer pins, with every load off
void test_ready_is_shown_from_the_table_and_sounds_once(void)
{
    press_power();
    while (machine.state != SWITCH_ON_READY) {
        run_ms(1u);
    }
    const indication_sound_t *const sound = &table.sounds[INDICATION_SOUND_READY];
    TEST_ASSERT_TRUE(hw_sim_buzzer());
    run_ms(sound->on_ms + 20u);
    TEST_ASSERT_FALSE(hw_sim_buzzer());
    for (int i = 0; i < 500; i++) {
        run_ms(10u);
        TEST_ASSERT_EQUAL_UINT32(PWR_BIT, hw_sim_indicators());
        TEST_ASSERT_FALSE(hw_sim_buzzer());
        TEST_ASSERT_FALSE(any_load_driven());
    }
    TEST_ASSERT_TRUE(contact_closed());
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: the checking entry of the indication table is shown: the keys, rhythm and sound are whatever the table's entry declares
void test_the_renderer_follows_a_repeating_sound_and_a_rhythm_from_the_table(void)
{
    indication_render_t render;
    bool active[INDICATION_CONDITION_COUNT] = { false };
    const indication_entry_t *const entry = &table.entries[INDICATION_CONDITION_CONTACT_WELDED];
    const indication_rhythm_t *const rhythm = &table.rhythms[entry->rhythm];
    const indication_sound_t *const sound = &table.sounds[entry->sound];

    indication_render_init(&render);
    active[INDICATION_CONDITION_CONTACT_WELDED] = true;
    for (uint32_t t = 0u; t < 2000u; t++) {
        indication_render_step(&render, &table, active, 5000u + t);
        const bool on = t % (rhythm->on_ms + rhythm->off_ms) < rhythm->on_ms;
        TEST_ASSERT_EQUAL_UINT32(on ? entry->keys : 0u, hw_sim_indicators());
        TEST_ASSERT_EQUAL(t % (sound->on_ms + sound->off_ms) < sound->on_ms, hw_sim_buzzer());
    }
    active[INDICATION_CONDITION_CONTACT_WELDED] = false;
    indication_render_step(&render, &table, active, 7000u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    TEST_ASSERT_FALSE(hw_sim_buzzer());
}

/* The panel shows `condition`'s entry of `shown`, `t` ms after it took it. */
static void assert_panel_shows(const indication_table_t *shown, indication_condition_t condition,
                               uint32_t t, const char *message)
{
    const indication_entry_t *const entry = &shown->entries[condition];
    const indication_rhythm_t *const rhythm = &shown->rhythms[entry->rhythm];
    const uint32_t period = rhythm->on_ms + rhythm->off_ms;
    const bool on = rhythm->off_ms == 0u || t % period < rhythm->on_ms;
    bool sounding = false;

    if (entry->sounds) {
        const indication_sound_t *const sound = &shown->sounds[entry->sound];
        const uint32_t beat = sound->on_ms + sound->off_ms;
        sounding = (sound->repeat == INDICATION_REPEAT_REPEATING || t / beat < sound->beeps) &&
                   t % beat < sound->on_ms;
    }
    TEST_ASSERT_EQUAL_UINT32_MESSAGE(on ? entry->keys : 0u, hw_sim_indicators(), message);
    TEST_ASSERT_EQUAL_MESSAGE(sounding, hw_sim_buzzer(), message);
}

/// SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C2: The highest-ranked active condition owns the panel, and a changed table entry changes what is shown with no code change
void test_the_highest_ranked_active_condition_alone_reaches_the_keys_and_buzzer(void)
{
    static const struct {
        indication_condition_t owner;
        indication_condition_t other;
    } pairs[] = {
        /* Keys PWR and PRG with the fault sound, never PWR, MAN and PRG. */
        { INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF, INDICATION_CONDITION_CHECKS_CANNOT_RUN },
        { INDICATION_CONDITION_CHECKS_CANNOT_RUN, INDICATION_CONDITION_READY },
        { INDICATION_CONDITION_CONTACT_WELDED, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF },
        { INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED, INDICATION_CONDITION_READY },
        { INDICATION_CONDITION_READY, INDICATION_CONDITION_CHECKING_OR_RETRYING },
    };

    for (size_t pair = 0u; pair < sizeof(pairs) / sizeof(pairs[0]); pair++) {
        bool active[INDICATION_CONDITION_COUNT] = { false };
        indication_render_t render;
        char message[32];

        (void)snprintf(message, sizeof(message), "pair %u", (unsigned)pair);
        indication_render_init(&render);
        active[pairs[pair].owner] = true;
        active[pairs[pair].other] = true;
        for (uint32_t t = 0u; t < 4000u; t++) {
            indication_render_step(&render, &table, active, 100u + t);
            assert_panel_shows(&table, pairs[pair].owner, t, message);
        }
    }
}

/* `lower` alone for `shown_ms`, then `higher` as well: `higher` takes the panel
 * from the start of its own rhythm and sound. */
static void assert_arrival_takes_over(const indication_table_t *shown,
                                      indication_condition_t lower,
                                      indication_condition_t higher, uint32_t shown_ms)
{
    bool active[INDICATION_CONDITION_COUNT] = { false };
    indication_render_t render;
    char message[48];

    (void)snprintf(message, sizeof(message), "%u over %u after %u ms", (unsigned)higher,
                   (unsigned)lower, (unsigned)shown_ms);
    indication_render_init(&render);
    active[lower] = true;
    for (uint32_t t = 0u; t < shown_ms; t++) {
        indication_render_step(&render, shown, active, 100u + t);
        assert_panel_shows(shown, lower, t, message);
    }
    active[higher] = true;
    for (uint32_t t = 0u; t < 4000u; t++) {
        indication_render_step(&render, shown, active, 100u + shown_ms + t);
        assert_panel_shows(shown, higher, t, message);
    }
}

/// SOL-SIMULATED-MACHINE-SHOWS-EVERY-SWITCH-ON-OUTCOME-FROM-THE-TABLE-AT-REAL-TIME-PACE.C2: The highest-ranked active condition owns the panel, and a changed table entry changes what is shown with no code change
void test_a_higher_ranked_condition_arriving_takes_over_whatever_its_place_in_the_list(void)
{
    /* Part-way through the lower one's once-only sound, and well after it. */
    assert_arrival_takes_over(&table, INDICATION_CONDITION_READY,
                              INDICATION_CONDITION_CHECKS_CANNOT_RUN, 100u);
    assert_arrival_takes_over(&table, INDICATION_CONDITION_READY,
                              INDICATION_CONDITION_CHECKS_CANNOT_RUN, 3000u);
    assert_arrival_takes_over(&table, INDICATION_CONDITION_CHECKS_CANNOT_RUN,
                              INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF, 5000u);

    /* The shipped ranks rise with the enumeration, so a table that ranks the
     * first listed condition highest tells rank from list order. */
    indication_table_t reranked = table;
    reranked.entries[INDICATION_CONDITION_READY].rank = 1000u;
    assert_arrival_takes_over(&reranked, INDICATION_CONDITION_CONTACT_WELDED,
                              INDICATION_CONDITION_READY, 3000u);
}

static void tap_power(void)
{
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(60u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    run_ms(100u);
}

/* Whether the buzzer sounded at any millisecond of the next `millis`, and
 * whether the keys followed the welded entry's rhythm throughout. */
static bool sounded_while_following_the_rhythm(uint32_t millis, bool *rhythm_held)
{
    const indication_entry_t *const entry = &table.entries[INDICATION_CONDITION_CONTACT_WELDED];
    const indication_rhythm_t *const rhythm = &table.rhythms[entry->rhythm];
    bool sounded = false;

    *rhythm_held = true;
    for (uint32_t i = 0u; i < millis; i++) {
        run_ms(1u);
        /* What is driven is what the pass last run decided. */
        const uint32_t elapsed = machine.last_step_millis - machine.render.since_millis;
        const bool on = elapsed % (rhythm->on_ms + rhythm->off_ms) < rhythm->on_ms;
        *rhythm_held = *rhythm_held && hw_sim_indicators() == (on ? entry->keys : 0u);
        sounded = sounded || hw_sim_buzzer();
    }
    return sounded;
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
void test_a_welded_contact_is_found_before_load_power_and_shown_as_disconnect(void)
{
    const indication_entry_t *const entry = &table.entries[INDICATION_CONDITION_CONTACT_WELDED];
    const indication_sound_t *const sound = &table.sounds[entry->sound];
    bool rhythm_held = false;

    supply.welded = true;
    press_power();
    run_ms(2000u);
    /* One pulse, the coffee heater's, with the contact never commanded. */
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[0].channel);
    TEST_ASSERT_FALSE(supply.pulses[0].contact_commanded);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    assert_released(SWITCH_ON_WELDED, INDICATION_CONDITION_CONTACT_WELDED);
    /* The entry the table declares for it: every one of the five keys, a repeating sound. */
    TEST_ASSERT_EQUAL_UINT32(5u, keys_in(entry->keys));
    TEST_ASSERT_EQUAL_INT(INDICATION_SOUND_DISCONNECT, entry->sound);
    TEST_ASSERT_EQUAL_INT(INDICATION_REPEAT_REPEATING, sound->repeat);
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(3000u, &rhythm_held));
    TEST_ASSERT_TRUE(rhythm_held);
    /* Latched: nothing more runs, however long it stands. */
    run_ms(60000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(1000u, &rhythm_held));
    TEST_ASSERT_TRUE(rhythm_held);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
void test_a_weld_is_found_by_the_steam_heater_when_the_coffee_casting_may_not_be_pulsed(void)
{
    supply.welded = true;
    castings(120000, 20000);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[0].channel);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    assert_released(SWITCH_ON_WELDED, INDICATION_CONDITION_CONTACT_WELDED);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
void test_the_next_press_after_the_weld_is_gone_runs_through_to_ready(void)
{
    supply.welded = true;
    press_power();
    run_ms(2000u);
    assert_released(SWITCH_ON_WELDED, INDICATION_CONDITION_CONTACT_WELDED);

    supply.welded = false;
    come_up();
    press_power();
    run_ms(3000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life_rises() > 0u);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_READY, machine.render.condition);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
void test_the_welded_latch_stays_until_a_controller_reset_and_the_press_after_it_runs_to_ready(void)
{
    supply.welded = true;
    press_power();
    run_ms(2000u);
    assert_released(SWITCH_ON_WELDED, INDICATION_CONDITION_CONTACT_WELDED);

    /* The weld cleared, but the latch lives in the controller: a press leaves it. */
    supply.welded = false;
    press_power();
    run_ms(3000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);

    /* A controller reset ends it, and the next press finds no weld. */
    hw_sim_restart();
    hw_sim_on_cycles_read(answer_reading);
    castings(20000, 20000);
    start_supply(50.0);
    come_up();
    run_ms(2000u);
    assert_standby();
    press_power();
    run_ms(3000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life_rises() > 0u);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_READY, machine.render.condition);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
void test_a_weld_appearing_in_the_retry_wait_is_found_by_the_retry_and_latched(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    run_ms(10000u);
    const uint32_t rises = hw_sim_proof_of_life_rises();
    const uint32_t before = supply.pulse_count;

    /* The weld appears during the wait; the heater draws as it does when it is pulsed. */
    supply.heater_ma[0] = 4360;
    supply.welded = true;
    run_until(SWITCH_ON_WELDED, 40000u);
    assert_released(SWITCH_ON_WELDED, INDICATION_CONDITION_CONTACT_WELDED);
    /* The retry ran the weld pulse with the contact open, and nothing beyond it. */
    TEST_ASSERT_EQUAL_UINT32(before + 1u, supply.pulse_count);
    TEST_ASSERT_FALSE(supply.pulses[before].contact_commanded);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[before].channel);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(any_load_driven());

    /* Past the retry interval and the ten minutes: no further attempt, no report. */
    run_ms(SWITCH_ON_NOT_CONFIRMED_AFTER_MS + 60000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_UINT32(before + 1u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
void test_a_power_press_silences_the_buzzer_and_nothing_else_and_the_service_key_does_nothing(void)
{
    bool rhythm_held = false;

    supply.welded = true;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(1500u, &rhythm_held));

    /* The service key first: the sound and the state are as they were. */
    hw_sim_set_key((uint32_t)INDICATION_KEY_PRG, true);
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(1500u, &rhythm_held));
    TEST_ASSERT_TRUE(rhythm_held);
    hw_sim_set_key((uint32_t)INDICATION_KEY_PRG, false);
    run_ms(100u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(1500u, &rhythm_held));

    tap_power();
    TEST_ASSERT_FALSE(sounded_while_following_the_rhythm(5000u, &rhythm_held));
    TEST_ASSERT_TRUE(rhythm_held);
    TEST_ASSERT_FALSE(hw_sim_buzzer());
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);

    /* A further press does not bring the sound back, nor does time. */
    tap_power();
    tap_power();
    TEST_ASSERT_FALSE(sounded_while_following_the_rhythm(5000u, &rhythm_held));
    TEST_ASSERT_TRUE(rhythm_held);
    run_ms(120000u);
    TEST_ASSERT_FALSE(sounded_while_following_the_rhythm(2000u, &rhythm_held));
    TEST_ASSERT_TRUE(rhythm_held);

    /* The press leaves no way out of the state, even with the weld gone. */
    supply.welded = false;
    tap_power();
    run_ms(60000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(any_load_driven());
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
void test_the_press_that_found_the_weld_does_not_silence_it(void)
{
    bool rhythm_held = false;

    supply.welded = true;
    run_ms(100u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(3000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(1500u, &rhythm_held));
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    run_ms(200u);
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(1500u, &rhythm_held));
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
void test_a_reset_drops_to_standby_and_the_next_press_finds_the_weld_again(void)
{
    bool rhythm_held = false;

    supply.welded = true;
    press_power();
    run_ms(2000u);
    tap_power();
    TEST_ASSERT_FALSE(sounded_while_following_the_rhythm(2000u, &rhythm_held));
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);

    come_up();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    TEST_ASSERT_FALSE(hw_sim_buzzer());
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);

    tap_power();
    run_ms(2000u);
    /* The check ran again, with the contact still never commanded, and the
     * disconnect sounds afresh. */
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_UINT32(2u, supply.pulse_count);
    TEST_ASSERT_FALSE(supply.pulses[1].contact_commanded);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[1].channel);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_TRUE(sounded_while_following_the_rhythm(3000u, &rhythm_held));
    TEST_ASSERT_TRUE(rhythm_held);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C2: While the contact welded entry is shown, a press of the power key silences the buzzer and leaves the lit keys and their rhythm as they were; the sound stays silent on a further press and does not resume while the welded condition remains, and a press of the service key does nothing. A controller reset without removal of mains drops the machine to standby with load power removed (no proof-of-life edges) and every load off, and the next press of the power key runs the weld check first and finds the weld again. Removing mains in the simulator with the runner's mains off command clears the indication and darkens the panel, and the controller then starts cold on mains on. Out of scope: acknowledgement of other faults, which the key leaf and the heater-fault increment deliver.
void test_the_renderers_silence_lasts_until_the_condition_changes(void)
{
    indication_render_t render;
    bool active[INDICATION_CONDITION_COUNT] = { false };
    const indication_entry_t *const entry = &table.entries[INDICATION_CONDITION_CONTACT_WELDED];
    const indication_rhythm_t *const rhythm = &table.rhythms[entry->rhythm];
    const indication_sound_t *const sound = &table.sounds[entry->sound];

    indication_render_silence(NULL);
    indication_render_init(&render);
    active[INDICATION_CONDITION_CONTACT_WELDED] = true;
    for (uint32_t t = 0u; t < 1000u; t++) {
        indication_render_step(&render, &table, active, 5000u + t);
    }
    indication_render_silence(&render);
    for (uint32_t t = 1000u; t < 4000u; t++) {
        indication_render_step(&render, &table, active, 5000u + t);
        const bool on = t % (rhythm->on_ms + rhythm->off_ms) < rhythm->on_ms;
        TEST_ASSERT_EQUAL_UINT32(on ? entry->keys : 0u, hw_sim_indicators());
        TEST_ASSERT_FALSE(hw_sim_buzzer());
    }
    /* Another condition, then the welded one again: its sound is its own. */
    active[INDICATION_CONDITION_CONTACT_WELDED] = false;
    indication_render_step(&render, &table, active, 9000u);
    active[INDICATION_CONDITION_CONTACT_WELDED] = true;
    bool sounded = false;
    for (uint32_t t = 0u; t < sound->on_ms + sound->off_ms; t++) {
        indication_render_step(&render, &table, active, 9100u + t);
        sounded = sounded || hw_sim_buzzer();
    }
    TEST_ASSERT_TRUE(sounded);
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_heater_not_pulsed_open_that_draws_on_confirmation_ends_in_checks_cannot_run(void)
{
    const indication_entry_t *const entry = &table.entries[INDICATION_CONDITION_CHECKS_CANNOT_RUN];

    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    supply.heater_ma[0] = 0;
    press_power();
    run_ms(600u);
    castings(20000, 20000);
    run_ms(1500u);

    /* The coffee heater was pulsed open and then to confirm; neither drew. The steam
     * heater, never pulsed open, was pulsed last and drew: its draw does not confirm. */
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[0].channel);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[1].channel);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[2].channel);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
    TEST_ASSERT_EQUAL_UINT32(entry->keys, hw_sim_indicators() | entry->keys);

    /* Not retried: nothing more is pulsed or commanded however long it is left. */
    run_ms(SWITCH_ON_RETRY_INTERVAL_MS * 3u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_heater_pulsed_open_that_draws_on_confirmation_confirms_whatever_the_other_does(void)
{
    /* The coffee heater drew when pulsed to confirm, so the unchecked steam heater is
     * not pulsed at all and load power is confirmed, whether or not that heater would
     * draw if it were. */
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(3u, supply.pulse_count);
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_the_unchecked_pass_pulses_no_heater_that_may_not_be_pulsed(void)
{
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    supply.heater_ma[0] = 0;
    press_power();
    run_ms(2000u);
    /* The steam casting stays not established: it is never pulsed, so nothing it would
     * draw is seen and no heater drew. */
    for (uint32_t i = 0u; i < supply.pulse_count; i++) {
        TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[i].channel);
    }
    assert_released(SWITCH_ON_RETRY_WAIT, INDICATION_CONDITION_CHECKING_OR_RETRYING);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-WELDED-LOAD-POWER-CONTACT-AND-LATCHES-IT.C1: With the runner's inject command for load power contact welded, given from outside the firmware, the plant's contact stays closed whatever the proof-of-life output does. At switch-on a heater pulsed with the contact commanded open shows a rise of at least 1.0 A on the aggregate mains current; the firmware then runs no load beyond that pulse, never produces proof-of-life edges, and shows the contact welded entry, observed on the pins as that condition's entry in the indication table declares. After mains is removed and restored in the simulator by the runner's mains off and mains on text commands, given from outside the firmware and not reachable over the controller's protocol, with the injection standing across both, the next press of the power key finds the weld again while the injection stands. Once the runner's clear command for load power contact welded is given, the contact follows the proof-of-life output again; the welded indication stays until mains is removed and restored or the controller resets, and the next press of the power key after either finds no weld and runs the sequence through to confirmation. The check runs again on every retry: with the injection given during the wait after an unconfirmed attempt, the retry's weld check finds the weld, holds every load off, produces no proof-of-life edges and shows the contact welded entry, latched as above, instead of retrying again or reporting load power not confirmed. Out of scope: a weld that appears after the check has passed, which the chain's independent element bounds until the next switch-on, and detection in service, which the heater-fault increment owns.
void test_a_weld_found_by_one_heater_wins_over_a_heater_not_established_that_would_also_draw(void)
{
    /* The coffee casting is not established, so that heater is not pulsed open and is
     * left for the unchecked pass; the steam heater is pulsed open and shows the weld.
     * Both would draw if pulsed. The weld is the outcome, not checks-cannot-run. */
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_VALID, 20000);
    supply.welded = true;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[0].channel);
    TEST_ASSERT_FALSE(supply.pulses[0].contact_commanded);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    assert_released(SWITCH_ON_WELDED, INDICATION_CONDITION_CONTACT_WELDED);
    run_ms(SWITCH_ON_NOT_CONFIRMED_AFTER_MS + 60000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_an_unchecked_heater_drawing_on_a_retry_ends_in_checks_cannot_run_and_is_not_retried_again(void)
{
    /* First attempt: the steam casting is not established and the coffee heater does not
     * draw, so nothing draws and the attempt is unconfirmed. */
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    supply.heater_ma[0] = 0;
    press_power();
    run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    const uint32_t before = supply.pulse_count;

    /* The retry's weld check runs with the steam casting still withheld; it is then
     * established, so only the steam heater, never pulsed open, draws on confirmation. */
    run_ms(SWITCH_ON_RETRY_INTERVAL_MS - 200u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_RETRY_WAIT, machine.state);
    run_ms(800u);
    castings(20000, 20000);
    run_ms(2000u);

    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
    TEST_ASSERT_EQUAL_UINT32(before + 3u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulses[before + 2u].channel);
    run_ms(SWITCH_ON_RETRY_INTERVAL_MS * 3u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
    TEST_ASSERT_EQUAL_UINT32(before + 3u, supply.pulse_count);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_reading_in_doubt_after_load_power_is_commanded_releases_it_and_is_not_retried(void)
{
    const switch_on_state_t states[] = { SWITCH_ON_CLOSED_ALL_OFF, SWITCH_ON_CONFIRM_PULSE,
                                       SWITCH_ON_CONFIRMED_ALL_OFF };

    for (size_t i = 0u; i < 3u; i++) {
        setUp();
        press_power();
        run_until(states[i], 2000u);
        TEST_ASSERT_TRUE(hw_sim_proof_of_life());
        supply.reading_status = HW_READING_FAILED;
        run_ms(1500u);
        assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
        run_ms(SWITCH_ON_RETRY_INTERVAL_MS + 5000u);
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
        TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    }
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C4: A mains current reading that is not valid while load power is kept releases it and raises the checks-cannot-run condition
void test_a_reading_failed_once_the_machine_is_ready_is_not_doubt(void)
{
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    /* A reading the seam reports failed: a converter fault, a stuck or doubtful
     * window or one out of range. It ends ready within one window, and the
     * machine is not left watching the last good reading. */
    supply.reading_status = HW_READING_FAILED;
    run_ms(100u);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_refused_load_output_ends_the_checks_before_anything_is_pulsed_or_commanded(void)
{
    hw_sim_set_output_channel_refused(ACTUATION_CHANNEL_PUMP, true);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulse_count);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_a_refused_all_off_after_a_confirming_draw_releases_load_power(void)
{
    press_power();
    run_until(SWITCH_ON_CONFIRM_PULSE, 2000u);
    hw_sim_set_output_channel_refused(ACTUATION_CHANNEL_BREW_HEATER, true);
    run_ms(1500u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
}

/// SOL-SIMULATED-MACHINE-HOLDS-LOAD-POWER-OFF-WHEN-THE-SWITCH-ON-CHECKS-CANNOT-RUN.C1: Each heater that may be pulsed is briefly commanded with load power commanded open, and any rise of 1.0 A or more holds every load off. Where no heater can be pulsed, or a command to a load output is refused, or the mains current reading is absent or in doubt, doubt meaning that the reading is stuck, out of its range, or the zero-crossing reference is lost, a reading being stuck when every raw current sample in its reading window is equal and out of its range when any sample sits at the converter's code limit, so that its input is clipped, while the stored-gain RMS reading's behaviour is unchanged, and doubt counting throughout the switch-on sequence, from its first reading, the contact-open weld check, through the post-close reading and confirmation, and not once the machine is ready, load power is not kept available: it is not commanded, or it is released where the doubt appears after it was commanded, and no heater runs beyond the brief commands of the check. The check counts as passed only once a heater pulsed with the contact open later draws on confirmation; where none does while a heater not so pulsed draws, load power is released and the outcome is that the switch-on checks cannot run; where no heater draws at all, the outcome is load power not confirmed. The checks-cannot-run outcome is not retried: only the no-heater-draws outcome retries. The check runs again at every switch-on and on every retry. Out of scope: the welded outcome itself, which the weld leaf delivers, and the general stuck-sensor mechanism, which the sensor-faults increment owns.
void test_the_checks_run_again_at_every_switch_on_and_on_every_retry(void)
{
    supply.reading_status = HW_READING_FAILED;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);

    /* Another switch-on with the reading back runs the whole sequence to ready. */
    supply.reading_status = HW_READING_VALID;
    come_up();
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);

    /* A retry runs it again too: doubt that appears only then ends the retries. */
    setUp();
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    supply.reading_status = HW_READING_FAILED;
    run_ms(SWITCH_ON_RETRY_INTERVAL_MS + 3000u);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/* A power press from the state the machine is in: back to standby, which is
 * held with the key still down. The key is left released. */
static void press_back_to_standby(void)
{
    run_ms(100u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_until(SWITCH_ON_STANDBY, 60u);
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    const uint32_t rises = hw_sim_proof_of_life_rises();
    const uint32_t pulses = supply.pulse_count;
    run_ms(1000u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    /* Far longer than a retry interval. */
    run_ms(2u * SWITCH_ON_RETRY_INTERVAL_MS);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(pulses, supply.pulse_count);
    TEST_ASSERT_FALSE(contact_closed());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    TEST_ASSERT_FALSE(hw_sim_buzzer());
}

/* The next press runs the whole sequence to ready: the weld pulse of each heater
 * with the contact open, then the confirmation. */
static void assert_whole_sequence_runs_again(void)
{
    const uint32_t before = supply.pulse_count;
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    TEST_ASSERT_EQUAL_UINT32(before + 3u, supply.pulse_count);
    TEST_ASSERT_FALSE(supply.pulses[before].contact_commanded);
    TEST_ASSERT_FALSE(supply.pulses[before + 1u].contact_commanded);
    TEST_ASSERT_TRUE(supply.pulses[before + 2u].contact_commanded);
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
void test_the_power_key_returns_every_checking_state_to_standby(void)
{
    static const switch_on_state_t checking[] = {
        SWITCH_ON_OPEN_PULSE_QUIET, SWITCH_ON_OPEN_PULSE, SWITCH_ON_OPEN_ALL_OFF,
        SWITCH_ON_SETTLE, SWITCH_ON_CLOSED_ALL_OFF, SWITCH_ON_CONFIRM_PULSE,
        SWITCH_ON_CONFIRMED_ALL_OFF,
    };

    for (uint32_t i = 0u; i < sizeof checking / sizeof checking[0]; i++) {
        setUp();
        run_ms(100u);
        hw_sim_set_key(HW_PANEL_KEY_POWER, true);
        run_until(SWITCH_ON_OPEN_PULSE_QUIET, 60u);
        hw_sim_set_key(HW_PANEL_KEY_POWER, false);
        run_ms(30u);
        run_until(checking[i], 5000u);
        if (checking[i] == SWITCH_ON_OPEN_PULSE || checking[i] == SWITCH_ON_CONFIRM_PULSE) {
            TEST_ASSERT_TRUE(any_load_driven());
        }
        hw_sim_set_key(HW_PANEL_KEY_POWER, true);
        run_until(SWITCH_ON_STANDBY, 40u);
        TEST_ASSERT_FALSE(any_load_driven());
        TEST_ASSERT_FALSE(hw_sim_proof_of_life());
        const uint32_t rises = hw_sim_proof_of_life_rises();
        hw_sim_set_key(HW_PANEL_KEY_POWER, false);
        run_ms(2000u);
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
        TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
        TEST_ASSERT_FALSE(contact_closed());
        TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
        TEST_ASSERT_FALSE(hw_sim_buzzer());
        assert_whole_sequence_runs_again();
    }
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
void test_the_power_key_returns_ready_to_standby_and_the_next_press_checks_for_a_weld_first(void)
{
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    press_back_to_standby();
    supply.welded = true;
    const uint32_t rises = hw_sim_proof_of_life_rises();
    press_power();
    run_until(SWITCH_ON_WELDED, 5000u);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
void test_the_power_key_in_the_retry_wait_cancels_the_retries_and_restarts_the_ten_minutes(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    run_ms(300000u);
    run_until(SWITCH_ON_RETRY_WAIT, 40000u);
    press_back_to_standby();

    /* Counted from the new run's first release, not the cancelled one's. */
    press_power();
    const uint32_t release = run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    const uint32_t reported = run_until(SWITCH_ON_NOT_CONFIRMED, 700000u);
    TEST_ASSERT_TRUE(reported - release >= SWITCH_ON_NOT_CONFIRMED_AFTER_MS);
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
void test_the_power_key_returns_load_power_not_confirmed_to_standby(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_until(SWITCH_ON_NOT_CONFIRMED, 700000u);
    press_back_to_standby();
    supply.heater_ma[0] = 4360;
    supply.heater_ma[1] = 4890;
    assert_whole_sequence_runs_again();
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
void test_the_power_key_returns_checks_cannot_run_to_standby(void)
{
    supply.reading_status = HW_READING_FAILED;
    press_power();
    run_until(SWITCH_ON_CANNOT_RUN, 5000u);
    press_back_to_standby();
    supply.reading_status = HW_READING_VALID;
    assert_whole_sequence_runs_again();
}

static void to_load_draws(void)
{
    supply.off_load_ma = 200;
    press_power();
    run_until(SWITCH_ON_LOAD_DRAWS, 5000u);
}

static void assert_still_load_draws(void)
{
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF, machine.render.condition);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
}

static void service_key(bool down)
{
    hw_sim_set_key((uint32_t)INDICATION_KEY_PRG, down);
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C2: The power key returns ready, waiting, unconfirmed and cannot-run to standby with load power removed
void test_the_power_key_does_nothing_in_a_load_drawing_and_its_press_is_not_kept(void)
{
    to_load_draws();
    const uint32_t pulses = supply.pulse_count;
    tap_power();
    tap_power();
    assert_still_load_draws();
    /* Held through the acknowledgement, which does not make it the next press. */
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(100u);
    assert_still_load_draws();
    service_key(true);
    run_until(SWITCH_ON_STANDBY, 2100u);
    service_key(false);
    run_ms(1000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(pulses, supply.pulse_count);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    run_ms(100u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    supply.off_load_ma = 0;
    assert_whole_sequence_runs_again();
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
void test_the_service_key_held_two_seconds_acknowledges_a_load_drawing_and_less_does_not(void)
{
    to_load_draws();
    run_ms(5000u);

    /* Short of 2 s, twice over, which does not add up. */
    for (int i = 0; i < 2; i++) {
        service_key(true);
        run_ms(1990u);
        assert_still_load_draws();
        service_key(false);
        run_ms(100u);
        assert_still_load_draws();
    }

    /* Acknowledged with the key still down, within two passes of the 2 s. */
    service_key(true);
    const uint32_t pressed = supply.now_ms;
    const uint32_t acknowledged = run_until(SWITCH_ON_STANDBY, 3000u);
    TEST_ASSERT_TRUE(acknowledged - pressed >= 2000u);
    TEST_ASSERT_TRUE(acknowledged - pressed <= 2000u + 2u * CONTROL_STEP_INTERVAL_MS);
    run_ms(500u);
    service_key(false);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_FALSE(contact_closed());
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    TEST_ASSERT_FALSE(hw_sim_buzzer());
    supply.off_load_ma = 0;
    assert_whole_sequence_runs_again();
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
void test_a_service_key_held_when_the_load_drawing_appears_must_be_released_and_held_again(void)
{
    service_key(true);
    to_load_draws();
    run_ms(10000u);
    assert_still_load_draws();
    /* A release too short to be one is not one. */
    service_key(false);
    run_ms(5u);
    service_key(true);
    run_ms(5000u);
    assert_still_load_draws();
    service_key(false);
    run_ms(100u);
    service_key(true);
    run_until(SWITCH_ON_STANDBY, 2100u);

    /* Still held when the next switch-on finds the draw again, though it was
     * released and held before the last one. */
    press_power();
    run_until(SWITCH_ON_LOAD_DRAWS, 5000u);
    run_ms(10000u);
    assert_still_load_draws();
    service_key(false);
    run_ms(100u);
    service_key(true);
    run_until(SWITCH_ON_STANDBY, 2100u);
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
void test_one_open_sample_as_the_load_drawing_is_shown_is_not_a_release(void)
{
    supply.off_load_ma = 200;
    service_key(true);
    press_power();
    run_until(SWITCH_ON_CLOSED_ALL_OFF, 5000u);
    service_key(false);
    run_until(SWITCH_ON_LOAD_DRAWS, 5000u);
    service_key(true);
    run_ms(5000u);
    assert_still_load_draws();
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
void test_a_service_key_pressed_during_the_checks_counts_only_from_when_the_load_drawing_is_shown(void)
{
    supply.off_load_ma = 200;
    press_power();
    run_ms(100u);
    TEST_ASSERT_TRUE(machine.state != SWITCH_ON_LOAD_DRAWS);
    service_key(true);
    run_until(SWITCH_ON_LOAD_DRAWS, 5000u);
    run_ms(5000u);
    assert_still_load_draws();
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
void test_a_power_press_not_yet_settled_when_the_load_drawing_is_acknowledged_does_not_start_a_run(void)
{
    to_load_draws();
    const uint32_t pulses = supply.pulse_count;
    run_ms(100u);
    service_key(true);
    /* The hold counts from the first pass that sees the key, so 2 s from here
     * the acknowledgement is still a few passes off. */
    run_ms(2000u);
    assert_still_load_draws();
    /* Down less than the 20 ms settle before the acknowledgement completes. */
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_until(SWITCH_ON_STANDBY, 19u);
    supply.off_load_ma = 0;
    run_ms(1000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(pulses, supply.pulse_count);
}

/// SOL-SIMULATED-MACHINE-POWER-AND-SERVICE-KEYS-LEAVE-EACH-SWITCH-ON-OUTCOME.C3: Holding the service key for 2 s acknowledges a load drawing while commanded off and returns the machine to standby
void test_the_service_key_never_acknowledges_a_welded_contact(void)
{
    supply.welded = true;
    press_power();
    run_until(SWITCH_ON_WELDED, 5000u);
    service_key(true);
    run_ms(10000u);
    service_key(false);
    run_ms(100u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
}

/* --- A draw while every load is commanded off, found in service ------------- */

/* Switch on and stop at ready, with load power kept and the baseline taken. */
static void to_ready(void)
{
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life());
}

static void assert_still_ready(void)
{
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_TRUE(contact_closed());
    TEST_ASSERT_FALSE(any_load_driven());
}

/* From a draw starting as a window ends, as it does just after ready: the time
 * to the end of the third window showing it, or of the fourth where the first,
 * holding one half cycle from before the draw, falls short of the trip. */
#define WINDOWS_MS(windows) ((windows) * 80u)

/* Called at the latest time the draw may be found: the release has happened. */
static void assert_found_in_service(void)
{
    TEST_ASSERT_NOT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    run_until(SWITCH_ON_LOAD_DRAWS, 1000u);
    assert_released(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    TEST_ASSERT_FALSE(contact_closed());
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
void test_a_rise_at_or_above_the_trip_is_found_in_service_and_one_below_it_is_not(void)
{
    const int32_t detected[] = { 50, 60 };
    const uint32_t windows[] = { 4u, 3u };
    const int32_t kept[] = { 40, 49 };

    for (size_t i = 0u; i < 2u; i++) {
        setUp();
        to_ready();
        supply.off_load_ma = detected[i];
        run_ms(WINDOWS_MS(windows[i]));
        assert_found_in_service();
    }
    for (size_t i = 0u; i < 2u; i++) {
        setUp();
        to_ready();
        supply.off_load_ma = kept[i];
        run_ms(5000u);
        assert_still_ready();
    }
}

/* The reading the seam answers while ready, taken from a script: one rise in mA
 * over the 55 mA the switch-on saw per window, 0 once the script is spent. */
static struct {
    const int32_t *rises;
    size_t count;
    size_t taken;
    uint32_t edges[32];
} script;

static hw_reading_t answer_scripted(uint32_t cycles)
{
    hw_reading_t reading = { HW_READING_VALID, STANDING_MA, HW_CALIBRATION_NOT_APPLICABLE };

    TEST_ASSERT_EQUAL_UINT32(4u, cycles);
    if (script.taken < 32u) {
        script.edges[script.taken] = hw_zero_cross_count();
    }
    if (script.taken < script.count) {
        reading.value_milli += script.rises[script.taken];
    }
    script.taken++;
    return reading;
}

static void watch_script(const int32_t *rises, size_t count)
{
    script.rises = rises;
    script.count = count;
    script.taken = 0u;
    hw_sim_on_cycles_read(answer_scripted);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
void test_a_draw_is_three_windows_in_a_row_and_two_then_a_clear_one_is_not(void)
{
    static const int32_t broken[] = { 60, 60, 0, 60, 60, 49, 60, 60, 0 };
    static const int32_t three[] = { 60, 60, 60 };

    to_ready();
    watch_script(broken, sizeof broken / sizeof broken[0]);
    run_ms(1000u);
    assert_still_ready();
    TEST_ASSERT_TRUE(script.taken > sizeof broken / sizeof broken[0]);
    /* Consecutive, non-overlapping windows of four whole cycles, each ending on
     * a zero-crossing edge: one every eight edges. */
    for (size_t i = 1u; i < sizeof broken / sizeof broken[0]; i++) {
        TEST_ASSERT_EQUAL_UINT32(8u, script.edges[i] - script.edges[i - 1u]);
    }

    watch_script(three, 3u);
    while (script.taken < 2u) {
        run_ms(1u);
    }
    assert_still_ready();
    while (script.taken < 3u) {
        run_ms(1u);
    }
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_DRAW_SETTLE, machine.state);
    TEST_ASSERT_EQUAL_UINT32(3u, script.taken);
    assert_found_in_service();
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
void test_edges_gone_by_unwatched_are_one_window_not_several(void)
{
    static const int32_t rises[] = { 60, 60, 60 };

    to_ready();
    watch_script(rises, 3u);
    /* Three windows' worth of edges arrive between two passes: only the latest
     * four cycles can be read, once, and one reading is not three. */
    for (uint32_t i = 0u; i < 24u; i++) {
        hw_sim_zero_cross();
    }
    run_ms(1u);
    TEST_ASSERT_EQUAL_UINT32(1u, script.taken);
    assert_still_ready();
    run_ms(70u);
    TEST_ASSERT_EQUAL_UINT32(1u, script.taken);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
void test_windows_counted_before_the_power_key_do_not_carry_into_the_next_switch_on(void)
{
    static const int32_t two[] = { 60, 60 };
    static const int32_t one[] = { 60 };

    to_ready();
    watch_script(two, 2u);
    while (script.taken < 2u) {
        run_ms(1u);
    }
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(60u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    hw_sim_on_cycles_read(answer_reading);
    run_ms(300u);
    to_ready();
    watch_script(one, 1u);
    run_ms(500u);
    assert_still_ready();
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
void test_the_baseline_is_the_switch_ons_after_an_hour_of_keeping_load_power(void)
{
    to_ready();
    /* A drift short of the trip, held for an hour, is not a draw... */
    supply.off_load_ma = 40;
    run_ms(3600000u);
    assert_still_ready();
    /* ...and is not learned: a draw 20 mA above it is still measured against
     * the reading the switch-on took, 60 mA under it. */
    supply.off_load_ma = 60;
    run_ms(WINDOWS_MS(3u));
    assert_found_in_service();
}

/* The aggregate current sampled as the chip samples it: the idle current's
 * sine, and one half cycle of a 4.8 A heater conducting from `heater_from_ms`,
 * its true crossing. The edges the firmware counts lag the true crossings by
 * 1 ms, which is where `supply.next_edge_ms` puts them. */
#define SAMPLE_PERIOD_MS 0.256
#define EDGE_LAG_MS 1.0

static double heater_from_ms;
static uint32_t windows_showing_a_rise;

static hw_reading_t answer_sampled(uint32_t cycles)
{
    static int32_t samples[MAINS_WINDOW_SAMPLES];
    const mains_correction_t drawn = { MAINS_GAIN_UNITY_PPM, 0 };
    const double pi = 3.14159265358979323846;
    const double codes_per_amp = 8388608.0 / 37.5;
    const double window_ms = 2.0 * (double)cycles * supply.half_ms;
    const double end_ms = (double)supply.now_ms;
    size_t count = 0u;

    for (double at = end_ms - window_ms + SAMPLE_PERIOD_MS; at <= end_ms;
         at += SAMPLE_PERIOD_MS) {
        const double wave = sin(pi * (at + EDGE_LAG_MS) / supply.half_ms);
        double amps = 0.055 * sqrt(2.0) * wave;
        if (at >= heater_from_ms && at < heater_from_ms + supply.half_ms) {
            amps += 4.8 * sqrt(2.0) * fabs(sin(pi * (at - heater_from_ms) / supply.half_ms));
        }
        samples[count++] = (int32_t)lround(amps * codes_per_amp);
    }

    hw_reading_t reading = { HW_READING_VALID, 0, HW_CALIBRATION_NOT_APPLICABLE };
    TEST_ASSERT_TRUE(mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, samples, count, &drawn,
                                                &reading.value_milli));
    if (reading.value_milli - machine.open_all_off_milli >= 50) {
        windows_showing_a_rise++;
    }
    return reading;
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C1: A rise of at least a declared trip, no higher than 50 mA, held for three four-cycle windows over the switch-on baseline is a draw, and a single half cycle is not
void test_a_single_half_cycle_across_a_window_edge_with_the_edges_lagging_is_not_a_draw(void)
{
    heater_from_ms = -1000.0;
    windows_showing_a_rise = 0u;
    to_ready();
    TEST_ASSERT_EQUAL_INT32(55, machine.open_all_off_milli);
    hw_sim_on_cycles_read(answer_sampled);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(0u, windows_showing_a_rise);

    /* The next window ends eight edges on; the heater's half cycle starts at
     * the true crossing 1 ms before that edge, so that edge falls 1 ms into it. */
    const uint32_t edge = hw_zero_cross_count();
    while (hw_zero_cross_count() == edge) {
        run_ms(1u);
    }
    const uint32_t since = hw_zero_cross_count() - machine.mark_edges;
    heater_from_ms = (double)supply.last_edge_ms + (8.0 - since) * supply.half_ms - EDGE_LAG_MS;

    run_ms(1000u);
    /* Both windows it reaches show a rise, and the third does not. */
    TEST_ASSERT_EQUAL_UINT32(2u, windows_showing_a_rise);
    assert_still_ready();
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C2: The draw is judged on a mean-removed reading, the one the switch-on checks use, so detection does not depend on calibration
void test_the_channels_calibration_state_at_the_detection_is_kept(void)
{
    to_ready();
    supply.off_load_ma = 60;
    run_ms(WINDOWS_MS(3u));
    assert_found_in_service();
    TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_UNCALIBRATED, machine.draw_calibration);

    setUp();
    TEST_ASSERT_TRUE(mains_calibration_write(MAINS_GAIN_UNITY_PPM, 0, MAINS_GAIN_UNITY_PPM, 0));
    to_ready();
    supply.off_load_ma = 60;
    run_ms(WINDOWS_MS(3u));
    assert_found_in_service();
    TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_CALIBRATED, machine.draw_calibration);

    /* A draw found by the switch-on checks keeps it as well. */
    setUp();
    TEST_ASSERT_TRUE(mains_calibration_write(MAINS_GAIN_UNITY_PPM, 0, MAINS_GAIN_UNITY_PPM, 0));
    supply.off_load_ma = 60;
    press_power();
    run_until(SWITCH_ON_LOAD_DRAWS, 5000u);
    TEST_ASSERT_EQUAL_INT(HW_CALIBRATION_CALIBRATED, machine.draw_calibration);
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C3: Every load fed through load power that draws while commanded off is found in service and raises the existing condition
void test_a_draw_found_in_service_waits_for_the_service_key_and_ignores_the_power_key(void)
{
    to_ready();
    supply.off_load_ma = 2700;
    run_ms(WINDOWS_MS(3u));
    assert_found_in_service();
    TEST_ASSERT_EQUAL_UINT32(table.entries[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF].keys,
                             hw_sim_indicators() |
                                 table.entries[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF].keys);
    const uint32_t rises = hw_sim_proof_of_life_rises();

    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_ms(200u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
    run_ms(60000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());

    hw_sim_set_key((uint32_t)INDICATION_KEY_PRG, true);
    run_ms(2500u);
    hw_sim_set_key((uint32_t)INDICATION_KEY_PRG, false);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
}

/// SOL-SIMULATED-MACHINE-FINDS-A-DRAW-WHILE-COMMANDED-OFF-IN-SERVICE.C4: A mains current reading that is not valid while load power is kept releases it and raises the checks-cannot-run condition
void test_a_reading_not_valid_while_load_power_is_kept_releases_it_without_counting_a_draw(void)
{
    const hw_reading_status_t statuses[] = { HW_READING_ABSENT, HW_READING_FAILED };
    static const int32_t two[] = { 60, 60 };

    for (size_t i = 0u; i < 2u; i++) {
        setUp();
        to_ready();
        supply.reading_status = statuses[i];
        run_ms(100u);
        assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);

        /* With two windows already showing the trip, a reading lost is still
         * the checks that cannot run, not the third window of a draw. */
        setUp();
        to_ready();
        watch_script(two, 2u);
        while (script.taken < 2u) {
            run_ms(1u);
        }
        supply.reading_status = statuses[i];
        hw_sim_on_cycles_read(answer_reading);
        run_ms(100u);
        assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
    }
}

/* --- Release, settle and judgement of a draw found in service --------------- */

/* Three windows that find the draw, then the three judged after release. */
static int32_t judged_rises[6];

static void release_on_script(int32_t first, int32_t second, int32_t third)
{
    const int32_t rises[6] = { 60, 60, 60, first, second, third };

    memcpy(judged_rises, rises, sizeof rises);
    to_ready();
    watch_script(judged_rises, 6u);
    run_until(SWITCH_ON_DRAW_SETTLE, 1000u);
}

/* Ready, then a draw that persists through the release because the contact is
 * welded, run to the point at which it is detected. */
static void release_with_a_welded_contact(void)
{
    to_ready();
    supply.welded = true;
    supply.off_load_ma = 60;
    run_until(SWITCH_ON_DRAW_SETTLE, 1000u);
}

static bool judging(void)
{
    return machine.state == SWITCH_ON_DRAW_SETTLE || machine.state == SWITCH_ON_DRAW_JUDGE;
}

/* Run until the settle and judgement are over, holding every pass of them to the
 * load drawing's entry with load power not commanded and every load off. */
static void run_out_the_judgement(void)
{
    const uint32_t rises = hw_sim_proof_of_life_rises();
    const uint32_t keys = table.entries[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF].keys;
    uint32_t i = 0u;

    while (judging() && i < 2000u) {
        TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF, machine.render.condition);
        TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators() & ~keys);
        TEST_ASSERT_FALSE(any_load_driven());
        TEST_ASSERT_FALSE(hw_sim_proof_of_life());
        run_ms(1u);
        i++;
    }
    TEST_ASSERT_FALSE(judging());
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
}

static void run_until_readings(uint32_t reads)
{
    for (uint32_t i = 0u; i < 1000u && supply.reads < reads; i++) {
        run_ms(1u);
    }
    TEST_ASSERT_EQUAL_UINT32(reads, supply.reads);
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C1: A detected draw stops the proof of life so the contact opens, and it stays open until acknowledged
void test_the_detection_pass_ends_the_edges_and_nothing_commands_load_power_until_acknowledged(void)
{
    to_ready();
    supply.off_load_ma = 60;
    run_until(SWITCH_ON_DRAW_SETTLE, 1000u);
    const uint32_t rises = hw_sim_proof_of_life_rises();
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    run_ms(101u);
    TEST_ASSERT_FALSE(contact_closed());

    /* The draw stopping on its own, and the power key, change nothing. */
    supply.off_load_ma = 0;
    run_until(SWITCH_ON_LOAD_DRAWS, 1000u);
    tap_power();
    run_ms(600000u);
    assert_still_load_draws();
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());

    service_key(true);
    run_until(SWITCH_ON_STANDBY, 2100u);
    service_key(false);
    run_ms(100u);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life_rises() > rises);
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C1: A detected draw stops the proof of life so the contact opens, and it stays open until acknowledged
void test_a_draw_that_clears_unacknowledged_keeps_load_power_off_past_every_retry_for_ten_minutes(void)
{
    to_ready();
    supply.off_load_ma = 60;
    run_until(SWITCH_ON_DRAW_SETTLE, 1000u);
    const uint32_t rises = hw_sim_proof_of_life_rises();
    const uint32_t pulses = supply.pulse_count;
    supply.off_load_ma = 0;
    run_until(SWITCH_ON_LOAD_DRAWS, 1000u);

    /* Ten minutes from the release, past the not-confirmed time and one retry
     * interval more, looked at every second. */
    const uint32_t until = supply.now_ms + SWITCH_ON_NOT_CONFIRMED_AFTER_MS +
                           SWITCH_ON_RETRY_INTERVAL_MS;
    while (supply.now_ms < until) {
        run_ms(1000u);
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);
        TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
        TEST_ASSERT_FALSE(hw_sim_proof_of_life());
        TEST_ASSERT_FALSE(contact_closed());
        TEST_ASSERT_FALSE(any_load_driven());
    }
    TEST_ASSERT_EQUAL_UINT32(pulses, supply.pulse_count);
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C2: Power is removed from every load that depends on load power, not only the one drawing
void test_release_commands_every_load_off_whichever_were_on_and_keeps_them_off(void)
{
    for (uint32_t heater = 0u; heater < 2u; heater++) {
        for (int welded = 0; welded < 2; welded++) {
            setUp();
            to_ready();
            TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)heater, ACTUATION_FULL_SCALE));
            for (int channel = 2; channel < (int)ACTUATION_CHANNEL_COUNT; channel++) {
                TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)channel, 500u));
            }
            supply.welded = welded != 0;
            supply.off_load_ma = 60;
            /* The heater left on above adds its current as a draw. */
            run_until(SWITCH_ON_DRAW_SETTLE, 1000u);
            TEST_ASSERT_FALSE(any_load_driven());
            run_out_the_judgement();
            run_ms(1000u);
            TEST_ASSERT_FALSE(any_load_driven());
        }
    }
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C3: After release three windows decide between the latched draw fault and the welded-or-bypass outcome
void test_all_three_judged_windows_are_read_and_only_three_showing_the_draw_is_welded_or_bypass(void)
{
    const struct {
        int32_t rises[3];
        switch_on_state_t outcome;
    } cases[] = {
        { { 50, 50, 50 }, SWITCH_ON_WELDED_OR_BYPASS },
        { { 4000, 60, 50 }, SWITCH_ON_WELDED_OR_BYPASS },
        { { 49, 60, 60 }, SWITCH_ON_LOAD_DRAWS },
        { { 60, 49, 60 }, SWITCH_ON_LOAD_DRAWS },
        { { 60, 60, 49 }, SWITCH_ON_LOAD_DRAWS },
        { { 60, 0, 0 }, SWITCH_ON_LOAD_DRAWS },
        { { 0, 0, 0 }, SWITCH_ON_LOAD_DRAWS },
    };

    for (size_t i = 0u; i < sizeof cases / sizeof cases[0]; i++) {
        setUp();
        release_on_script(cases[i].rises[0], cases[i].rises[1], cases[i].rises[2]);
        for (uint32_t taken = 4u; taken <= 5u; taken++) {
            while (script.taken < taken) {
                run_ms(1u);
            }
            TEST_ASSERT_EQUAL_INT(SWITCH_ON_DRAW_JUDGE, machine.state);
        }
        run_out_the_judgement();
        TEST_ASSERT_EQUAL_INT(cases[i].outcome, machine.state);
        TEST_ASSERT_EQUAL_UINT32(6u, script.taken);
        /* Consecutive windows of four whole cycles. */
        TEST_ASSERT_EQUAL_UINT32(8u, script.edges[4] - script.edges[3]);
        TEST_ASSERT_EQUAL_UINT32(8u, script.edges[5] - script.edges[4]);
        run_ms(1000u);
        TEST_ASSERT_EQUAL_INT(cases[i].outcome, machine.state);
        TEST_ASSERT_EQUAL_UINT32(6u, script.taken);
    }
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C3: After release three windows decide between the latched draw fault and the welded-or-bypass outcome
void test_the_judged_windows_are_held_to_the_contact_open_reading_not_the_closed_one(void)
{
    /* 30 mA standing once load power is made, short of the trip: a judged rise of
     * 60 mA is over the trip from the contact-open reading and under it from the
     * contact-closed one. */
    supply.off_load_ma = 30;
    release_on_script(60, 60, 60);
    TEST_ASSERT_EQUAL_INT32(55, machine.open_all_off_milli);
    TEST_ASSERT_EQUAL_INT32(85, machine.closed_all_off_milli);
    run_out_the_judgement();
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C3: After release three windows decide between the latched draw fault and the welded-or-bypass outcome
void test_the_judged_windows_start_once_more_than_200_ms_have_passed_since_the_detection(void)
{
    release_on_script(60, 60, 60);
    const uint32_t detected = supply.now_ms;
    const uint32_t judged_from = run_until(SWITCH_ON_DRAW_JUDGE, 1000u);
    TEST_ASSERT_TRUE(judged_from - detected > 200u);
    TEST_ASSERT_TRUE(judged_from - detected <= 200u + CONTROL_STEP_INTERVAL_MS);
    TEST_ASSERT_EQUAL_UINT32(3u, script.taken);
    const uint32_t edges = hw_zero_cross_count();
    while (script.taken < 4u) {
        run_ms(1u);
    }
    TEST_ASSERT_EQUAL_UINT32(8u, script.edges[3] - edges);
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C3: After release three windows decide between the latched draw fault and the welded-or-bypass outcome
void test_welded_or_bypass_is_found_in_service_and_is_left_by_no_key_nor_by_what_happens_after(void)
{
    release_with_a_welded_contact();
    run_out_the_judgement();
    /* A state of its own, not the one a weld found at switch-on leaves. */
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    TEST_ASSERT_NOT_EQUAL(SWITCH_ON_WELDED, machine.state);
    const uint32_t keys = table.entries[INDICATION_CONDITION_CONTACT_WELDED].keys;
    const uint32_t rises = hw_sim_proof_of_life_rises();
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);
    TEST_ASSERT_EQUAL_UINT32(5u, keys_in(keys));
    uint32_t sounded = 0u;
    for (uint32_t i = 0u; i < 1000u; i++) {
        run_ms(1u);
        sounded += hw_sim_buzzer() ? 1u : 0u;
    }
    TEST_ASSERT_TRUE(sounded > 0u);

    service_key(true);
    run_ms(5000u);
    service_key(false);
    run_ms(100u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);

    tap_power();
    run_ms(100u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    uint32_t lit = 0u, dark = 0u;
    for (uint32_t i = 0u; i < 1000u; i++) {
        run_ms(1u);
        TEST_ASSERT_FALSE(hw_sim_buzzer());
        const uint32_t shown = hw_sim_indicators();
        TEST_ASSERT_TRUE(shown == keys || shown == 0u);
        lit += shown == keys ? 1u : 0u;
        dark += shown == 0u ? 1u : 0u;
    }
    TEST_ASSERT_TRUE(lit > 400u && dark > 400u);

    /* The draw stopping, the contact no longer welded, the supply's edges lost
     * and the reading lost. */
    supply.off_load_ma = 0;
    supply.welded = false;
    run_ms(2000u);
    supply.edges_lost = true;
    run_ms(2000u);
    supply.edges_lost = false;
    supply.reading_status = HW_READING_ABSENT;
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(any_load_driven());

    /* A restart does not end it: it is found again at start. */
    come_up();
    run_ms(100u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS_RESTORED, machine.state);
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
void test_a_power_press_not_yet_settled_when_the_judgement_ends_does_not_silence_the_outcome(void)
{
    release_on_script(60, 60, 60);
    while (script.taken < 5u) {
        run_ms(1u);
    }
    run_ms(70u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, true);
    run_until(SWITCH_ON_WELDED_OR_BYPASS, 19u);
    run_ms(100u);
    uint32_t sounded = 0u;
    for (uint32_t i = 0u; i < 1000u; i++) {
        run_ms(1u);
        sounded += hw_sim_buzzer() ? 1u : 0u;
    }
    TEST_ASSERT_TRUE(sounded > 0u);
    hw_sim_set_key(HW_PANEL_KEY_POWER, false);
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
void test_neither_key_does_anything_during_the_settle_or_the_judgement(void)
{
    const switch_on_state_t during[] = { SWITCH_ON_DRAW_SETTLE, SWITCH_ON_DRAW_JUDGE };

    for (size_t i = 0u; i < 2u; i++) {
        /* A power key press leaves the judgement running to its outcome. */
        setUp();
        release_with_a_welded_contact();
        run_until(during[i], 1000u);
        hw_sim_set_key(HW_PANEL_KEY_POWER, true);
        run_ms(40u);
        TEST_ASSERT_EQUAL_INT(during[i], machine.state);
        hw_sim_set_key(HW_PANEL_KEY_POWER, false);
        run_ms(30u);
        run_out_the_judgement();
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);

        /* The service key held for 2 s from here acknowledges nothing, and
         * must be released before it counts. */
        setUp();
        release_on_script(0, 0, 0);
        run_until(during[i], 1000u);
        service_key(true);
        run_ms(2500u);
        assert_still_load_draws();
        service_key(false);
        run_ms(100u);
        service_key(true);
        run_until(SWITCH_ON_STANDBY, 2100u);
        service_key(false);
    }
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
void test_a_reading_lost_in_the_settle_or_in_any_judged_window_leaves_the_load_drawing(void)
{
    const hw_reading_status_t statuses[] = { HW_READING_ABSENT, HW_READING_FAILED };

    for (size_t i = 0u; i < 2u; i++) {
        /* 0: lost in the settle; k: lost in the k-th judged window, the windows
         * before it having shown the draw. */
        for (uint32_t window = 0u; window <= 3u; window++) {
            setUp();
            release_with_a_welded_contact();
            const uint32_t reads = supply.reads;
            if (window != 0u) {
                run_until(SWITCH_ON_DRAW_JUDGE, 1000u);
                run_until_readings(reads + window - 1u);
            }
            supply.reading_status = statuses[i];
            run_out_the_judgement();
            TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);
            TEST_ASSERT_EQUAL_UINT32(reads + (window == 0u ? 1u : window), supply.reads);
            run_ms(1000u);
            assert_still_load_draws();
        }
    }
}

/// SOL-SIMULATED-MACHINE-REMOVES-LOAD-POWER-ON-A-DRAW-FOUND-IN-SERVICE.C4: Once a draw is detected the outcome is never less than the latched draw fault
void test_edges_lost_for_more_than_25_ms_in_the_settle_or_the_judgement_leave_the_load_drawing(void)
{
    const switch_on_state_t during[] = { SWITCH_ON_DRAW_SETTLE, SWITCH_ON_DRAW_JUDGE };

    for (size_t i = 0u; i < 2u; i++) {
        setUp();
        release_with_a_welded_contact();
        run_until(during[i], 1000u);
        run_ms(30u);
        supply.edges_lost = true;
        const uint32_t last_edge = supply.last_edge_ms;
        const uint32_t ended = run_until(SWITCH_ON_LOAD_DRAWS, 100u);
        TEST_ASSERT_TRUE(ended - last_edge > 25u);
        TEST_ASSERT_TRUE(ended - last_edge <= 25u + CONTROL_STEP_INTERVAL_MS);
        run_ms(1000u);
        assert_still_load_draws();
        /* The loss ended it in the state the service key acknowledges. */
        service_key(true);
        run_until(SWITCH_ON_STANDBY, 2100u);
        service_key(false);

        /* One edge missed, a gap of 20 ms, is not a lost reference. */
        setUp();
        release_with_a_welded_contact();
        run_until(during[i], 1000u);
        run_ms(30u);
        const uint32_t edges = hw_zero_cross_count();
        while (hw_zero_cross_count() == edges) {
            run_ms(1u);
        }
        supply.edges_lost = true;
        run_ms(15u);
        supply.edges_lost = false;
        run_out_the_judgement();
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    }
}

/* --- A zero-crossing reference lost while load power is kept ------------------ */

/* Ready, with the last edge just seen by a pass and no further one to come. */
static void ready_then_lose_the_edges(void)
{
    to_ready();
    const uint32_t edges = hw_zero_cross_count();
    while (hw_zero_cross_count() == edges) {
        run_ms(1u);
    }
    supply.edges_lost = true;
}

/// SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C2: With load power kept, no zero-crossing edge for more than 25 ms releases it and raises the checks-cannot-run condition
void test_a_reference_lost_while_ready_releases_load_power_after_25_ms_and_not_before(void)
{
    ready_then_lose_the_edges();
    const uint32_t rises = hw_sim_proof_of_life_rises();

    hw_sim_advance_millis(25u);
    switch_on_step(&machine);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_TRUE(hw_sim_proof_of_life());
    TEST_ASSERT_EQUAL_UINT32(rises + 1u, hw_sim_proof_of_life_rises());

    hw_sim_advance_millis(1u);
    switch_on_step(&machine);
    TEST_ASSERT_EQUAL_UINT32(rises + 1u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(machine.load_power);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/// SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C2: With load power kept, no zero-crossing edge for more than 25 ms releases it and raises the checks-cannot-run condition
void test_a_reference_lost_while_ready_ends_the_edges_within_a_step_of_the_25_ms(void)
{
    ready_then_lose_the_edges();
    const uint32_t last_edge = supply.last_edge_ms;

    run_until(SWITCH_ON_CANNOT_RUN, 100u);
    TEST_ASSERT_TRUE(supply.last_rise_ms - last_edge <= 25u + CONTROL_STEP_INTERVAL_MS);
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);

    /* The reference coming back does not bring the machine back by itself. */
    const uint32_t rises = hw_sim_proof_of_life_rises();
    supply.edges_lost = false;
    run_ms(5000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
}

/// SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C2: With load power kept, no zero-crossing edge for more than 25 ms releases it and raises the checks-cannot-run condition
void test_one_missed_edge_while_ready_is_not_a_lost_reference(void)
{
    ready_then_lose_the_edges();
    run_ms(15u);
    supply.edges_lost = false;
    run_ms(2000u);
    assert_still_ready();
}

/// SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C2: With load power kept, no zero-crossing edge for more than 25 ms releases it and raises the checks-cannot-run condition
void test_a_lost_reference_is_left_by_the_power_key_only_and_the_next_press_cannot_pass(void)
{
    ready_then_lose_the_edges();
    run_until(SWITCH_ON_CANNOT_RUN, 100u);
    const uint32_t rises = hw_sim_proof_of_life_rises();

    service_key(true);
    run_ms(2500u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);
    service_key(false);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_CANNOT_RUN, machine.state);

    press_power();
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());

    press_power();
    for (uint32_t i = 0u; i < 2000u; i++) {
        run_ms(1u);
        TEST_ASSERT_NOT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    }
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
}

/// SOL-SIMULATED-MACHINE-CATCHES-A-STUCK-ZERO-CROSSING-REFERENCE-AND-REACHES-THE-SAFE-STATE-UNDIAGNOSED.C2: With load power kept, no zero-crossing edge for more than 25 ms releases it and raises the checks-cannot-run condition
void test_windows_showing_a_draw_short_of_three_then_a_lost_reference_are_not_a_load_drawing(void)
{
    static const int32_t rises_shown[] = { 60, 60 };

    for (size_t windows = 1u; windows <= 2u; windows++) {
        setUp();
        to_ready();
        watch_script(rises_shown, windows);
        while (script.taken < windows) {
            run_ms(1u);
        }
        TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
        supply.edges_lost = true;
        run_ms(100u);
        assert_released(SWITCH_ON_CANNOT_RUN, INDICATION_CONDITION_CHECKS_CANNOT_RUN);
    }
}

/* --- The records a switch-on and its watching write ------------------------- */

#define LOG_SLOTS 4096u

typedef struct {
    bool blank;
    bool verifies;
    uint8_t kind;
    uint8_t condition;
    uint8_t flags;
    uint32_t start;
    int32_t measured;
    int32_t baseline;
} logged_t;

static uint32_t logged_word(const uint8_t *at)
{
    return (uint32_t)at[0] | ((uint32_t)at[1] << 8) | ((uint32_t)at[2] << 16) |
           ((uint32_t)at[3] << 24);
}

/* One entry of a log's first sector, read out of the backing flash with the layout
 * written out as literal offsets. */
static logged_t logged(nv_store_region_t region, uint32_t slot)
{
    const uint8_t *const at = &hw_sim_region(region)[slot * 32u];
    logged_t entry;
    bool erased = true;

    for (uint32_t i = 0u; i < 32u; i++) {
        erased = erased && at[i] == 0xFFu;
    }
    entry.blank = erased;
    entry.verifies = !erased && logged_word(at) == 0x474F4C46u && at[4] == 1u &&
                     logged_word(&at[28]) == mains_record_check_value(at, 28u);
    entry.kind = at[5];
    entry.condition = at[6];
    entry.flags = at[7];
    entry.start = logged_word(&at[12]);
    entry.measured = (int32_t)logged_word(&at[20]);
    entry.baseline = (int32_t)logged_word(&at[24]);
    return entry;
}

static uint32_t logged_count(nv_store_region_t region, uint8_t kind)
{
    uint32_t count = 0u;

    for (uint32_t slot = 0u; slot < LOG_SLOTS; slot++) {
        const logged_t entry = logged(region, slot);
        count += !entry.blank && entry.verifies && entry.kind == kind ? 1u : 0u;
    }
    return count;
}

static uint32_t fault_entries(void)
{
    return logged_count(NV_STORE_FAULT_LOG, 1u) + logged_count(NV_STORE_FAULT_LOG, 2u);
}

#define FLAG_IN_SERVICE 0x01u
#define FLAG_LOAD_POWER 0x02u

/* The condition values, written out from the decision. */
#define CONDITION_NOT_CONFIRMED 1u
#define CONDITION_CANNOT_RUN 2u
#define CONDITION_LOAD_DRAWS 3u
#define CONDITION_WELDED_OR_BYPASS 4u
#define CONDITION_SWITCH_ON_WELD 5u

static void assert_one_fault(uint8_t condition, bool in_service, bool load_power_commanded)
{
    const logged_t entry = logged(NV_STORE_FAULT_LOG, 0u);

    TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());
    TEST_ASSERT_TRUE(entry.verifies);
    TEST_ASSERT_EQUAL_UINT8(1u, entry.kind);
    TEST_ASSERT_EQUAL_UINT8(condition, entry.condition);
    TEST_ASSERT_EQUAL_UINT8(in_service ? FLAG_IN_SERVICE : 0u, entry.flags & FLAG_IN_SERVICE);
    TEST_ASSERT_EQUAL_UINT8(load_power_commanded ? FLAG_LOAD_POWER : 0u,
                            entry.flags & FLAG_LOAD_POWER);
    TEST_ASSERT_EQUAL_UINT32(hw_fault_start_number(), entry.start);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_load_power_not_confirmed_writes_one_record_when_it_is_reported_and_not_at_each_retry(void)
{
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    TEST_ASSERT_EQUAL_UINT32(0u, fault_entries());
    run_until(SWITCH_ON_NOT_CONFIRMED, 700000u);
    run_ms(1000u);

    assert_one_fault(CONDITION_NOT_CONFIRMED, false, true);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, logged(NV_STORE_FAULT_LOG, 0u).baseline);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_LOAD_POWER_NOT_CONFIRMED, machine.render.condition);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_checks_that_cannot_run_write_one_record_found_at_switch_on_with_no_reading(void)
{
    supply.reading_status = HW_READING_ABSENT;
    press_power();
    run_until(SWITCH_ON_CANNOT_RUN, 5000u);
    run_ms(500u);

    assert_one_fault(CONDITION_CANNOT_RUN, false, false);
    TEST_ASSERT_EQUAL_INT32(INT32_MIN, logged(NV_STORE_FAULT_LOG, 0u).measured);
    TEST_ASSERT_EQUAL_INT32(INT32_MIN, logged(NV_STORE_FAULT_LOG, 0u).baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_checks_that_cannot_run_in_service_write_one_record_found_in_service(void)
{
    to_ready();
    supply.reading_status = HW_READING_ABSENT;
    run_ms(100u);
    run_until(SWITCH_ON_CANNOT_RUN, 1000u);
    run_ms(500u);

    assert_one_fault(CONDITION_CANNOT_RUN, true, true);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, logged(NV_STORE_FAULT_LOG, 0u).baseline);
    TEST_ASSERT_EQUAL_INT32(INT32_MIN, logged(NV_STORE_FAULT_LOG, 0u).measured);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_load_drawing_found_at_switch_on_writes_one_record_of_the_reading_and_the_baseline(void)
{
    supply.off_load_ma = 60;
    press_power();
    run_until(SWITCH_ON_LOAD_DRAWS, 5000u);
    run_ms(500u);

    assert_one_fault(CONDITION_LOAD_DRAWS, false, true);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA + 60, logged(NV_STORE_FAULT_LOG, 0u).measured);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, logged(NV_STORE_FAULT_LOG, 0u).baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_draw_found_in_service_is_recorded_when_load_power_is_released_and_its_judgement_adds_none(void)
{
    to_ready();
    supply.off_load_ma = 60;
    run_until(SWITCH_ON_DRAW_SETTLE, 1000u);
    /* Before the three windows are judged. */
    assert_one_fault(CONDITION_LOAD_DRAWS, true, true);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA + 60, logged(NV_STORE_FAULT_LOG, 0u).measured);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, logged(NV_STORE_FAULT_LOG, 0u).baseline);

    run_until(SWITCH_ON_LOAD_DRAWS, 2000u);
    run_ms(500u);
    assert_one_fault(CONDITION_LOAD_DRAWS, true, true);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_weld_found_by_the_switch_on_weld_check_writes_its_own_condition(void)
{
    supply.welded = true;
    press_power();
    run_until(SWITCH_ON_WELDED, 5000u);
    run_ms(500u);

    assert_one_fault(CONDITION_SWITCH_ON_WELD, false, false);
    TEST_ASSERT_TRUE(logged(NV_STORE_FAULT_LOG, 0u).measured >= STANDING_MA + 1000);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_welded_or_bypass_found_in_service_writes_its_own_record_after_the_draws(void)
{
    release_with_a_welded_contact();
    run_out_the_judgement();
    run_ms(500u);

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    TEST_ASSERT_EQUAL_UINT32(2u, fault_entries());
    const logged_t draw = logged(NV_STORE_FAULT_LOG, 0u);
    const logged_t outcome = logged(NV_STORE_FAULT_LOG, 1u);
    TEST_ASSERT_EQUAL_UINT8(CONDITION_LOAD_DRAWS, draw.condition);
    TEST_ASSERT_EQUAL_UINT8(FLAG_IN_SERVICE | FLAG_LOAD_POWER, draw.flags & 0x03u);
    TEST_ASSERT_EQUAL_UINT8(CONDITION_WELDED_OR_BYPASS, outcome.condition);
    TEST_ASSERT_NOT_EQUAL(CONDITION_SWITCH_ON_WELD, outcome.condition);
    TEST_ASSERT_EQUAL_UINT8(FLAG_IN_SERVICE, outcome.flags & 0x03u);
    TEST_ASSERT_TRUE(outcome.measured >= STANDING_MA + 50);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, outcome.baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_write_forced_to_fail_changes_neither_the_safe_state_nor_what_the_panel_shows(void)
{
    hw_sim_store_cut_after(0);
    release_with_a_welded_contact();
    run_out_the_judgement();
    run_ms(500u);

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_FALSE(contact_closed() && !supply.welded);
    TEST_ASSERT_EQUAL_UINT32(0u, fault_entries());
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 3u));
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 4u));
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_controller_reset_during_the_settle_or_the_judgement_leaves_the_draw_record_in_the_log(void)
{
    const switch_on_state_t states[] = { SWITCH_ON_DRAW_SETTLE, SWITCH_ON_DRAW_JUDGE };

    for (size_t i = 0u; i < 2u; i++) {
        setUp();
        release_with_a_welded_contact();
        run_until(states[i], 1000u);
        hw_sim_restart();

        const hw_fault_newest_t newest = hw_fault_newest();
        TEST_ASSERT_TRUE(newest.verifies);
        TEST_ASSERT_EQUAL_INT(HW_FAULT_LOAD_DRAWS, newest.condition);
        TEST_ASSERT_TRUE(newest.in_service);
        TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());
    }
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C1: Every entry into a condition of the needs-you or disconnect class in the indication table, found at switch-on or in service, writes one 32-byte record carrying its type, layout version and check value: kind (fault or acknowledgement), sequence number, condition, found at switch-on or in service, measured mA, baseline mA, calibration state, whether load power was commanded, start number, and non-wrapping seconds since that start. It records the observation and names no cause or heater. A draw found in service is recorded as soon as load power is released, before the three-window judgement, and a welded-or-bypass judgement writes its own record as a further entry; restoring a latched fault at start writes no new record. The condition field distinguishes a welded-or-bypass outcome, whether found in service after a draw or refused at switch-on over the stored baseline or declared ceiling, from a weld found by the switch-on weld check: the two are different values, found-at-switch-on-or-in-service tells the two welded-or-bypass cases apart, and the start-up latch reads the condition value. Load power is removed before a record is written, and a failed write never changes the safe state or what the panel shows; the panel shows the condition as its indication-table entry declares. Tests cover each condition of those classes, a write forced to fail, and the record's fields against the injected observation, including the condition value for each of a welded-or-bypass outcome found in service, a switch-on refusal and a switch-on weld-check weld, the refusal's record written through the record writer with an injected observation since the refusal itself is built by SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD; a controller reset during the settle or the judgement leaves the draw record in the log; and a start that restores a latched fault adds no entry. Out of scope: reading the records over the controller's protocol.
void test_a_start_that_restores_a_latched_fault_adds_no_entry(void)
{
    release_with_a_welded_contact();
    run_out_the_judgement();
    TEST_ASSERT_EQUAL_UINT32(2u, fault_entries());

    hw_sim_restart();
    come_up();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(2u, fault_entries());
    TEST_ASSERT_TRUE(hw_fault_newest().verifies);
    TEST_ASSERT_EQUAL_INT(HW_FAULT_WELDED_OR_BYPASS, hw_fault_newest().condition);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_passing_switch_on_stores_the_baseline_it_accepted_and_it_is_the_last_accepted(void)
{
    int32_t baseline = 0;

    TEST_ASSERT_FALSE(hw_fault_last_baseline(&baseline));
    to_ready();
    run_ms(500u);

    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 3u));
    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 4u));
    const logged_t entry = logged(NV_STORE_START_LOG, 1u);
    TEST_ASSERT_EQUAL_UINT8(4u, entry.kind);
    TEST_ASSERT_EQUAL_UINT32(hw_fault_start_number(), entry.start);
    /* The figure stored is the reading the switch-on took, which the supply
     * injected, and the one the machine judges the draw against. */
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, entry.baseline);
    TEST_ASSERT_EQUAL_INT32(machine.open_all_off_milli, entry.baseline);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, baseline);

    hw_sim_restart();
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, baseline);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_switch_on_that_fails_or_cannot_run_its_checks_adds_no_baseline(void)
{
    int32_t baseline = 0;

    supply.welded = true;
    press_power();
    run_until(SWITCH_ON_WELDED, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 4u));

    setUp();
    supply.off_load_ma = 60;
    press_power();
    run_until(SWITCH_ON_LOAD_DRAWS, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 4u));

    setUp();
    supply.reading_status = HW_READING_ABSENT;
    press_power();
    run_until(SWITCH_ON_CANNOT_RUN, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 4u));

    setUp();
    supply.heater_ma[0] = 0;
    supply.heater_ma[1] = 0;
    press_power();
    run_until(SWITCH_ON_RETRY_WAIT, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 4u));
    TEST_ASSERT_FALSE(hw_fault_last_baseline(&baseline));
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_two_passing_switch_ons_in_one_start_store_two_baselines_and_the_later_stands(void)
{
    int32_t baseline = 0;

    to_ready();
    press_power();
    run_until(SWITCH_ON_STANDBY, 1000u);
    supply.off_load_ma = 0;
    to_ready();
    run_ms(500u);

    TEST_ASSERT_EQUAL_UINT32(2u, logged_count(NV_STORE_START_LOG, 4u));
    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 3u));
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, baseline);
}

static uint32_t programs_with_a_load_on;
static uint32_t programs_seen;
static uint32_t programs_with_load_power_kept;

static void note_program(void)
{
    programs_seen++;
    programs_with_a_load_on += any_load_driven() ? 1u : 0u;
    programs_with_load_power_kept += machine.load_power ? 1u : 0u;
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_no_start_log_entry_is_programmed_while_any_load_is_commanded_on_and_the_baseline_is_with_load_power_kept(void)
{
    programs_seen = 0u;
    programs_with_a_load_on = 0u;
    programs_with_load_power_kept = 0u;
    hw_sim_store_on_program(note_program);
    to_ready();
    run_ms(500u);
    hw_sim_store_on_program(NULL);

    /* The start's own entry in standby, and the baseline at ready. */
    TEST_ASSERT_EQUAL_UINT32(2u, programs_seen);
    TEST_ASSERT_EQUAL_UINT32(0u, programs_with_a_load_on);
    TEST_ASSERT_EQUAL_UINT32(1u, programs_with_load_power_kept);
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_passing_switch_on_with_the_start_log_full_runs_on_and_the_baseline_is_written_when_the_erase_completes(void)
{
    int32_t baseline = 0;

    hw_sim_store_erase_polls(2000u);
    run_ms(100u);
    while (logged(NV_STORE_START_LOG, 0u).blank ||
           hw_sim_region(NV_STORE_START_LOG)[NV_STORE_SECTOR_BYTES + (LOG_SLOTS - 1u) * 32u] == 0xFFu) {
        hw_fault_baseline_accept(777, HW_CALIBRATION_CALIBRATED);
        /* Written at a pass, with load power kept so that no erase starts yet. */
        hw_fault_service(true);
    }
    press_power();
    run_ms(100u);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_store_accesses_during_erase());

    /* The checks run to ready while the older sector is being erased. */
    const uint32_t passes_before = supply.passes;
    run_until(SWITCH_ON_READY, 5000u);
    TEST_ASSERT_TRUE(supply.passes > passes_before);
    TEST_ASSERT_TRUE(hw_sim_store_erase_running());
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(777, baseline);

    run_ms(60000u);
    TEST_ASSERT_FALSE(hw_sim_store_erase_running());
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, baseline);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_store_accesses_during_erase());
}

/// SOL-SIMULATED-MACHINE-KEEPS-FAULT-RECORDS-IN-THEIR-OWN-FLASH-LOG.C5: Each switch-on that passes its checks appends to the start log an entry holding that start's number and the contact-open all-off baseline (mA) the switch-on accepted, as DEC-FAULT-RECORDS-LATCH-AND-ARE-KEPT-IN-THEIR-OWN-LOG states, written with every load commanded off and load power kept; when the start log has no free slot the entry waits for the older sector's erase at the next release of load power or the next start, and the previous verifying baseline stands meanwhile. A switch-on that fails or cannot run its checks adds none, and a stored baseline is only ever superseded by a later accepted one. The last accepted baseline, that of the newest entry that verifies and carries one, so that a torn or unverifiable entry is skipped, is readable after a controller reset, after a mains removal with flash retained and after the log has moved to its other sector. Tests cover a passing switch-on, a refused one and one whose checks cannot run, two passing switch-ons in one start, the sector change, a full start log at a passing switch-on, and a corrupted newest entry, which yields the previous verifying baseline, comparing the stored figure with the injected reading, and show no start-log entry programmed, the baseline or a held one written when an erase completes, while any load is commanded on.
void test_a_load_the_seam_could_not_command_off_blocks_the_start_log_whatever_the_switch_on_flags_say(void)
{
    /* A load is on and the seam refuses to command it off: the switch-on's own
     * flags (no heater is being pulsed) would say every load is off. */
    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 400u));
    hw_sim_set_output_channel_refused((hw_output_channel_t)0, true);
    run_ms(500u);
    press_power();
    run_ms(500u);

    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 3u));
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_START_LOG, 4u));

    hw_sim_set_output_channel_refused((hw_output_channel_t)0, false);
    TEST_ASSERT_TRUE(hw_output_set((hw_output_channel_t)0, 0u));
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 3u));
}

/* --- The latch: what a fault that only an acknowledgement releases does at start --- */

/* The controller reset, or the supply removed with the flash kept: the seam comes
 * up again over the same log, with the supply's failures as they stood and the
 * service key held through the start when `service_held`. */
static void restart_with(bool service_held)
{
    const int32_t off_load = supply.off_load_ma;
    const int32_t bypass = supply.bypass_ma;
    const bool welded = supply.welded;

    hw_sim_restart();
    hw_sim_on_cycles_read(answer_reading);
    castings(20000, 20000);
    start_supply(50.0);
    supply.off_load_ma = off_load;
    supply.bypass_ma = bypass;
    supply.welded = welded;
    if (service_held) {
        service_key(true);
    }
    come_up();
}

static void restart(void)
{
    restart_with(false);
}

static void hold_service_key_until_standby(void)
{
    service_key(true);
    run_until(SWITCH_ON_STANDBY, 2200u);
    service_key(false);
    run_ms(200u);
}

static void assert_latched(switch_on_state_t state, indication_condition_t condition)
{
    const uint32_t rises = hw_sim_proof_of_life_rises();

    run_ms(1u);
    TEST_ASSERT_EQUAL_INT(state, machine.state);
    TEST_ASSERT_EQUAL_INT(condition, machine.render.condition);
    run_ms(500u);
    TEST_ASSERT_EQUAL_INT(state, machine.state);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulse_count);
}

/* The panel over the next second: only the entry's keys, flashing. */
static void assert_flashing_as(indication_condition_t condition)
{
    const uint32_t keys = table.entries[condition].keys;
    uint32_t lit = 0u, dark = 0u;

    for (uint32_t i = 0u; i < 1000u; i++) {
        run_ms(1u);
        const uint32_t shown = hw_sim_indicators();
        TEST_ASSERT_TRUE(shown == keys || shown == 0u);
        lit += shown == keys ? 1u : 0u;
        dark += shown == 0u ? 1u : 0u;
    }
    TEST_ASSERT_TRUE(lit > 100u && dark > 100u);
}

static logged_t newest_fault_entry(void)
{
    TEST_ASSERT_TRUE(fault_entries() > 0u);
    return logged(NV_STORE_FAULT_LOG, fault_entries() - 1u);
}

static void assert_newest_acknowledgement_of(uint8_t condition)
{
    const logged_t entry = newest_fault_entry();

    TEST_ASSERT_TRUE(entry.verifies);
    TEST_ASSERT_EQUAL_UINT8(2u, entry.kind);
    TEST_ASSERT_EQUAL_UINT8(condition, entry.condition);
    TEST_ASSERT_EQUAL_UINT32(0u, entry.flags & FLAG_LOAD_POWER);
}

static void assert_comes_up_standby(void)
{
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    run_ms(200u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    TEST_ASSERT_FALSE(any_load_driven());
}

/* A bypass draw found in service and judged welded-or-bypass: the machine ready,
 * its baseline stored, then a draw that flows whatever the contact does. */
static void welded_or_bypass_found_in_service(void)
{
    to_ready();
    run_ms(500u);
    supply.bypass_ma = 60;
    run_until(SWITCH_ON_DRAW_SETTLE, 1000u);
    run_out_the_judgement();
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C1: Every fault that only an acknowledgement at the panel releases survives a reset and a loss of mains: at start, if the newest fault-log entry is such a fault not yet acknowledged, or does not verify, the machine comes up showing it (an entry that does not verify shows as 'load draws while commanded off') with load power not commanded, and the power key does nothing, until PRG is held for 2 s. The fault's cause going away does not release it. Emulation tests take a draw found in service, a draw found at switch-on and a corrupted newest entry, each through a controller reset and through a mains removal with flash retained, and with the injection cleared, and show the condition on the decoded indicators and load power never commanded before the acknowledgement. Out of scope: faults that the power key leaves, which are not latched.
void test_a_load_drawing_found_at_switch_on_comes_back_at_start_after_a_reset_and_a_loss_of_mains_whatever_became_of_its_cause(void)
{
    to_load_draws();
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());

    /* The cause going away releases nothing, over the reset and over the mains
     * removal alike, and the power key does nothing, however often pressed. */
    supply.off_load_ma = 0;
    for (int restarts = 0; restarts < 2; restarts++) {
        restart();
        assert_latched(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
        tap_power();
        tap_power();
        run_ms(5000u);
        assert_latched(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
        /* Restoring it at start writes no new entry. */
        TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());
    }

    /* One acknowledgement covers it, and the next start is standby. */
    hold_service_key_until_standby();
    TEST_ASSERT_EQUAL_UINT32(2u, fault_entries());
    restart();
    assert_comes_up_standby();
    assert_whole_sequence_runs_again();
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C1: Every fault that only an acknowledgement at the panel releases survives a reset and a loss of mains: at start, if the newest fault-log entry is such a fault not yet acknowledged, or does not verify, the machine comes up showing it (an entry that does not verify shows as 'load draws while commanded off') with load power not commanded, and the power key does nothing, until PRG is held for 2 s. The fault's cause going away does not release it. Emulation tests take a draw found in service, a draw found at switch-on and a corrupted newest entry, each through a controller reset and through a mains removal with flash retained, and with the injection cleared, and show the condition on the decoded indicators and load power never commanded before the acknowledgement. Out of scope: faults that the power key leaves, which are not latched.
void test_a_load_drawing_found_in_service_comes_back_at_start_until_the_service_key_is_held(void)
{
    release_on_script(60, 60, 0);
    run_out_the_judgement();
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);

    for (int restarts = 0; restarts < 2; restarts++) {
        restart();
        assert_latched(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
        tap_power();
        assert_latched(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    }
    hold_service_key_until_standby();
    restart();
    assert_comes_up_standby();
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C1: Every fault that only an acknowledgement at the panel releases survives a reset and a loss of mains: at start, if the newest fault-log entry is such a fault not yet acknowledged, or does not verify, the machine comes up showing it (an entry that does not verify shows as 'load draws while commanded off') with load power not commanded, and the power key does nothing, until PRG is held for 2 s. The fault's cause going away does not release it. Emulation tests take a draw found in service, a draw found at switch-on and a corrupted newest entry, each through a controller reset and through a mains removal with flash retained, and with the injection cleared, and show the condition on the decoded indicators and load power never commanded before the acknowledgement. Out of scope: faults that the power key leaves, which are not latched.
void test_a_newest_entry_that_does_not_verify_comes_up_as_a_load_drawing_and_one_that_is_no_such_fault_latches_nothing(void)
{
    /* A corrupted newest entry, after an acknowledged one. */
    to_load_draws();
    run_ms(500u);
    hold_service_key_until_standby();
    TEST_ASSERT_EQUAL_UINT32(2u, fault_entries());
    hw_sim_region(NV_STORE_FAULT_LOG)[1u * 32u + 20u] ^= 0xFFu;
    TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());
    supply.off_load_ma = 0;
    restart();
    assert_latched(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    hold_service_key_until_standby();
    restart();
    assert_comes_up_standby();

    /* An empty log latches nothing. */
    setUp();
    restart();
    assert_comes_up_standby();

    /* Faults the power key leaves are not latched: only a draw and a
     * welded-or-bypass outcome are. */
    setUp();
    supply.reading_status = HW_READING_ABSENT;
    press_power();
    run_until(SWITCH_ON_CANNOT_RUN, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());
    supply.reading_status = HW_READING_VALID;
    restart();
    assert_comes_up_standby();

    setUp();
    supply.never_makes = true;
    press_power();
    run_until(SWITCH_ON_NOT_CONFIRMED, 700000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());
    restart();
    assert_comes_up_standby();
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C1: Every fault that only an acknowledgement at the panel releases survives a reset and a loss of mains: at start, if the newest fault-log entry is such a fault not yet acknowledged, or does not verify, the machine comes up showing it (an entry that does not verify shows as 'load draws while commanded off') with load power not commanded, and the power key does nothing, until PRG is held for 2 s. The fault's cause going away does not release it. Emulation tests take a draw found in service, a draw found at switch-on and a corrupted newest entry, each through a controller reset and through a mains removal with flash retained, and with the injection cleared, and show the condition on the decoded indicators and load power never commanded before the acknowledgement. Out of scope: faults that the power key leaves, which are not latched.
void test_a_failed_acknowledgement_write_returns_to_standby_and_the_fault_comes_back_latched(void)
{
    to_load_draws();
    run_ms(500u);
    hw_sim_store_cut_after(0);
    hold_service_key_until_standby();

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_STANDBY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());

    supply.off_load_ma = 0;
    restart();
    assert_latched(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C2: A load-power contact found welded by the switch-on weld check is recorded and not latched: after a controller reset without removal of mains the machine drops to standby with load power removed, no key clears the weld indication while it shows, and the next switch-on's weld check finds it again. The welded-or-bypass outcome of a draw found in service is latched: it survives a controller reset and a loss of mains, shows the contact-welded indication again at start with load power not commanded, is not left by the power key, and is released only by holding PRG for 2 s, after which the next switch-on runs its full checks. Emulation tests inject a weld at switch-on, reset, and press the power key; and inject in service a bypass path, a draw that flows whatever the contact's state and is added to the failure-injection path, take it through a controller reset and through a mains removal with flash retained, and show it still latched until PRG is held. Out of scope: detecting a weld that appears after switch-on while every load is off.
void test_a_weld_found_by_the_switch_on_weld_check_is_recorded_and_not_latched(void)
{
    supply.welded = true;
    press_power();
    run_until(SWITCH_ON_WELDED, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(1u, fault_entries());
    TEST_ASSERT_EQUAL_UINT8(CONDITION_SWITCH_ON_WELD, newest_fault_entry().condition);

    /* The reset drops to standby with load power removed, whether the weld stands
     * or not, and no key clears the indication before it. */
    tap_power();
    service_key(true);
    run_ms(3000u);
    service_key(false);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED, machine.state);
    restart();
    assert_comes_up_standby();
    TEST_ASSERT_FALSE(contact_closed() && !supply.welded);

    /* The next switch-on's weld check finds it again. */
    press_power();
    run_until(SWITCH_ON_WELDED, 5000u);
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);

    /* And with the injection cleared, over a second restart, it comes up
     * unlatched and the switch-on runs to ready. */
    supply.welded = false;
    restart();
    assert_comes_up_standby();
    assert_whole_sequence_runs_again();
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C2: A load-power contact found welded by the switch-on weld check is recorded and not latched: after a controller reset without removal of mains the machine drops to standby with load power removed, no key clears the weld indication while it shows, and the next switch-on's weld check finds it again. The welded-or-bypass outcome of a draw found in service is latched: it survives a controller reset and a loss of mains, shows the contact-welded indication again at start with load power not commanded, is not left by the power key, and is released only by holding PRG for 2 s, after which the next switch-on runs its full checks. Emulation tests inject a weld at switch-on, reset, and press the power key; and inject in service a bypass path, a draw that flows whatever the contact's state and is added to the failure-injection path, take it through a controller reset and through a mains removal with flash retained, and show it still latched until PRG is held. Out of scope: detecting a weld that appears after switch-on while every load is off.
void test_a_welded_or_bypass_outcome_found_in_service_survives_restarts_and_is_released_only_by_the_service_key_held(void)
{
    welded_or_bypass_found_in_service();
    const uint32_t entries = fault_entries();
    TEST_ASSERT_EQUAL_UINT8(CONDITION_WELDED_OR_BYPASS, newest_fault_entry().condition);

    /* Before a restart no key releases it, however long held. */
    service_key(true);
    run_ms(4000u);
    service_key(false);
    run_ms(100u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    TEST_ASSERT_EQUAL_UINT32(entries, fault_entries());

    for (int restarts = 0; restarts < 2; restarts++) {
        restart();
        assert_latched(SWITCH_ON_WELDED_OR_BYPASS_RESTORED, INDICATION_CONDITION_CONTACT_WELDED);
        /* The power key only silences, and the restored outcome adds no entry. */
        tap_power();
        tap_power();
        run_ms(1000u);
        assert_latched(SWITCH_ON_WELDED_OR_BYPASS_RESTORED, INDICATION_CONDITION_CONTACT_WELDED);
        TEST_ASSERT_EQUAL_UINT32(entries, fault_entries());
    }

    supply.bypass_ma = 0;
    hold_service_key_until_standby();
    assert_newest_acknowledgement_of(CONDITION_WELDED_OR_BYPASS);
    /* The next switch-on runs its full checks. */
    assert_whole_sequence_runs_again();
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C3: Holding PRG for 2 s, counted only once PRG has been seen released since the fault was shown, acknowledges every acknowledgeable fault whether found at switch-on or in service, including a welded-or-bypass outcome, found in service or refused at switch-on, once the controller has restarted since it was found, reusing the existing acknowledgement of a load drawing while commanded off: it writes an acknowledgement record, returns the machine to standby with load power removed and every load off, and the next press of the power key runs the whole switch-on sequence. A shorter press, a held PRG carried over from before the fault, or the power key does not acknowledge. Out of scope: acknowledging over a connected interface.
void test_the_service_key_counts_only_from_a_release_and_only_at_2_s_and_nothing_else_acknowledges(void)
{
    const switch_on_state_t outcomes[] = { SWITCH_ON_LOAD_DRAWS,
                                           SWITCH_ON_WELDED_OR_BYPASS_RESTORED };

    for (size_t i = 0u; i < 2u; i++) {
        setUp();
        if (i == 0u) {
            to_load_draws();
        } else {
            welded_or_bypass_found_in_service();
        }
        run_ms(500u);
        supply.off_load_ma = 0;
        supply.bypass_ma = 0;

        /* Held through the start, which does not count however long it is held. */
        restart_with(true);
        run_ms(5000u);
        TEST_ASSERT_EQUAL_INT(outcomes[i], machine.state);

        /* Released, then held a little short of 2 s, twice; the power key and the
         * other keys do nothing. */
        service_key(false);
        run_ms(100u);
        for (int shorter = 0; shorter < 2; shorter++) {
            service_key(true);
            run_ms(1900u);
            TEST_ASSERT_EQUAL_INT(outcomes[i], machine.state);
            service_key(false);
            run_ms(100u);
        }
        tap_power();
        for (uint32_t key = 1u; key < HW_PANEL_KEY_COUNT; key++) {
            if (key != (uint32_t)INDICATION_KEY_PRG) {
                hw_sim_set_key(key, true);
                run_ms(2500u);
                hw_sim_set_key(key, false);
                run_ms(100u);
            }
        }
        TEST_ASSERT_EQUAL_INT(outcomes[i], machine.state);
        const uint32_t before = fault_entries();

        /* Held 2 s: acknowledged within two passes of it, load power removed
         * and every load off, and the acknowledgement written. */
        service_key(true);
        const uint32_t pressed = supply.now_ms;
        const uint32_t acknowledged = run_until(SWITCH_ON_STANDBY, 3000u);
        TEST_ASSERT_TRUE(acknowledged - pressed >= 2000u);
        TEST_ASSERT_TRUE(acknowledged - pressed <= 2000u + 2u * CONTROL_STEP_INTERVAL_MS);
        run_ms(500u);
        service_key(false);
        TEST_ASSERT_EQUAL_UINT32(before + 1u, fault_entries());
        assert_newest_acknowledgement_of(i == 0u ? CONDITION_LOAD_DRAWS : CONDITION_WELDED_OR_BYPASS);
        TEST_ASSERT_FALSE(hw_sim_proof_of_life());
        TEST_ASSERT_FALSE(any_load_driven());
        TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
        assert_whole_sequence_runs_again();
    }
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C4: While an acknowledgeable fault shows, including after a reset or loss of mains, the PRG indicator, the key to hold, fast flashes with PWR as the indication-table entry for 'load draws while commanded off' declares, and holding it 2 s releases the fault; a weld found by the switch-on weld check, and a welded-or-bypass outcome, found in service or refused at switch-on, instead light all five keys fast, the disconnect-at-the-wall act, and after a restart holding PRG for 2 s releases the welded-or-bypass outcome. Emulation tests read the indicators decoded from the pins of the simulated panel at each step. Out of scope: messages in drink terms and a display.
void test_a_restored_fault_shows_its_table_entry_and_names_the_key_to_hold(void)
{
    to_load_draws();
    run_ms(500u);
    supply.off_load_ma = 0;
    restart();
    const uint32_t draws = table.entries[INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF].keys;
    /* The key to hold flashes with the power key. */
    TEST_ASSERT_EQUAL_UINT32((1u << INDICATION_KEY_PRG) | PWR_BIT, draws);
    assert_flashing_as(INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_LOAD_DRAWS, machine.state);

    /* A weld, and a welded-or-bypass outcome found in service or restored, light
     * all five keys: the disconnect act. */
    setUp();
    supply.welded = true;
    press_power();
    run_until(SWITCH_ON_WELDED, 5000u);
    TEST_ASSERT_EQUAL_UINT32(5u, keys_in(table.entries[INDICATION_CONDITION_CONTACT_WELDED].keys));
    assert_flashing_as(INDICATION_CONDITION_CONTACT_WELDED);

    setUp();
    welded_or_bypass_found_in_service();
    assert_flashing_as(INDICATION_CONDITION_CONTACT_WELDED);
    restart();
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS_RESTORED, machine.state);
    assert_flashing_as(INDICATION_CONDITION_CONTACT_WELDED);
    /* The restored outcome is released by the key held, which shows no lone
     * indicator of its own. */
    hold_service_key_until_standby();
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_indicators());
}

/* A passing switch-on that stores `supply.off_load_ma`'s baseline, back in standby. */
static void store_a_baseline(void)
{
    to_ready();
    run_ms(500u);
    tap_power();
    run_until(SWITCH_ON_STANDBY, 1000u);
}

static logged_t newest_baseline_entry(uint32_t *slot)
{
    logged_t newest = logged(NV_STORE_START_LOG, 0u);

    *slot = 0u;
    for (uint32_t i = 0u; i < LOG_SLOTS; i++) {
        const logged_t entry = logged(NV_STORE_START_LOG, i);
        if (!entry.blank && entry.verifies && entry.kind == 4u) {
            newest = entry;
            *slot = i;
        }
    }
    return newest;
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
void test_a_contact_open_reading_over_the_stored_baseline_by_the_trip_is_refused_and_one_within_it_switches_on(void)
{
    store_a_baseline();
    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 4u));

    /* 49 mA over it, the near miss, switches on. */
    restart();
    supply.bypass_ma = 49;
    press_power();
    run_until(SWITCH_ON_READY, 5000u);

    /* At the trip it is refused before load power is commanded. */
    setUp();
    store_a_baseline();
    restart();
    supply.bypass_ma = 50;
    press_power();
    run_until(SWITCH_ON_WELDED_OR_BYPASS, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_UINT32(2u, supply.pulse_count);
    TEST_ASSERT_FALSE(supply.pulses[0].contact_commanded);
    TEST_ASSERT_FALSE(supply.pulses[1].contact_commanded);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);
    TEST_ASSERT_EQUAL_UINT32(5u, keys_in(table.entries[INDICATION_CONDITION_CONTACT_WELDED].keys));

    /* A welded-or-bypass record, found at switch-on, of the reading and the
     * stored baseline; the stored baseline itself is as it was. */
    const logged_t record = newest_fault_entry();
    TEST_ASSERT_EQUAL_UINT8(1u, record.kind);
    TEST_ASSERT_EQUAL_UINT8(CONDITION_WELDED_OR_BYPASS, record.condition);
    TEST_ASSERT_EQUAL_UINT32(0u, record.flags & FLAG_IN_SERVICE);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA + 50, record.measured);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, record.baseline);
    int32_t baseline = 0;
    TEST_ASSERT_TRUE(hw_fault_last_baseline(&baseline));
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, baseline);
    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 4u));
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
void test_a_refusal_before_any_restart_is_left_by_no_key_and_a_start_after_it_is_released_by_the_service_key_alone(void)
{
    store_a_baseline();
    restart();
    supply.bypass_ma = 60;
    press_power();
    run_until(SWITCH_ON_WELDED_OR_BYPASS, 5000u);
    const uint32_t entries = fault_entries();
    TEST_ASSERT_EQUAL_UINT32(1u, entries);

    /* Held 2 s and more on the refusal itself before any restart: the indication
     * stays, no acknowledgement is written and load power is not commanded. */
    service_key(true);
    run_ms(4000u);
    service_key(false);
    tap_power();
    run_ms(500u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_WELDED_OR_BYPASS, machine.state);
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CONTACT_WELDED, machine.render.condition);
    TEST_ASSERT_EQUAL_UINT32(entries, fault_entries());
    TEST_ASSERT_EQUAL_UINT32(0u, logged_count(NV_STORE_FAULT_LOG, 2u));
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());

    /* With the bypass cleared, a restart still comes up latched; held 2 s it is
     * released, and the next switch-on runs its checks. */
    supply.bypass_ma = 0;
    restart();
    assert_latched(SWITCH_ON_WELDED_OR_BYPASS_RESTORED, INDICATION_CONDITION_CONTACT_WELDED);
    restart();
    assert_latched(SWITCH_ON_WELDED_OR_BYPASS_RESTORED, INDICATION_CONDITION_CONTACT_WELDED);
    hold_service_key_until_standby();
    assert_newest_acknowledgement_of(CONDITION_WELDED_OR_BYPASS);
    assert_whole_sequence_runs_again();
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
void test_a_bypass_present_through_a_restart_and_an_acknowledgement_is_refused_at_the_next_switch_on(void)
{
    store_a_baseline();
    restart();
    supply.bypass_ma = 60;
    press_power();
    run_until(SWITCH_ON_WELDED_OR_BYPASS, 5000u);

    restart();
    assert_latched(SWITCH_ON_WELDED_OR_BYPASS_RESTORED, INDICATION_CONDITION_CONTACT_WELDED);
    hold_service_key_until_standby();
    press_power();
    run_until(SWITCH_ON_WELDED_OR_BYPASS, 5000u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(3u, fault_entries());
    TEST_ASSERT_EQUAL_UINT8(CONDITION_WELDED_OR_BYPASS, newest_fault_entry().condition);
    TEST_ASSERT_EQUAL_UINT32(0u, newest_fault_entry().flags & FLAG_IN_SERVICE);
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
void test_a_reset_during_the_judgement_of_a_bypass_draw_is_refused_at_the_switch_on_after_the_service_key(void)
{
    store_a_baseline();
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    run_ms(500u);
    supply.bypass_ma = 60;
    run_until(SWITCH_ON_DRAW_JUDGE, 1000u);

    restart();
    assert_latched(SWITCH_ON_LOAD_DRAWS, INDICATION_CONDITION_LOAD_DRAWS_WHILE_OFF);
    hold_service_key_until_standby();
    press_power();
    run_until(SWITCH_ON_WELDED_OR_BYPASS, 5000u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(0u, newest_fault_entry().flags & FLAG_IN_SERVICE);
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
void test_a_corrupted_newest_baseline_is_skipped_and_the_previous_verifying_one_judges_the_refusal(void)
{
    /* Two accepted baselines: 65 mA, then 55. */
    supply.bypass_ma = 10;
    store_a_baseline();
    supply.bypass_ma = 0;
    store_a_baseline();
    TEST_ASSERT_EQUAL_UINT32(2u, logged_count(NV_STORE_START_LOG, 4u));
    uint32_t slot = 0u;
    TEST_ASSERT_EQUAL_INT32(STANDING_MA, newest_baseline_entry(&slot).baseline);
    hw_sim_region(NV_STORE_START_LOG)[slot * 32u + 24u] ^= 0xFFu;
    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 4u));

    restart();
    supply.bypass_ma = 60;
    press_power();
    run_until(SWITCH_ON_WELDED_OR_BYPASS, 5000u);
    /* 115 mA over the 65 the earlier one holds is the trip, and it is the figure
     * the record states. */
    const logged_t record = newest_fault_entry();
    TEST_ASSERT_EQUAL_INT32(STANDING_MA + 60, record.measured);
    TEST_ASSERT_EQUAL_INT32(STANDING_MA + 10, record.baseline);
}

/// SOL-SIMULATED-MACHINE-LATCHES-A-FAULT-UNTIL-PRG-IS-HELD.C5: At switch-on, before load power is commanded, a contact-open all-off reading at or above the trip (the 50 mA rise, or the lower figure declared at bring-up) over the stored baseline, that of the newest start-log entry that verifies and carries an accepted one (a torn or unverifiable entry is skipped), is a draw that does not pass through the contact: load power is not commanded, the existing contact-welded indication tells the operator to disconnect at the wall, and a welded-or-bypass record is written, latched as the in-service welded-or-bypass outcome is. Where the absolute threshold set at bring-up (DEL-HW-BRING-UP.C23) is declared, a reading at or above it is refused the same way, whatever the stored baseline says, and the stored-baseline comparison applies in addition. With no stored baseline and no declared ceiling, no comparison is made. Emulation tests show: a bypass injection present through a restart and PRG held 2 s is refused at the next switch-on with the disconnect indication and a welded-or-bypass record; a controller reset during the in-service judgement, then PRG held 2 s and the power key, is refused likewise; with the newest start-log entry corrupted and the bypass injection present, the switch-on is still refused against the previous verifying baseline; holding PRG for 2 s on a refusal before any restart leaves the indication showing, writes no acknowledgement record and does not command load power; a refusal leaves the stored baseline unchanged; a contact-open reading within the trip of the stored baseline switches on; with no stored baseline, a reading at or above a declared ceiling is refused; with a declared ceiling and an accepted stored baseline, a reading under the trip over that baseline but at or above the ceiling is refused; a refusal followed by the injection being cleared and then, in separate runs, a controller reset and a mains removal with flash retained comes up still latched, with load power not commanded, until PRG is held for 2 s, whereas a weld found by the switch-on weld check, taken through the same two restarts with its injection cleared, comes up unlatched; and a first start with no stored baseline and no declared ceiling switches on.
void test_with_no_stored_baseline_and_no_declared_ceiling_no_comparison_is_made(void)
{
    supply.bypass_ma = 400;
    press_power();
    run_until(SWITCH_ON_READY, 5000u);
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(0u, fault_entries());
    TEST_ASSERT_EQUAL_UINT32(1u, logged_count(NV_STORE_START_LOG, 4u));
}

int main(void)
{
    UNITY_BEGIN();
    RUN_TEST(test_standby_is_held_with_no_press);
    RUN_TEST(test_a_key_held_when_it_comes_up_is_not_a_press);
    RUN_TEST(test_contact_bounce_and_other_keys_are_not_a_press);
    RUN_TEST(test_coming_up_again_inside_the_sequence_is_standby);
    RUN_TEST(test_the_press_runs_the_sequence_in_order);
    RUN_TEST(test_a_pulse_is_five_cycles_at_50_hz);
    RUN_TEST(test_a_pulse_is_five_cycles_at_60_hz);
    RUN_TEST(test_an_open_coffee_heater_is_confirmed_by_the_steam_heater);
    RUN_TEST(test_no_draw_releases_load_power_and_never_shows_ready);
    RUN_TEST(test_a_rise_of_exactly_one_amp_confirms_and_less_does_not);
    RUN_TEST(test_a_casting_not_established_or_at_its_trip_point_is_not_pulsed);
    RUN_TEST(test_a_casting_lost_after_its_open_pulse_is_not_pulsed_to_confirm);
    RUN_TEST(test_a_casting_lost_during_the_quiet_wait_is_not_pulsed_open);
    RUN_TEST(test_a_heater_not_pulsed_open_does_not_confirm);
    RUN_TEST(test_load_power_is_never_commanded_without_a_passed_open_check);
    RUN_TEST(test_the_settle_runs_from_the_first_edge_not_from_the_pass_that_commanded_it);
    RUN_TEST(test_the_post_close_reading_is_compared_with_the_contact_open_one);
    RUN_TEST(test_a_step_of_50_ma_after_load_power_is_made_is_a_load_drawing_and_49_is_not);
    RUN_TEST(test_a_step_of_50_ma_after_a_confirming_draw_is_a_load_drawing_and_49_is_not);
    RUN_TEST(test_the_repeat_reading_waits_the_quiet_interval_from_the_confirming_heaters_switch_off);
    RUN_TEST(test_a_confirming_heater_still_conducting_one_crossing_after_switch_off_is_not_a_load_drawing);
    RUN_TEST(test_a_load_found_after_a_confirming_draw_stays_held_and_is_found_again_at_the_next_switch_on);
    RUN_TEST(test_a_repeat_reading_that_cannot_be_had_does_not_show_ready);
    RUN_TEST(test_a_reading_that_cannot_be_trusted_ends_short_of_ready);
    RUN_TEST(test_edges_lost_during_a_pulse_leave_no_heater_on);
    RUN_TEST(test_a_refused_heater_command_ends_the_checks);
    RUN_TEST(test_unconfirmed_load_power_is_released_and_the_whole_sequence_runs_again_every_30_s);
    RUN_TEST(test_the_report_comes_after_10_minutes_from_the_first_release_and_ends_the_retries);
    RUN_TEST(test_a_retry_that_confirms_ends_in_ready_and_a_fresh_press_restarts_the_ten_minutes);
    RUN_TEST(test_confirmed_load_power_is_kept_across_several_retry_intervals);
    RUN_TEST(test_each_pass_under_load_power_raises_the_proof_of_life_once);
    RUN_TEST(test_no_edge_is_produced_without_a_pass);
    RUN_TEST(test_checking_is_shown_from_the_table_while_the_sequence_runs);
    RUN_TEST(test_ready_is_shown_from_the_table_and_sounds_once);
    RUN_TEST(test_the_renderer_follows_a_repeating_sound_and_a_rhythm_from_the_table);
    RUN_TEST(test_the_highest_ranked_active_condition_alone_reaches_the_keys_and_buzzer);
    RUN_TEST(test_a_higher_ranked_condition_arriving_takes_over_whatever_its_place_in_the_list);
    RUN_TEST(test_a_welded_contact_is_found_before_load_power_and_shown_as_disconnect);
    RUN_TEST(test_a_weld_is_found_by_the_steam_heater_when_the_coffee_casting_may_not_be_pulsed);
    RUN_TEST(test_the_next_press_after_the_weld_is_gone_runs_through_to_ready);
    RUN_TEST(test_the_welded_latch_stays_until_a_controller_reset_and_the_press_after_it_runs_to_ready);
    RUN_TEST(test_a_weld_appearing_in_the_retry_wait_is_found_by_the_retry_and_latched);
    RUN_TEST(test_a_power_press_silences_the_buzzer_and_nothing_else_and_the_service_key_does_nothing);
    RUN_TEST(test_the_press_that_found_the_weld_does_not_silence_it);
    RUN_TEST(test_a_reset_drops_to_standby_and_the_next_press_finds_the_weld_again);
    RUN_TEST(test_the_renderers_silence_lasts_until_the_condition_changes);
    RUN_TEST(test_a_heater_not_pulsed_open_that_draws_on_confirmation_ends_in_checks_cannot_run);
    RUN_TEST(test_a_heater_pulsed_open_that_draws_on_confirmation_confirms_whatever_the_other_does);
    RUN_TEST(test_the_unchecked_pass_pulses_no_heater_that_may_not_be_pulsed);
    RUN_TEST(test_a_weld_found_by_one_heater_wins_over_a_heater_not_established_that_would_also_draw);
    RUN_TEST(test_an_unchecked_heater_drawing_on_a_retry_ends_in_checks_cannot_run_and_is_not_retried_again);
    RUN_TEST(test_a_reading_in_doubt_after_load_power_is_commanded_releases_it_and_is_not_retried);
    RUN_TEST(test_a_reading_failed_once_the_machine_is_ready_is_not_doubt);
    RUN_TEST(test_a_refused_load_output_ends_the_checks_before_anything_is_pulsed_or_commanded);
    RUN_TEST(test_a_refused_all_off_after_a_confirming_draw_releases_load_power);
    RUN_TEST(test_the_checks_run_again_at_every_switch_on_and_on_every_retry);
    RUN_TEST(test_the_power_key_returns_every_checking_state_to_standby);
    RUN_TEST(test_the_power_key_returns_ready_to_standby_and_the_next_press_checks_for_a_weld_first);
    RUN_TEST(test_the_power_key_in_the_retry_wait_cancels_the_retries_and_restarts_the_ten_minutes);
    RUN_TEST(test_the_power_key_returns_load_power_not_confirmed_to_standby);
    RUN_TEST(test_the_power_key_returns_checks_cannot_run_to_standby);
    RUN_TEST(test_the_power_key_does_nothing_in_a_load_drawing_and_its_press_is_not_kept);
    RUN_TEST(test_the_service_key_held_two_seconds_acknowledges_a_load_drawing_and_less_does_not);
    RUN_TEST(test_a_service_key_held_when_the_load_drawing_appears_must_be_released_and_held_again);
    RUN_TEST(test_one_open_sample_as_the_load_drawing_is_shown_is_not_a_release);
    RUN_TEST(test_a_service_key_pressed_during_the_checks_counts_only_from_when_the_load_drawing_is_shown);
    RUN_TEST(test_a_power_press_not_yet_settled_when_the_load_drawing_is_acknowledged_does_not_start_a_run);
    RUN_TEST(test_the_service_key_never_acknowledges_a_welded_contact);
    RUN_TEST(test_a_rise_at_or_above_the_trip_is_found_in_service_and_one_below_it_is_not);
    RUN_TEST(test_a_draw_is_three_windows_in_a_row_and_two_then_a_clear_one_is_not);
    RUN_TEST(test_edges_gone_by_unwatched_are_one_window_not_several);
    RUN_TEST(test_windows_counted_before_the_power_key_do_not_carry_into_the_next_switch_on);
    RUN_TEST(test_the_baseline_is_the_switch_ons_after_an_hour_of_keeping_load_power);
    RUN_TEST(test_a_single_half_cycle_across_a_window_edge_with_the_edges_lagging_is_not_a_draw);
    RUN_TEST(test_the_channels_calibration_state_at_the_detection_is_kept);
    RUN_TEST(test_a_draw_found_in_service_waits_for_the_service_key_and_ignores_the_power_key);
    RUN_TEST(test_a_reading_not_valid_while_load_power_is_kept_releases_it_without_counting_a_draw);
    RUN_TEST(test_the_detection_pass_ends_the_edges_and_nothing_commands_load_power_until_acknowledged);
    RUN_TEST(test_a_draw_that_clears_unacknowledged_keeps_load_power_off_past_every_retry_for_ten_minutes);
    RUN_TEST(test_release_commands_every_load_off_whichever_were_on_and_keeps_them_off);
    RUN_TEST(test_all_three_judged_windows_are_read_and_only_three_showing_the_draw_is_welded_or_bypass);
    RUN_TEST(test_the_judged_windows_are_held_to_the_contact_open_reading_not_the_closed_one);
    RUN_TEST(test_the_judged_windows_start_once_more_than_200_ms_have_passed_since_the_detection);
    RUN_TEST(test_welded_or_bypass_is_found_in_service_and_is_left_by_no_key_nor_by_what_happens_after);
    RUN_TEST(test_a_power_press_not_yet_settled_when_the_judgement_ends_does_not_silence_the_outcome);
    RUN_TEST(test_neither_key_does_anything_during_the_settle_or_the_judgement);
    RUN_TEST(test_a_reading_lost_in_the_settle_or_in_any_judged_window_leaves_the_load_drawing);
    RUN_TEST(test_edges_lost_for_more_than_25_ms_in_the_settle_or_the_judgement_leave_the_load_drawing);
    RUN_TEST(test_a_reference_lost_while_ready_releases_load_power_after_25_ms_and_not_before);
    RUN_TEST(test_a_reference_lost_while_ready_ends_the_edges_within_a_step_of_the_25_ms);
    RUN_TEST(test_one_missed_edge_while_ready_is_not_a_lost_reference);
    RUN_TEST(test_a_lost_reference_is_left_by_the_power_key_only_and_the_next_press_cannot_pass);
    RUN_TEST(test_windows_showing_a_draw_short_of_three_then_a_lost_reference_are_not_a_load_drawing);
    RUN_TEST(test_load_power_not_confirmed_writes_one_record_when_it_is_reported_and_not_at_each_retry);
    RUN_TEST(test_checks_that_cannot_run_write_one_record_found_at_switch_on_with_no_reading);
    RUN_TEST(test_checks_that_cannot_run_in_service_write_one_record_found_in_service);
    RUN_TEST(test_a_load_drawing_found_at_switch_on_writes_one_record_of_the_reading_and_the_baseline);
    RUN_TEST(test_a_draw_found_in_service_is_recorded_when_load_power_is_released_and_its_judgement_adds_none);
    RUN_TEST(test_a_weld_found_by_the_switch_on_weld_check_writes_its_own_condition);
    RUN_TEST(test_welded_or_bypass_found_in_service_writes_its_own_record_after_the_draws);
    RUN_TEST(test_a_write_forced_to_fail_changes_neither_the_safe_state_nor_what_the_panel_shows);
    RUN_TEST(test_a_controller_reset_during_the_settle_or_the_judgement_leaves_the_draw_record_in_the_log);
    RUN_TEST(test_a_start_that_restores_a_latched_fault_adds_no_entry);
    RUN_TEST(test_a_passing_switch_on_stores_the_baseline_it_accepted_and_it_is_the_last_accepted);
    RUN_TEST(test_a_switch_on_that_fails_or_cannot_run_its_checks_adds_no_baseline);
    RUN_TEST(test_two_passing_switch_ons_in_one_start_store_two_baselines_and_the_later_stands);
    RUN_TEST(test_no_start_log_entry_is_programmed_while_any_load_is_commanded_on_and_the_baseline_is_with_load_power_kept);
    RUN_TEST(test_a_passing_switch_on_with_the_start_log_full_runs_on_and_the_baseline_is_written_when_the_erase_completes);
    RUN_TEST(test_a_load_the_seam_could_not_command_off_blocks_the_start_log_whatever_the_switch_on_flags_say);
    RUN_TEST(test_a_load_drawing_found_at_switch_on_comes_back_at_start_after_a_reset_and_a_loss_of_mains_whatever_became_of_its_cause);
    RUN_TEST(test_a_load_drawing_found_in_service_comes_back_at_start_until_the_service_key_is_held);
    RUN_TEST(test_a_newest_entry_that_does_not_verify_comes_up_as_a_load_drawing_and_one_that_is_no_such_fault_latches_nothing);
    RUN_TEST(test_a_failed_acknowledgement_write_returns_to_standby_and_the_fault_comes_back_latched);
    RUN_TEST(test_a_weld_found_by_the_switch_on_weld_check_is_recorded_and_not_latched);
    RUN_TEST(test_a_welded_or_bypass_outcome_found_in_service_survives_restarts_and_is_released_only_by_the_service_key_held);
    RUN_TEST(test_the_service_key_counts_only_from_a_release_and_only_at_2_s_and_nothing_else_acknowledges);
    RUN_TEST(test_a_restored_fault_shows_its_table_entry_and_names_the_key_to_hold);
    RUN_TEST(test_a_contact_open_reading_over_the_stored_baseline_by_the_trip_is_refused_and_one_within_it_switches_on);
    RUN_TEST(test_a_refusal_before_any_restart_is_left_by_no_key_and_a_start_after_it_is_released_by_the_service_key_alone);
    RUN_TEST(test_a_bypass_present_through_a_restart_and_an_acknowledgement_is_refused_at_the_next_switch_on);
    RUN_TEST(test_a_reset_during_the_judgement_of_a_bypass_draw_is_refused_at_the_switch_on_after_the_service_key);
    RUN_TEST(test_a_corrupted_newest_baseline_is_skipped_and_the_previous_verifying_one_judges_the_refusal);
    RUN_TEST(test_with_no_stored_baseline_and_no_declared_ceiling_no_comparison_is_made);
    return UNITY_END();
}
