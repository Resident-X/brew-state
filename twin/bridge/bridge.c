/*
 * Closed-loop host bridge for the machine twin.  PROVISIONAL.
 *
 * Runs the firmware's brew control law, its steam control law and its
 * estimator against the thermoblock plant model, through the same simulated
 * hardware seam the firmware's own host exercises use, and prints one JSON line
 * of state per publish interval on stdout while reading commands on stdin.  The
 * arrangement follows the closed loops in firmware/src/app/native/steam_draw.c
 * and cross_tier_draw.c and firmware/test/test_steam_control: the laws see the
 * machine only through hw_sensor_read, and the machine moves only under the
 * levels the laws wrote with hw_output_set.
 *
 * The line format below is a stand-in until the protocol increment specifies
 * how the real firmware publishes its state.  It carries three groups:
 *   "seen"  what the control laws read through the seam this tick
 *           (the only values the real machine could know),
 *   "est"   what the estimator reconstructed,
 *   "cmd"   what the laws drove onto the output channels,
 *   "truth" plant quantities no sensor reports; a diagnostic that consumers
 *           must not present as a measurement.
 *
 * Usage: bridge <params> <limits> <tolerance> <pump-trim> <steam-declaration>
 *               [--speed X] [--publish-ms N] [--seconds S] [--start-on] [--settle S] [--brew-rate ML_S]
 *               [--hot-water-rate ML_S]
 * Commands on stdin, one per line: power_on power_off brew_start brew_stop
 * steam_on steam_off hot_water_on hot_water_off quit.
 */
/* The monotonic clock (clock_gettime, CLOCK_MONOTONIC) is POSIX, which a strict C standard hides unless asked for. */
#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <math.h>
#include <poll.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "control.h"
#include "delivery_profile.h"
#include "delivery_tolerance.h"
#include "estimator_limits.h"
#include "hw_sim.h"
#include "plant_model.h"
#include "pump_trim_declaration.h"
#include "steam_control.h"
#include "steam_control_declaration.h"

#define TICK_MS CONTROL_STEP_INTERVAL_MS
#define DEFAULT_PUBLISH_MS 50u
#define BREW_TARGET_C 93.0f
#define BREW_COURSE_MS 25000u
#define HOT_WATER_COURSE_MS 120000u
#define STEAM_DRAW_ML_PER_S 1.0f

typedef struct {
    plant_parameters_t parameters;
    plant_parameter_budget_t budget;
    estimator_limits_t limits;
    delivery_tolerance_t tolerance;
    pump_trim_declaration_t pump_trim;
    steam_control_declaration_t steam_declaration;
} description_t;

static description_t description;
static plant_model_t machine;
static control_state_t brew_loop;
static steam_control_state_t steam_loop;

static bool powered;
static bool wand_open;
static bool hot_water_knob;
static bool have_active_point;
static plant_delivery_point_t active_point;
static uint32_t sim_millis;

/*
 * Figures the bridge works out itself; the firmware holds none of them.  They are
 * published under "derived" so a consumer can see that.  A shot's volume is the
 * flow the seam gave the law integrated while a course runs, and its time is the
 * ticks the course has run; the firmware tracks neither (its end-by-volume
 * condition is unimplemented and its elapsed count restarts with each course).
 * Warm-up progress is how far the estimator's outlet temperature (brew) or the
 * measured steam casing temperature has come from its value at power-on towards
 * a threshold the firmware does hold: the brew target less its declared band,
 * and the steam declaration's ready temperature.  The firmware has the
 * thresholds but no progress measure and no ready flag.
 */
static bool have_delivery;
static float delivery_ml;
static uint32_t delivery_ms;
static bool start_known;
static float start_est_c;
static float start_steam_c;
static float brew_rate_ml_per_s = 1.5f;
static float hot_water_rate_ml_per_s = 1.5f;

