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

#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#include "control.h"
#include "hw_interface.h"
#include "hw_sim.h"
#include "indication_declaration.h"
#include "indication_render.h"
#include "steam_control.h"
#include "switch_on.h"

#define STANDING_MA 55
#define HISTORY 64u
#define PWR_BIT 1u
#define HOLD_MS 100u
#define PULSES_MAX 16u

static indication_table_t table;
static switch_on_t machine;

typedef struct {
    uint32_t channel;
    uint32_t half_cycles; /* crossings that found the pin high */
    bool contact_commanded; /* proof of life had risen by the time it started */
    uint32_t started_ms;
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
    hw_reading_status_t reading_status;
    int32_t history[HISTORY];
    uint32_t halves;
    int32_t conducting_ma;
    uint32_t rises;
    uint32_t last_rise_ms;
    uint32_t first_rise_ms;
    uint32_t longest_gap_ms;
    bool rose_with_a_load_on;
    pulse_t pulses[PULSES_MAX];
    uint32_t pulse_count;
    bool pin[2];
    uint32_t reads;
    uint32_t read_cycles[64];
    uint32_t read_ms[64];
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

    int32_t current = STANDING_MA;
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
        } else if (supply.now_ms - supply.last_rise_ms > supply.longest_gap_ms) {
            supply.longest_gap_ms = supply.now_ms - supply.last_rise_ms;
        }
        supply.rises = rises;
        supply.last_rise_ms = supply.now_ms;
    }
    for (uint32_t heater = 0u; heater < 2u; heater++) {
        const bool high = hw_sim_output((hw_output_channel_t)heater) != 0u;
        if (high && !supply.pin[heater] && supply.pulse_count < PULSES_MAX) {
            TEST_ASSERT_FALSE_MESSAGE(supply.pin[1u - heater], "two heaters driven at once");
            pulse_t *const pulse = &supply.pulses[supply.pulse_count++];
            pulse->channel = heater;
            pulse->half_cycles = 0u;
            pulse->contact_commanded = supply.rises > 0u;
            pulse->started_ms = supply.now_ms;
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

void setUp(void)
{
    static char text[32768];
    indication_declaration_error_t fault;
    FILE *const handle = fopen(REFERENCE_INDICATION_PATH, "rb");

    TEST_ASSERT_NOT_NULL(handle);
    const size_t length = fread(text, 1u, sizeof text, handle);
    (void)fclose(handle);
    TEST_ASSERT_TRUE(indication_declaration_load(text, length, &table, &fault));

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

static void assert_released(void)
{
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_HELD_OFF, machine.state);
    TEST_ASSERT_FALSE(any_load_driven());
    const uint32_t rises = hw_sim_proof_of_life_rises();
    run_ms(500u);
    TEST_ASSERT_EQUAL_UINT32(rises, hw_sim_proof_of_life_rises());
    TEST_ASSERT_FALSE(hw_sim_proof_of_life());
    TEST_ASSERT_FALSE(any_load_driven());
    TEST_ASSERT_EQUAL_INT(INDICATION_CONDITION_CHECKING_OR_RETRYING, machine.render.condition);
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
    run_ms(2000u);

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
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
     * post-close all-off and the confirming reading, all over four cycles. */
    TEST_ASSERT_EQUAL_UINT32(7u, supply.reads);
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
    assert_released();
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
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_HELD_OFF, machine.state);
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
    press_power();
    run_ms(600u);
    castings(20000, 20000);
    run_ms(1500u);
    assert_released();
    for (uint32_t i = 0u; i < supply.pulse_count; i++) {
        TEST_ASSERT_EQUAL_UINT32(0u, supply.pulses[i].channel);
    }
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C1: load power is commanded only after the open pulses: a heater that draws with the contact commanded open, or none that may be pulsed, leaves load power uncommanded
void test_load_power_is_never_commanded_without_a_passed_open_check(void)
{
    supply.welded = true;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(1u, supply.pulse_count);
    assert_released();

    setUp();
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_FAILED, 0);
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_FAILED, 0);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
    TEST_ASSERT_EQUAL_UINT32(0u, supply.pulse_count);
    assert_released();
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
    run_ms(2000u);

    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
    TEST_ASSERT_EQUAL_UINT32(7u, supply.reads);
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
    assert_released();

    setUp();
    supply.off_load_ma = 49;
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_READY, machine.state);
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
        assert_released();
    }

    setUp();
    press_power();
    while (supply.rises == 0u) {
        run_ms(1u);
    }
    supply.reading_status = HW_READING_FAILED;
    run_ms(1000u);
    assert_released();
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
    assert_released();
}

/// SOL-SIMULATED-MACHINE-SWITCHES-ON-TO-READY-ON-A-POWER-KEY-PRESS.C2: A pulse commands one heater with every other load off; a command the seam refuses ends the checks with nothing driven
void test_a_refused_heater_command_ends_the_checks(void)
{
    hw_sim_set_output_channel_refused(ACTUATION_CHANNEL_BREW_HEATER, true);
    press_power();
    run_ms(2000u);
    TEST_ASSERT_EQUAL_INT(SWITCH_ON_HELD_OFF, machine.state);
    TEST_ASSERT_EQUAL_UINT32(0u, hw_sim_proof_of_life_rises());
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
    RUN_TEST(test_a_reading_that_cannot_be_trusted_ends_short_of_ready);
    RUN_TEST(test_edges_lost_during_a_pulse_leave_no_heater_on);
    RUN_TEST(test_a_refused_heater_command_ends_the_checks);
    RUN_TEST(test_each_pass_under_load_power_raises_the_proof_of_life_once);
    RUN_TEST(test_no_edge_is_produced_without_a_pass);
    RUN_TEST(test_checking_is_shown_from_the_table_while_the_sequence_runs);
    RUN_TEST(test_ready_is_shown_from_the_table_and_sounds_once);
    RUN_TEST(test_the_renderer_follows_a_repeating_sound_and_a_rhythm_from_the_table);
    return UNITY_END();
}