static char *read_file(const char *path, size_t *length)
{
    FILE *file = fopen(path, "rb");
    if (file == NULL) {
        (void)fprintf(stderr, "bridge: cannot open %s: %s\n", path, strerror(errno));
        return NULL;
    }
    size_t capacity = 4096u;
    size_t used = 0u;
    char *text = malloc(capacity);
    while (text != NULL) {
        const size_t got = fread(text + used, 1u, capacity - used, file);
        used += got;
        if (used < capacity) {
            break;
        }
        capacity *= 2u;
        char *grown = realloc(text, capacity);
        if (grown == NULL) {
            free(text);
            text = NULL;
        } else {
            text = grown;
        }
    }
    (void)fclose(file);
    *length = used;
    return text;
}

static bool load_description(const char *const *paths)
{
    size_t length = 0u;
    char *text = read_file(paths[0], &length);
    if (text == NULL) {
        return false;
    }
    plant_parameter_error_t perror;
    bool ok = plant_parameters_load(text, length, &description.parameters, &perror) &&
              plant_parameter_budget_load(text, length, &description.budget, &perror);
    free(text);
    if (!ok) {
        (void)fprintf(stderr, "bridge: parameter description refused: %s (fault %d)\n",
                      perror.parameter, (int)perror.fault);
        return false;
    }

    text = read_file(paths[1], &length);
    if (text == NULL) {
        return false;
    }
    estimator_limits_error_t lerror;
    ok = estimator_limits_load(text, length, &description.limits, &lerror);
    free(text);
    if (!ok) {
        (void)fprintf(stderr, "bridge: limits declaration refused: %s (fault %d)\n", lerror.name,
                      (int)lerror.fault);
        return false;
    }

    text = read_file(paths[2], &length);
    if (text == NULL) {
        return false;
    }
    delivery_tolerance_error_t terror;
    ok = delivery_tolerance_load(text, length, &description.tolerance, &terror);
    free(text);
    if (!ok) {
        (void)fprintf(stderr, "bridge: tolerance declaration refused: %s (fault %d)\n",
                      terror.name, (int)terror.fault);
        return false;
    }

    text = read_file(paths[3], &length);
    if (text == NULL) {
        return false;
    }
    pump_trim_declaration_error_t uerror;
    ok = pump_trim_declaration_load(text, length, &description.pump_trim, &uerror);
    free(text);
    if (!ok) {
        (void)fprintf(stderr, "bridge: pump trim declaration refused: %s (fault %d)\n",
                      uerror.name, (int)uerror.fault);
        return false;
    }

    text = read_file(paths[4], &length);
    if (text == NULL) {
        return false;
    }
    steam_control_declaration_error_t serror;
    ok = steam_control_declaration_load(text, length, &description.steam_declaration, &serror);
    free(text);
    if (!ok) {
        (void)fprintf(stderr, "bridge: steam control declaration refused: %s (fault %d)\n",
                      serror.name, (int)serror.fault);
        return false;
    }
    return true;
}

static void event(const char *command, bool ok, const char *note)
{
    (void)printf("{\"event\":\"ack\",\"command\":\"%s\",\"ok\":%s,\"note\":\"%s\"}\n", command,
                 ok ? "true" : "false", note);
    (void)fflush(stdout);
}

/* A reading in the seam's thousandths, as the firmware's own closed loops state one. */
static int32_t milli_of(float value)
{
    const float milli = value * 1000.0f;
    if (!(milli > -2.0e9f)) {
        return -2000000000;
    }
    if (milli > 2.0e9f) {
        return 2000000000;
    }
    return (int32_t)lroundf(milli);
}

static float quantity(plant_quantity_t which)
{
    float value = 0.0f;
    if (!plant_model_quantity(&machine, which, &value)) {
        return NAN;
    }
    return value;
}

/*
 * What each channel the machine carries presents to the laws: the plant's
 * quantity in the seam's thousandths, ideal sensors with no noise or lag (the
 * seam has no sensor model beyond this, as in the firmware's own closed loops).
 * The brew pressure channel is fed so the estimator sees every channel the
 * controller carries; the control laws read the steam one.
 */
static void stand_the_readings_up(void)
{
    hw_sim_set_sensor(HW_SENSOR_BREW_TEMPERATURE, HW_READING_VALID,
                      milli_of(quantity(PLANT_QUANTITY_BREW_TEMPERATURE_C)));
    hw_sim_set_sensor(HW_SENSOR_STEAM_TEMPERATURE, HW_READING_VALID,
                      milli_of(quantity(PLANT_QUANTITY_STEAM_TEMPERATURE_C)));
    hw_sim_set_sensor(HW_SENSOR_BREW_PRESSURE, HW_READING_VALID,
                      milli_of(quantity(PLANT_QUANTITY_BREW_PRESSURE_BAR)));
    hw_sim_set_sensor(HW_SENSOR_STEAM_PRESSURE, HW_READING_VALID,
                      milli_of(quantity(PLANT_QUANTITY_STEAM_PRESSURE_BAR)));
    hw_sim_set_sensor(HW_SENSOR_FLOW, HW_READING_VALID,
                      milli_of(quantity(PLANT_QUANTITY_BREW_FLOW_ML_PER_S)));
    hw_sim_set_sensor(HW_SENSOR_STEAM_KNOB, HW_READING_VALID,
                      wand_open ? HW_READING_DISCRETE_SET : HW_READING_DISCRETE_CLEAR);
}

static bool bring_the_laws_up(void)
{
    if (!control_init(&brew_loop, &description.parameters, &description.budget,
                      &description.limits, &description.tolerance, &description.pump_trim)) {
        (void)fprintf(stderr, "bridge: the brew control path could not be brought up\n");
        return false;
    }
    if (!control_command_temperature(&brew_loop, BREW_TARGET_C)) {
        (void)fprintf(stderr, "bridge: the brew target was refused\n");
        return false;
    }
    if (!steam_control_init(&steam_loop, &description.limits, &description.steam_declaration,
                            &description.parameters, &description.budget)) {
        (void)fprintf(stderr, "bridge: the steam control path could not be brought up\n");
        return false;
    }
    return true;
}

static bool start_course(plant_delivery_point_t point, float rate, uint32_t course_ms,
                         const char *name)
{
    const delivery_profile_point_t points[] = {{0u, 0.0f}, {1000u, rate}, {course_ms, rate}};
    const delivery_end_condition_t end = {.quantity = DELIVERY_END_ELAPSED_MILLIS,
                                          .elapsed_millis = course_ms};
    delivery_profile_t profile;
    control_admission_t admission = {CONTROL_ADMISSION_OK, 0.0f, 0.0f, 0u};

    if (!powered) {
        event(name, false, "machine is off");
        return false;
    }
    if (!delivery_profile_init(&profile, points, 3u, end, point)) {
        event(name, false, "course refused by delivery_profile_init");
        return false;
    }
    if (!control_command_delivery_reporting(&brew_loop, &profile, &admission)) {
        char note[96];
        (void)snprintf(note, sizeof(note), "admission bound %d refused the course",
                       (int)admission.bound);
        event(name, false, note);
        return false;
    }
    have_active_point = true;
    active_point = point;
    have_delivery = true;
    delivery_ml = 0.0f;
    delivery_ms = 0u;
    event(name, true, "course commanded");
    return true;
}

static void stop_course(plant_delivery_point_t point, const char *name)
{
    /* The control path has no abort: a course that ends at once replaces the running one. */
    const delivery_profile_point_t points[] = {{0u, 0.0f}, {TICK_MS, 0.0f}};
    const delivery_end_condition_t end = {.quantity = DELIVERY_END_ELAPSED_MILLIS,
                                          .elapsed_millis = TICK_MS};
    delivery_profile_t profile;

    if (!powered || !have_active_point || active_point != point) {
        event(name, true, "nothing of that kind running");
        return;
    }
    if (!delivery_profile_init(&profile, points, 2u, end, point) ||
        !control_command_delivery(&brew_loop, &profile)) {
        event(name, false, "stop course refused");
        return;
    }
    event(name, true, "stop course commanded");
}

static void power(bool on)
{
    if (on == powered) {
        event(on ? "power_on" : "power_off", true, "already so");
        return;
    }
    if (on) {
        if (!bring_the_laws_up()) {
            event("power_on", false, "control paths could not be brought up");
            return;
        }
        powered = true;
        start_known = false;
        start_steam_c = (float)hw_sensor_read(HW_SENSOR_STEAM_TEMPERATURE).value_milli / 1000.0f;
    } else {
        powered = false;
        have_active_point = false;
    }
    event(on ? "power_on" : "power_off", true, "done");
}

static void command(const char *line)
{
    if (strcmp(line, "power_on") == 0) {
        power(true);
    } else if (strcmp(line, "power_off") == 0) {
        power(false);
    } else if (strcmp(line, "brew_start") == 0) {
        (void)start_course(PLANT_DELIVERY_POINT_GROUP, brew_rate_ml_per_s, BREW_COURSE_MS,
                           "brew_start");
    } else if (strcmp(line, "brew_stop") == 0) {
        stop_course(PLANT_DELIVERY_POINT_GROUP, "brew_stop");
    } else if (strcmp(line, "hot_water_on") == 0) {
        if (start_course(PLANT_DELIVERY_POINT_HOT_WATER_SPOUT, hot_water_rate_ml_per_s,
                         HOT_WATER_COURSE_MS, "hot_water_on")) {
            hot_water_knob = true;
        }
    } else if (strcmp(line, "hot_water_off") == 0) {
        hot_water_knob = false;
        stop_course(PLANT_DELIVERY_POINT_HOT_WATER_SPOUT, "hot_water_off");
    } else if (strcmp(line, "steam_on") == 0) {
        wand_open = true;
        event("steam_on", true, "wand open");
    } else if (strcmp(line, "steam_off") == 0) {
        wand_open = false;
        event("steam_off", true, "wand closed");
    } else if (line[0] != '\0') {
        event("unknown", false, "not a command");
    }
}

static void json_number(const char *key, float value, bool last)
{
    if (isfinite(value)) {
        (void)printf("\"%s\":%.6g%s", key, (double)value, last ? "" : ",");
    } else {
        (void)printf("\"%s\":null%s", key, last ? "" : ",");
    }
}

static float level(hw_output_channel_t channel)
{
    return (float)hw_sim_output(channel) / (float)ACTUATION_FULL_SCALE;
}

static float seen(hw_sensor_channel_t channel, bool *valid)
{
    const hw_reading_t reading = hw_sensor_read(channel);
    *valid = reading.status == HW_READING_VALID;
    return (float)reading.value_milli / 1000.0f;
}

static float progress(float now, float start, float threshold)
{
    if (!isfinite(now) || !(threshold > start)) {
        return NAN;
    }
    const float fraction = (now - start) / (threshold - start);
    return fraction < 0.0f ? 0.0f : (fraction > 1.0f ? 1.0f : fraction);
}

/* The bridge's own figures, as the body of the "derived" object. */
static void publish_derived(bool brewing, bool drawing, float estimated_c)
{
    const char *state = "off";

    const float steam_c = (float)hw_sensor_read(HW_SENSOR_STEAM_TEMPERATURE).value_milli / 1000.0f;
    const float coffee_ready =
        powered && start_known
            ? progress(estimated_c, start_est_c,
                       BREW_TARGET_C - (float)description.tolerance.brew_temperature_band_milli_c /
                                           1000.0f)
            : NAN;
    const float steam_ready =
        powered ? progress(steam_c, start_steam_c,
                           (float)description.steam_declaration.ready_temperature_milli_c / 1000.0f)
                : NAN;

    if (powered) {
        if (brew_loop.faulted) {
            state = "fault";
        } else if (brewing && have_active_point &&
                   active_point == PLANT_DELIVERY_POINT_HOT_WATER_SPOUT) {
            state = "hot_water";
        } else if (brewing) {
            state = "brewing";
        } else if (drawing) {
            state = "steaming";
        } else if (coffee_ready >= 1.0f && steam_ready >= 1.0f) {
            state = "ready";
        } else {
            state = "heating";
        }
    }
    (void)printf("\"machine_state\":\"%s\"", state);
    if (have_delivery) {
        (void)printf(",\"delivery\":{");
        json_number("volume_ml", delivery_ml, false);
        json_number("time_s", (float)delivery_ms / 1000.0f, true);
        (void)printf("}");
    }
    if (isfinite(coffee_ready) || isfinite(steam_ready)) {
        (void)printf(",\"ready\":{");
        if (isfinite(coffee_ready)) {
            json_number("coffee", coffee_ready, !isfinite(steam_ready));
        }
        if (isfinite(steam_ready)) {
            json_number("steam", steam_ready, true);
        }
        (void)printf("}");
    }
}

static void publish(void)
{
    bool ok = false;
    float estimated_c = NAN;
    bool brewing = false;
    bool drawing = false;

    (void)printf("{\"t\":%.3f,\"powered\":%s,", (double)sim_millis / 1000.0,
                 powered ? "true" : "false");

    if (powered) {
        float value = 0.0f;
        if (estimator_state(&brew_loop.estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &value)) {
            estimated_c = value;
        }
        brewing = control_delivery_running(&brew_loop);
        (void)steam_control_drawing(&steam_loop, &drawing);
    }

    (void)printf("\"brewing\":%s,\"hot_water\":%s,\"steam_drawing\":%s,",
                 brewing && have_active_point && active_point == PLANT_DELIVERY_POINT_GROUP
                     ? "true"
                     : "false",
                 brewing && have_active_point &&
                         active_point == PLANT_DELIVERY_POINT_HOT_WATER_SPOUT
                     ? "true"
                     : "false",
                 drawing ? "true" : "false");

    (void)printf("\"seen\":{");
    json_number("brew_c", seen(HW_SENSOR_BREW_TEMPERATURE, &ok), false);
    json_number("steam_c", seen(HW_SENSOR_STEAM_TEMPERATURE, &ok), false);
    json_number("brew_bar", seen(HW_SENSOR_BREW_PRESSURE, &ok), false);
    json_number("steam_bar", seen(HW_SENSOR_STEAM_PRESSURE, &ok), false);
    json_number("flow_ml_s", seen(HW_SENSOR_FLOW, &ok), false);
    (void)printf("\"steam_knob\":%s,\"hot_water_knob\":%s},",
                 hw_sensor_read(HW_SENSOR_STEAM_KNOB).value_milli == HW_READING_DISCRETE_SET
                     ? "true"
                     : "false",
                 hot_water_knob ? "true" : "false");

    (void)printf("\"est\":{");
    json_number("brew_c", estimated_c, true);
    (void)printf("},\"cmd\":{");
    json_number("heater_coffee", level(ACTUATION_CHANNEL_BREW_HEATER), false);
    json_number("heater_steam", level(ACTUATION_CHANNEL_STEAM_HEATER), false);
    json_number("pump_coffee", level(ACTUATION_CHANNEL_PUMP), false);
    json_number("pump_steam", level(ACTUATION_CHANNEL_STEAM_PUMP), true);
    (void)printf("},\"derived\":{");
    publish_derived(brewing, drawing, estimated_c);
    (void)printf("},\"truth\":{");
    json_number("brew_c", quantity(PLANT_QUANTITY_BREW_TEMPERATURE_C), false);
    json_number("steam_c", quantity(PLANT_QUANTITY_STEAM_TEMPERATURE_C), false);
    json_number("brew_bar", quantity(PLANT_QUANTITY_BREW_PRESSURE_BAR), false);
    json_number("steam_bar", quantity(PLANT_QUANTITY_STEAM_PRESSURE_BAR), false);
    json_number("brew_flow_ml_s", quantity(PLANT_QUANTITY_BREW_FLOW_ML_PER_S), false);
    json_number("steam_draw_ml_s", quantity(PLANT_QUANTITY_STEAM_DRAW_ML_PER_S), false);
    json_number("steam_superheat_k", quantity(PLANT_QUANTITY_STEAM_OUTLET_SUPERHEAT_K), true);
    (void)printf("}}\n");
    (void)fflush(stdout);
}

/* One tick: publish readings, step the laws, advance the machine under what they drove. */
static bool tick(void)
{
    plant_actuation_t driven = {{0u}};

    stand_the_readings_up();
    hw_sim_advance_millis(TICK_MS);

    if (powered) {
        const control_step_result_t brew = control_step(&brew_loop);
        const steam_control_step_result_t steam = steam_control_step(&steam_loop);
        if (brew == CONTROL_STEP_SENSOR_INVALID || brew == CONTROL_STEP_OUTPUT_REFUSED ||
            brew == CONTROL_STEP_FAULT_LATCHED || steam != STEAM_CONTROL_STEP_ACTUATED) {
            (void)printf("{\"event\":\"step\",\"brew\":%d,\"steam\":%d}\n", (int)brew, (int)steam);
        }
        for (unsigned channel = 0u; channel < (unsigned)ACTUATION_CHANNEL_COUNT; channel++) {
            driven.level_permille[channel] = hw_sim_output((hw_output_channel_t)channel);
        }
    } else {
        for (unsigned channel = 0u; channel < (unsigned)ACTUATION_CHANNEL_COUNT; channel++) {
            (void)hw_output_set((hw_output_channel_t)channel, 0u);
        }
    }

    if (!plant_model_step(&machine, &driven, wand_open ? STEAM_DRAW_ML_PER_S : 0.0f, TICK_MS)) {
        (void)fprintf(stderr, "bridge: the plant refused an interval\n");
        return false;
    }
    if (powered && !start_known) {
        float est = 0.0f;
        if (estimator_state(&brew_loop.estimator, ESTIMATOR_STATE_BREW_TEMPERATURE_C, &est)) {
            start_known = true;
            start_est_c = est;
        }
    }
    if (powered && control_delivery_running(&brew_loop)) {
        delivery_ml += (float)hw_sensor_read(HW_SENSOR_FLOW).value_milli / 1000.0f *
                       ((float)TICK_MS / 1000.0f);
        delivery_ms += TICK_MS;
    }
    sim_millis += TICK_MS;
    return true;
}

static int64_t now_ns(void)
{
    struct timespec spec;
    (void)clock_gettime(CLOCK_MONOTONIC, &spec);
    return (int64_t)spec.tv_sec * 1000000000LL + (int64_t)spec.tv_nsec;
}

/* Returns false when stdin has closed or quit was read. */
static bool read_commands(int timeout_ms)
{
    static char pending[256];
    static size_t used;
    struct pollfd watch = {.fd = 0, .events = POLLIN, .revents = 0};

    if (poll(&watch, 1, timeout_ms) > 0 && (watch.revents & (POLLIN | POLLHUP)) != 0) {
        char chunk[128];
        const ssize_t got = read(0, chunk, sizeof(chunk));
        if (got <= 0) {
            return false;
        }
        for (ssize_t i = 0; i < got; i++) {
            if (chunk[i] == '\n') {
                pending[used] = '\0';
                used = 0u;
                if (strcmp(pending, "quit") == 0) {
                    return false;
                }
                command(pending);
            } else if (chunk[i] != '\r' && used < sizeof(pending) - 1u) {
                pending[used++] = chunk[i];
            }
        }
    }
    return true;
}

int main(int argc, char **argv)
{
    double speed = 1.0;
    uint32_t publish_ms = DEFAULT_PUBLISH_MS;
    double stop_after_s = -1.0;
    bool start_on = false;
    double settle_s = 0.0;

    if (argc < 6) {
        (void)fprintf(stderr,
                      "usage: %s <params> <limits> <tolerance> <pump-trim> <steam-declaration> "
                      "[--speed X] [--publish-ms N] [--seconds S] [--start-on] [--settle S] "
                      "[--brew-rate ML_S] [--hot-water-rate ML_S]\n",
                      argc > 0 ? argv[0] : "bridge");
        return 2;
    }
    for (int i = 6; i < argc; i++) {
        if (strcmp(argv[i], "--speed") == 0 && i + 1 < argc) {
            speed = atof(argv[++i]);
        } else if (strcmp(argv[i], "--publish-ms") == 0 && i + 1 < argc) {
            publish_ms = (uint32_t)atoi(argv[++i]);
        } else if (strcmp(argv[i], "--seconds") == 0 && i + 1 < argc) {
            stop_after_s = atof(argv[++i]);
        } else if (strcmp(argv[i], "--brew-rate") == 0 && i + 1 < argc) {
            brew_rate_ml_per_s = (float)atof(argv[++i]);
        } else if (strcmp(argv[i], "--hot-water-rate") == 0 && i + 1 < argc) {
            hot_water_rate_ml_per_s = (float)atof(argv[++i]);
        } else if (strcmp(argv[i], "--start-on") == 0) {
            start_on = true;
        } else if (strcmp(argv[i], "--settle") == 0 && i + 1 < argc) {
            /* Powered-on simulated seconds run before the first line, not paced. */
            start_on = true;
            settle_s = atof(argv[++i]);
        } else {
            (void)fprintf(stderr, "bridge: unrecognised argument %s\n", argv[i]);
            return 2;
        }
    }
    if (publish_ms < TICK_MS || publish_ms % TICK_MS != 0u || speed < 0.0) {
        (void)fprintf(stderr, "bridge: publish interval must be a multiple of %u ms\n",
                      (unsigned)TICK_MS);
        return 2;
    }

    if (!load_description((const char *const *)&argv[1])) {
        return 1;
    }
    if (!plant_model_init(&machine, &description.parameters)) {
        (void)fprintf(stderr, "bridge: the machine could not be initialised\n");
        return 1;
    }
    hw_sim_reset();
    if (start_on) {
        stand_the_readings_up();
        power(true);
    }
    while ((double)sim_millis / 1000.0 < settle_s) {
        if (!tick()) {
            return 1;
        }
    }
    sim_millis = 0u;

    const int64_t tick_ns = speed > 0.0 ? (int64_t)((double)TICK_MS * 1.0e6 / speed) : 0;
    int64_t due = now_ns();
    uint32_t since_publish = 0u;
    bool running = true;

    publish();
    while (running) {
        if (!tick()) {
            return 1;
        }
        since_publish += TICK_MS;
        if (since_publish >= publish_ms) {
            since_publish = 0u;
            publish();
        }
        if (stop_after_s >= 0.0 && (double)sim_millis / 1000.0 >= stop_after_s) {
            break;
        }
        if (tick_ns > 0) {
            due += tick_ns;
            for (;;) {
                const int64_t wait_ns = due - now_ns();
                if (wait_ns <= 0) {
                    break;
                }
                if (!read_commands((int)((wait_ns + 999999LL) / 1000000LL))) {
                    running = false;
                    break;
                }
            }
        } else if (!read_commands(0)) {
            running = false;
        }
    }
    return 0;
}
