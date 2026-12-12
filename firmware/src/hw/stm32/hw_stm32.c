/*
 * The STM32 HAL-backed implementation of the hardware seam.
 *
 * Naming vendor symbols is exactly this file's job -- it is the translation
 * unit that knows what a HAL handle is, so that no translation unit under
 * src/control ever has to. The encapsulation check exempts src/hw for that
 * reason.
 *
 * This compiles against the STM32H743 the machine's controller selection names.
 * It configures the peripherals the seam uses. Of the clock tree it starts the
 * board's crystal and takes the converter's and the serial port's kernel clocks
 * from it, and leaves the system and bus clocks at the device's reset
 * configuration: which PLL settings are right is settled when the board is
 * brought up. Whether these peripheral
 * settings drive real hardware correctly cannot be established until then.
 *
 * The converter's acquisition settings are the ones the converter resolution and
 * settling record states for the pins sampled here
 * (docs/sunbeam-em7000/converter-resolution-and-settling.md); the emulation tier
 * observes what the built artefact applies and fails when the two disagree.
 *
 * It also sets up the serial port the board's two temperature converters and its
 * mains measurement chip share, with the slow edges and low clock the routed
 * board's signal study asks for. The emulation tier reads the edge and clock
 * settings the built artefact applies and judges them. Of the three chips on it,
 * only the mains measurement chip is driven here: it is reset and set up at
 * start, and every sample it produces is read on its data-ready signal, so the
 * supply voltage and current channels can each report the root-mean-square of
 * the samples of the 100 ms just elapsed, corrected by the stored calibration.
 */
#include "hw_stm32.h"

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "stm32h7xx_hal.h"

#include "converter_scaling.h"
#include "hw_interface.h"
#include "fault_log.h"
#include "mains_calibration.h"

/*
 * What a channel this board carries no input for is written as, so that such a
 * channel is stated rather than left to the zeroth entry of the table below --
 * which is a real converter input, and would make an unwired channel report the
 * brew casting's temperature under another name.
 */
#define SENSOR_INPUT_NONE 0xFFFFFFFFu

/* Analogue inputs backing the sensor channels, in hw_sensor_channel_t order.
 * Each is the converter input the controller's converter-input map gives for
 * the pin the main board's pin allocation record names for that channel. */
static const uint32_t sensor_adc_channel[HW_SENSOR_CHANNEL_COUNT] = {
    ADC_CHANNEL_10,   /* HW_SENSOR_BREW_TEMPERATURE  -- PC0, NTC_COF */
    ADC_CHANNEL_11,   /* HW_SENSOR_STEAM_TEMPERATURE -- PC1, NTC_STM */
    ADC_CHANNEL_3,    /* HW_SENSOR_BREW_PRESSURE     -- PA6, BREW_AN */
    ADC_CHANNEL_8,    /* HW_SENSOR_STEAM_PRESSURE    -- PC5, STMP_AN */
    /*
     * The main board brings the flow meter in on PB10 as a pulse train for a
     * timer to capture, not as a voltage to convert, so no converter input can
     * back the channel; capturing it is a peripheral this seam's implementation
     * does not configure. The channel is carried with no input behind it and
     * reports that it is absent. Pointing it at a converter input would make it
     * report a number -- whatever an unconnected input floats at -- and a number
     * is exactly what a consumer must not get from an instrument nothing reads.
     */
    SENSOR_INPUT_NONE, /* HW_SENSOR_FLOW */
    /*
     * The steam knob's microswitch is a contact rather than a voltage to
     * convert: the main board brings it in on PE14 as a plain digital input,
     * which is a peripheral this seam's implementation does not configure, so
     * no converter input could back it.
     *
     * So the channel is carried with nothing behind it and reports that it is
     * absent, which is the true statement about this artefact. It is
     * deliberately not reported as a clear contact: a knob that is not turned
     * and a knob nothing is reading are different machines, and a control law
     * told the second was the first would hold a machine ready for a draw it
     * could never be told had begun, with nothing anywhere saying why.
     */
    SENSOR_INPUT_NONE, /* HW_SENSOR_STEAM_KNOB */
    /*
     * The supply voltage and current are not converter inputs either: they are
     * the two channels of the isolated mains measurement chip on the serial
     * port, read below on that chip's data-ready signal.
     */
    SENSOR_INPUT_NONE, /* HW_SENSOR_MAINS_VOLTAGE */
    SENSOR_INPUT_NONE  /* HW_SENSOR_MAINS_CURRENT */
};

/* A port pin, as the board's record names it: the port and the pin on it. */
typedef struct {
    GPIO_TypeDef *port;
    uint16_t pin;
} port_pin_t;

/*
 * The pin each sensor channel's converter input arrives on, in the same order
 * as the table above, so the pins put into analogue mode are the ones the
 * converter inputs above sample. A channel with no input has no pin.
 */
static const port_pin_t sensor_input_pin[HW_SENSOR_CHANNEL_COUNT] = {
    { GPIOC, GPIO_PIN_0 }, /* HW_SENSOR_BREW_TEMPERATURE */
    { GPIOC, GPIO_PIN_1 }, /* HW_SENSOR_STEAM_TEMPERATURE */
    { GPIOA, GPIO_PIN_6 }, /* HW_SENSOR_BREW_PRESSURE */
    { GPIOC, GPIO_PIN_5 }, /* HW_SENSOR_STEAM_PRESSURE */
    { NULL, 0u },          /* HW_SENSOR_FLOW */
    { NULL, 0u },          /* HW_SENSOR_STEAM_KNOB */
    { NULL, 0u },          /* HW_SENSOR_MAINS_VOLTAGE */
    { NULL, 0u }           /* HW_SENSOR_MAINS_CURRENT */
};

/*
 * How an output channel's pin is driven: as a plain output, or by a timer's
 * compare channel brought out on the pin through its alternate function. A
 * timer drive names its timer and channel, so the timer and channel fields of
 * an entry can be held to it.
 */
typedef enum {
    OUTPUT_DRIVE_PLAIN,
    OUTPUT_DRIVE_TIM1_CH1,
    OUTPUT_DRIVE_TIM1_CH2
} output_drive_t;

/* One output channel's line: its pin, how it is driven and, for a timer drive,
 * the timer, the compare channel and the alternate function that brings the
 * channel out on the pin. A plain output names no timer. */
typedef struct {
    GPIO_TypeDef *port;
    uint16_t pin;
    output_drive_t drive;
    TIM_TypeDef *timer;
    uint32_t channel;
    uint32_t alternate;
} output_line_t;

/*
 * The line backing each output channel, in hw_output_channel_t order. Each
 * entry carries its own port, so channels on different ports, driven in
 * different ways, are each stated where they are. Declared unsized so its
 * length is what was actually written rather than what the vocabulary was
 * believed to hold when the table was last edited -- a table declared at the
 * vocabulary's size would let a channel added to the vocabulary and forgotten
 * here pass every check taken over that length, because the length would
 * already agree with itself.
 */
static const output_line_t output_line[] = {
    /* ACTUATION_CHANNEL_BREW_HEATER  -- PD11, HEAT_C_DRV */
    { GPIOD, GPIO_PIN_11, OUTPUT_DRIVE_PLAIN, NULL, 0u, 0u },
    /* ACTUATION_CHANNEL_STEAM_HEATER -- PD12, HEAT_S_DRV */
    { GPIOD, GPIO_PIN_12, OUTPUT_DRIVE_PLAIN, NULL, 0u, 0u },
    /* ACTUATION_CHANNEL_PUMP         -- PA9, PUMP_C_GATE */
    { GPIOA, GPIO_PIN_9, OUTPUT_DRIVE_TIM1_CH2, TIM1, TIM_CHANNEL_2, GPIO_AF1_TIM1 },
    /* ACTUATION_CHANNEL_STEAM_PUMP   -- PA8, PUMP_S_GATE */
    { GPIOA, GPIO_PIN_8, OUTPUT_DRIVE_TIM1_CH1, TIM1, TIM_CHANNEL_1, GPIO_AF1_TIM1 }
};

/* Every channel the vocabulary admits must address a line of its own: the
 * table's own length has to agree with the vocabulary's. */
_Static_assert(sizeof(output_line) / sizeof(output_line[0]) == (size_t)ACTUATION_CHANNEL_COUNT,
               "actuation_channel_map_incomplete: the actuation channel table has fewer "
               "entries than the vocabulary declares");

/*
 * The level each output channel was last commanded at, in parts per thousand
 * of full scale. A plain output can only be on or off, so the level it was
 * commanded at is held here rather than lost at the pin. Volatile, because
 * nothing in this firmware reads it back: it is read from outside, by the
 * emulated plant, and the stores must not be optimised away.
 */
static volatile uint16_t output_commanded_permille[ACTUATION_CHANNEL_COUNT];

/* How long to wait for a conversion before treating the reading as untrustworthy. */
#define ADC_CONVERSION_TIMEOUT_MS 10u

/*
 * The bound on the wait for calibration, as loop iterations rather than as time
 * off the millisecond tick: this many polls of the converter, each followed by
 * this many turns of an empty loop.
 *
 * The maker's longest offset and linearity calibration is 165010 cycles of the
 * converter clock, which at the 1 MHz the converter is clocked at here and the
 * 64 MHz the core runs at from reset is under 10.6 million core cycles. The
 * bound is 50 million turns of the inner loop, each at least one core cycle, so
 * it is more than four times that. What it comes to in time on silicon, and what
 * a faster core clock makes of it, is measured on the board.
 */
#define ADC_CALIBRATION_POLLS 50000u
#define ADC_CALIBRATION_SPINS_PER_POLL 1000u

/* The shortest time allowed between two conversion starts on one channel, and
 * the tick differences that guarantee it: the tick has 1 ms resolution, so one
 * more than the interval, or two starts could be nearly a tick closer. */
#define ADC_REPEAT_INTERVAL_MS 5u
#define ADC_REPEAT_INTERVAL_TICKS (ADC_REPEAT_INTERVAL_MS + 1u)

/*
 * The serial port the two temperature converters and the mains measurement chip
 * share: SPI3, on the pins the main board's pin allocation record gives it, with
 * each chip on a select of its own.
 */
#define SERIAL_BUS SPI3
#define SERIAL_BUS_PINS_PORT GPIOC
#define SERIAL_BUS_PINS (GPIO_PIN_10 | GPIO_PIN_11 | GPIO_PIN_12) /* SCK, MISO, MOSI */
#define SERIAL_BUS_ALTERNATE GPIO_AF6_SPI3

/* The chip selects, each driven high while its chip is not addressed. */
static const port_pin_t serial_bus_select[] = {
    { GPIOD, GPIO_PIN_0 }, /* PT1_CS, the brew-outlet temperature converter */
    { GPIOD, GPIO_PIN_1 }, /* PT2_CS, the steam-outlet temperature converter */
    { GPIOA, GPIO_PIN_15 } /* AMC_CS, the mains measurement chip */
};

/*
 * The port's clock, in megahertz, and the division that makes it from the port's
 * kernel clock, which is the peripheral clock and so the board's crystal. The
 * signal study asks for 4 MHz or lower; dividing by 2 would sit at that limit,
 * where the study finds a temperature converter's read-back marginal, so the
 * division is 4. The prescaler setting is held to the division, and the division
 * and the clock to the crystal the build declares, so none can change alone.
 */
#define SERIAL_BUS_CLOCK_MHZ 2u
#define SERIAL_BUS_DIVISION 4u
#define SERIAL_BUS_PRESCALER SPI_BAUDRATEPRESCALER_4

_Static_assert((2u << (SERIAL_BUS_PRESCALER >> SPI_CFG1_MBR_Pos)) == SERIAL_BUS_DIVISION,
               "serial_bus_prescaler: the prescaler setting does not divide by SERIAL_BUS_DIVISION");
_Static_assert(HSE_VALUE == (unsigned long)SERIAL_BUS_CLOCK_MHZ * 1000000ul * SERIAL_BUS_DIVISION,
               "serial_bus_clock: the crystal over SERIAL_BUS_DIVISION is not SERIAL_BUS_CLOCK_MHZ");

/* Which entry of the select table above addresses the mains measurement chip. */
#define MAINS_CHIP_SELECT 2u

/*
 * The mains measurement chip's own two lines, as the main board's pin
 * allocation record gives them: its data-ready output, which falls when a
 * sample of both channels is ready, and its reset input, held low to reset it.
 */
#define MAINS_DRDY_PORT GPIOC
#define MAINS_DRDY_PIN GPIO_PIN_6
#define MAINS_DRDY_IRQ EXTI9_5_IRQn
#define MAINS_RESET_PORT GPIOC
#define MAINS_RESET_PIN GPIO_PIN_8

/*
 * The lines of the switch-on checks and the operator panel, as the main board's
 * pin allocation record gives them: the proof-of-life output, the zero-crossing
 * input, the five key lines (each also its indicator's sink), the gate of the
 * indicators' shared anode rail and the buzzer.
 */
static const port_pin_t proof_of_life_pin = { GPIOC, GPIO_PIN_7 }; /* POL_OUT */
static const port_pin_t zero_cross_pin = { GPIOA, GPIO_PIN_10 };   /* ZC_IN */
#define ZERO_CROSS_IRQ EXTI15_10_IRQn
static const port_pin_t panel_key_pin[HW_PANEL_KEY_COUNT] = {
    { GPIOE, GPIO_PIN_2 }, /* KEY1, PWR */
    { GPIOE, GPIO_PIN_3 }, /* KEY2, MAN */
    { GPIOE, GPIO_PIN_4 }, /* KEY3, ONE */
    { GPIOE, GPIO_PIN_5 }, /* KEY4, TWO */
    { GPIOE, GPIO_PIN_6 }  /* KEY5, PRG */
};
static const port_pin_t anode_gate_pin = { GPIOB, GPIO_PIN_5 }; /* ANODE_GATE */
static const port_pin_t buzzer_pin = { GPIOB, GPIO_PIN_2 };     /* BUZZER */

/*
 * The shortest phases the main board's interlock drive sees, and how long the
 * key lines are given to settle once the anode rail is off. Each is timed on the
 * core's system timer.
 */
#define PROOF_OF_LIFE_HIGH_US 50u
#define PROOF_OF_LIFE_LOW_US 100u
#define KEY_SETTLE_US 100u

static bool proof_of_life_high;

/* The zero-crossing edges counted, and how many mains samples had been taken at
 * each of the latest of them. */
#define ZERO_CROSS_KEPT 32u
static volatile uint32_t zero_cross_edges;
static uint32_t zero_cross_samples[ZERO_CROSS_KEPT];

/* How many sound mains samples have been taken since start. */
static uint32_t mains_samples_taken;

static ADC_HandleTypeDef adc;
static SPI_HandleTypeDef serial_bus;
static bool peripherals_ready;

/* The tick each channel's last conversion was started at, if it has had one.
 * Kept across initialisations: initialising again does not recharge a front end,
 * so it is no reason to sample one sooner. */
static bool channel_converted[HW_SENSOR_CHANNEL_COUNT];
static uint32_t channel_converted_at[HW_SENSOR_CHANNEL_COUNT];

/*
 * One handle for each timer the output table names, and the handle each
 * timer-driven channel is driven through. A timer that drives two channels has
 * one handle, so it is set up once.
 */
static TIM_HandleTypeDef output_timer[ACTUATION_CHANNEL_COUNT];
static size_t output_timer_count;
static TIM_HandleTypeDef *output_timer_of[ACTUATION_CHANNEL_COUNT];

/* Clock a port's registers. The ports' enable bits sit in port order. */
static void enable_port_clock(const GPIO_TypeDef *port)
{
    const uint32_t index = (uint32_t)(((uintptr_t)port - (uintptr_t)GPIOA_BASE) / 0x400u);
    const uint32_t bit = RCC_AHB4ENR_GPIOAEN << index;

    SET_BIT(RCC->AHB4ENR, bit);
    (void)READ_BIT(RCC->AHB4ENR, bit);
}

/* Clock a timer the output table names; false for a timer this seam does not
 * know how to clock, so a table naming one fails to come up rather than
 * driving an unclocked peripheral. */
static bool enable_timer_clock(const TIM_TypeDef *timer)
{
    if (timer == TIM1) {
        __HAL_RCC_TIM1_CLK_ENABLE();
        return true;
    }
    return false;
}

/*
 * Take the converter's kernel clock from the board's crystal, by way of the
 * peripheral clock. False when the crystal does not start. HSE_VALUE, which the
 * vendor library works the converter's boost mode out from, is declared to it by
 * the build as the crystal's frequency.
 */
static bool init_converter_clock(void)
{
    RCC_OscInitTypeDef oscillator = { 0 };
    RCC_PeriphCLKInitTypeDef kernel = { 0 };

    oscillator.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    oscillator.HSEState = RCC_HSE_ON;
    oscillator.PLL.PLLState = RCC_PLL_NONE;
    if (HAL_RCC_OscConfig(&oscillator) != HAL_OK) {
        return false;
    }

    kernel.PeriphClockSelection = RCC_PERIPHCLK_CKPER | RCC_PERIPHCLK_ADC;
    kernel.CkperClockSelection = RCC_CLKPSOURCE_HSE;
    kernel.AdcClockSelection = RCC_ADCCLKSOURCE_CLKP;
    return HAL_RCCEx_PeriphCLKConfig(&kernel) == HAL_OK;
}

/*
 * Calibrate an initialised converter for offset and linearity, which the part
 * does in the one run, before it is first enabled. False when the converter
 * cannot be taken disabled for the run, or the run does not complete within the
 * bound above.
 *
 * The vendor library's own calibration call is not used because its wait is
 * fixed at several hundred million polls, which is far beyond what the maker's
 * calibration time needs at this clock.
 */
static bool calibrate_converter(ADC_HandleTypeDef *converter)
{
    if (HAL_ADC_Stop(converter) != HAL_OK) {
        return false;
    }
    LL_ADC_StartCalibration(converter->Instance, LL_ADC_CALIB_OFFSET_LINEARITY,
                            LL_ADC_SINGLE_ENDED);
    for (uint32_t poll = 0; poll < ADC_CALIBRATION_POLLS; poll++) {
        if (LL_ADC_IsCalibrationOnGoing(converter->Instance) == 0u) {
            return true;
        }
        for (volatile uint32_t spin = 0; spin < ADC_CALIBRATION_SPINS_PER_POLL; spin++) {
        }
    }
    return false;
}

static bool init_analogue_inputs(void)
{
    GPIO_InitTypeDef pins = { 0 };

    __HAL_RCC_ADC12_CLK_ENABLE();

    pins.Mode = GPIO_MODE_ANALOG;
    pins.Pull = GPIO_NOPULL;
    for (int i = 0; i < (int)HW_SENSOR_CHANNEL_COUNT; i++) {
        if (sensor_input_pin[i].port == NULL) {
            continue;
        }
        enable_port_clock(sensor_input_pin[i].port);
        pins.Pin = sensor_input_pin[i].pin;
        HAL_GPIO_Init(sensor_input_pin[i].port, &pins);
    }

    if (!init_converter_clock()) {
        return false;
    }
    /* The booster on the analogue switches, which the converter's published
     * accuracy figures are conditional on. */
    __HAL_RCC_SYSCFG_CLK_ENABLE();
    HAL_SYSCFG_EnableBOOST();

    /* A handle as at reset, so that an earlier initialisation that failed leaves
     * nothing behind for this one to refuse on. */
    memset(&adc, 0, sizeof adc);
    adc.Instance = ADC1;
    /* Revision V and later halve the converter clock once more by themselves. */
    adc.Init.ClockPrescaler =
        HAL_GetREVID() <= REV_ID_Y ? ADC_CLOCK_ASYNC_DIV8 : ADC_CLOCK_ASYNC_DIV4;
    adc.Init.Resolution = ADC_RESOLUTION_16B;
    adc.Init.ScanConvMode = ADC_SCAN_DISABLE;
    adc.Init.ContinuousConvMode = DISABLE;
    adc.Init.DiscontinuousConvMode = DISABLE;
    adc.Init.ExternalTrigConvEdge = ADC_EXTERNALTRIGCONVEDGE_NONE;
    adc.Init.ExternalTrigConv = ADC_SOFTWARE_START;
    adc.Init.NbrOfConversion = 1;
    adc.Init.EOCSelection = ADC_EOC_SINGLE_CONV;
    adc.Init.LowPowerAutoWait = DISABLE;
    adc.Init.ConversionDataManagement = ADC_CONVERSIONDATA_DR;
    adc.Init.Overrun = ADC_OVR_DATA_OVERWRITTEN;
    adc.Init.LeftBitShift = ADC_LEFTBITSHIFT_NONE;
    adc.Init.OversamplingMode = DISABLE;

    /* The converter's boost mode is set by the vendor library here, from the
     * clock configured above. */
    if (HAL_ADC_Init(&adc) != HAL_OK) {
        return false;
    }
    return calibrate_converter(&adc);
}

/* The handle for a timer, set up the first time a channel names it. */
static TIM_HandleTypeDef *timer_handle(TIM_TypeDef *timer)
{
    for (size_t i = 0; i < output_timer_count; i++) {
        if (output_timer[i].Instance == timer) {
            return &output_timer[i];
        }
    }
    if (output_timer_count >= (size_t)ACTUATION_CHANNEL_COUNT || !enable_timer_clock(timer)) {
        return NULL;
    }

    TIM_HandleTypeDef *handle = &output_timer[output_timer_count];
    handle->Instance = timer;
    handle->Init.Prescaler = 0;
    handle->Init.CounterMode = TIM_COUNTERMODE_UP;
    handle->Init.Period = ACTUATION_FULL_SCALE - 1u;
    handle->Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
    handle->Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_ENABLE;
    if (HAL_TIM_PWM_Init(handle) != HAL_OK) {
        return NULL;
    }
    output_timer_count++;
    return handle;
}

static bool init_outputs(void)
{
    TIM_OC_InitTypeDef compare = { 0 };

    compare.OCMode = TIM_OCMODE_PWM1;
    compare.Pulse = 0;
    compare.OCPolarity = TIM_OCPOLARITY_HIGH;
    compare.OCFastMode = TIM_OCFAST_DISABLE;

    output_timer_count = 0;
    for (int i = 0; i < (int)ACTUATION_CHANNEL_COUNT; i++) {
        const output_line_t *line = &output_line[i];
        GPIO_InitTypeDef pins = { 0 };

        output_commanded_permille[i] = 0u;
        output_timer_of[i] = NULL;
        enable_port_clock(line->port);
        pins.Pin = line->pin;
        pins.Pull = GPIO_NOPULL;
        pins.Speed = GPIO_SPEED_FREQ_LOW;

        if (line->drive == OUTPUT_DRIVE_PLAIN) {
            /* Off before the pin becomes an output, so it never drives on. */
            HAL_GPIO_WritePin(line->port, line->pin, GPIO_PIN_RESET);
            pins.Mode = GPIO_MODE_OUTPUT_PP;
            HAL_GPIO_Init(line->port, &pins);
            continue;
        }

        TIM_HandleTypeDef *handle = timer_handle(line->timer);
        if (handle == NULL) {
            return false;
        }
        pins.Mode = GPIO_MODE_AF_PP;
        pins.Alternate = line->alternate;
        HAL_GPIO_Init(line->port, &pins);

        if (HAL_TIM_PWM_ConfigChannel(handle, &compare, line->channel) != HAL_OK) {
            return false;
        }
        if (HAL_TIM_PWM_Start(handle, line->channel) != HAL_OK) {
            return false;
        }
        output_timer_of[i] = handle;
    }

    return true;
}

/*
 * Whether the port stands as it was set up: enabled, still master, with no mode
 * fault, and holding the clock, mode and frame the handle asked for. A port that
 * came up otherwise is not one this seam can answer for. It confirms that the
 * writes took, not that the settings are within the port's limits: the edge and
 * clock limits are judged under emulation against what this image leaves.
 */
static bool serial_bus_confirmed(const SPI_HandleTypeDef *handle)
{
    const SPI_TypeDef *port = handle->Instance;
    const uint32_t frame = SPI_CFG1_MBR | SPI_CFG1_DSIZE;
    const uint32_t mode = SPI_CFG2_MASTER | SPI_CFG2_CPOL | SPI_CFG2_CPHA;

    return (port->CR1 & SPI_CR1_SPE) != 0u && (port->SR & SPI_SR_MODF) == 0u &&
           (port->CFG1 & frame) == (handle->Init.BaudRatePrescaler | handle->Init.DataSize) &&
           (port->CFG2 & mode) ==
               (handle->Init.Mode | handle->Init.CLKPolarity | handle->Init.CLKPhase);
}

/*
 * Set the shared serial port up and enable it, sending nothing. The chip selects
 * are driven high before they become outputs and before the port is enabled, so
 * no chip is addressed while the port's lines settle. Every pin of the port is at
 * the lowest output speed, with the high-speed-at-low-voltage option off, which
 * gives the slowest edges the part offers. False when the kernel clock cannot be
 * selected, the vendor library refuses the settings, or the port does not stand
 * as set once enabled.
 *
 * The peripheral clock this takes the port's kernel clock from is the crystal,
 * set by the converter's setup, which runs first.
 */
static bool configure_serial_bus(void)
{
    RCC_PeriphCLKInitTypeDef kernel = { 0 };
    GPIO_InitTypeDef pins = { 0 };

    kernel.PeriphClockSelection = RCC_PERIPHCLK_SPI123;
    kernel.Spi123ClockSelection = RCC_SPI123CLKSOURCE_CLKP;
    if (HAL_RCCEx_PeriphCLKConfig(&kernel) != HAL_OK) {
        return false;
    }
    __HAL_RCC_SPI3_CLK_ENABLE();
    __HAL_RCC_SYSCFG_CLK_ENABLE();
    HAL_SYSCFG_DisableIOSpeedOptimize();

    pins.Mode = GPIO_MODE_OUTPUT_PP;
    pins.Pull = GPIO_NOPULL;
    pins.Speed = GPIO_SPEED_FREQ_LOW;
    for (size_t i = 0; i < sizeof serial_bus_select / sizeof serial_bus_select[0]; i++) {
        enable_port_clock(serial_bus_select[i].port);
        /* High before the pin becomes an output, so it never addresses its chip. */
        HAL_GPIO_WritePin(serial_bus_select[i].port, serial_bus_select[i].pin, GPIO_PIN_SET);
        pins.Pin = serial_bus_select[i].pin;
        HAL_GPIO_Init(serial_bus_select[i].port, &pins);
    }

    enable_port_clock(SERIAL_BUS_PINS_PORT);
    pins.Pin = SERIAL_BUS_PINS;
    pins.Mode = GPIO_MODE_AF_PP;
    pins.Alternate = SERIAL_BUS_ALTERNATE;
    HAL_GPIO_Init(SERIAL_BUS_PINS_PORT, &pins);

    /* A handle as at reset, as for the converter. */
    memset(&serial_bus, 0, sizeof serial_bus);
    serial_bus.Instance = SERIAL_BUS;
    serial_bus.Init.Mode = SPI_MODE_MASTER;
    serial_bus.Init.Direction = SPI_DIRECTION_2LINES;
    serial_bus.Init.DataSize = SPI_DATASIZE_8BIT;
    /* SPI mode 1: the clock idles low and data is captured on its second edge,
     * which both temperature converters and the mains measurement chip accept. */
    serial_bus.Init.CLKPolarity = SPI_POLARITY_LOW;
    serial_bus.Init.CLKPhase = SPI_PHASE_2EDGE;
    serial_bus.Init.NSS = SPI_NSS_SOFT;
    serial_bus.Init.NSSPolarity = SPI_NSS_POLARITY_LOW;
    serial_bus.Init.NSSPMode = SPI_NSS_PULSE_DISABLE;
    serial_bus.Init.BaudRatePrescaler = SERIAL_BUS_PRESCALER;
    serial_bus.Init.FirstBit = SPI_FIRSTBIT_MSB;
    serial_bus.Init.TIMode = SPI_TIMODE_DISABLE;
    serial_bus.Init.CRCCalculation = SPI_CRCCALCULATION_DISABLE;
    serial_bus.Init.FifoThreshold = SPI_FIFO_THRESHOLD_01DATA;
    serial_bus.Init.MasterSSIdleness = SPI_MASTER_SS_IDLENESS_00CYCLE;
    serial_bus.Init.MasterInterDataIdleness = SPI_MASTER_INTERDATA_IDLENESS_00CYCLE;
    serial_bus.Init.MasterReceiverAutoSusp = SPI_MASTER_RX_AUTOSUSP_DISABLE;
    /* The port keeps its lines driven while disabled, so the clock stays at its
     * idle level between exchanges. */
    serial_bus.Init.MasterKeepIOState = SPI_MASTER_KEEP_IO_STATE_ENABLE;
    serial_bus.Init.IOSwap = SPI_IO_SWAP_DISABLE;
    if (HAL_SPI_Init(&serial_bus) != HAL_OK) {
        return false;
    }

    /* A mode fault left from an earlier start-up is not this one's. */
    __HAL_SPI_CLEAR_MODFFLAG(&serial_bus);
    __HAL_SPI_ENABLE(&serial_bus);
    return serial_bus_confirmed(&serial_bus);
}

/*
 * Set the shared serial port up as configure_serial_bus() does. A setup that
 * fails at any step leaves the port disabled, whether this setup enabled it or an
 * earlier start-up did, so a port that does not stand as set never drives the
 * bus. The register is written directly because the handle may not yet name the
 * port when an early step fails.
 */
static bool init_serial_bus(void)
{
    if (configure_serial_bus()) {
        return true;
    }
    CLEAR_BIT(SERIAL_BUS->CR1, SPI_CR1_SPE);
    return false;
}

/*
 * The longest a byte of an exchange may wait on the port, as polls of its status
 * register. A byte at the port's 2 MHz takes 4 us, a few hundred polls at the
 * core's clock; the bound is far past that, and is met only by a port that is
 * not running.
 */
#define SERIAL_BYTE_POLLS 100000u

/*
 * Exchange `count` bytes with the chip on `select`: the select driven low, each
 * byte sent and the byte that came back with it kept, the select driven high.
 *
 * The port stays enabled between exchanges, with no transfer size set, so it
 * runs each byte as it is given one and stops its clock when it has none -- it is
 * never disabled and enabled again, which would have it take its configuration
 * afresh with a chip selected. Whatever it still holds from before is drained
 * with the select high, before the chip is addressed. False when the port is not
 * enabled or does not move a byte within the bound above.
 */
static bool serial_exchange(const port_pin_t *select, const uint8_t *out, uint8_t *in,
                            size_t count)
{
    SPI_TypeDef *const port = SERIAL_BUS;
    volatile uint8_t *const transmit = (volatile uint8_t *)&port->TXDR;
    const volatile uint8_t *const receive = (const volatile uint8_t *)&port->RXDR;

    while ((port->SR & SPI_SR_RXP) != 0u) {
        (void)*receive;
    }
    if ((port->CR1 & SPI_CR1_SPE) == 0u) {
        return false;
    }

    bool moved = true;
    HAL_GPIO_WritePin(select->port, select->pin, GPIO_PIN_RESET);
    if ((port->CR1 & SPI_CR1_CSTART) == 0u) {
        SET_BIT(port->CR1, SPI_CR1_CSTART);
    }
    for (size_t i = 0u; i < count && moved; i++) {
        uint32_t polls = 0u;
        while ((port->SR & SPI_SR_TXP) == 0u && ++polls < SERIAL_BYTE_POLLS) {
        }
        *transmit = out[i];
        polls = 0u;
        while ((port->SR & SPI_SR_RXP) == 0u && ++polls < SERIAL_BYTE_POLLS) {
        }
        if ((port->SR & SPI_SR_RXP) == 0u) {
            moved = false;
            break;
        }
        in[i] = *receive;
    }
    HAL_GPIO_WritePin(select->port, select->pin, GPIO_PIN_SET);
    return moved;
}

/*
 * The mains measurement chip, an AMC131M02 (TI SBASA56), as the board sets it
 * up: an 8 MHz crystal of its own, divided by 2 to a 4 MHz modulator clock, an
 * oversampling ratio of 1024, so a sample of both channels every 256 us; the
 * current shunt on its channel 0 at a gain of 32 and the voltage divider on its
 * channel 1 at a gain of 1, as the board's leak detection and error budget
 * records assume.
 *
 * It talks in frames of four 24-bit words. The host sends a command and three
 * words of zeros, and receives the response to the previous frame's command,
 * channel 0's sample, channel 1's sample and a CRC over the first three words;
 * every 16-bit command, response and register value sits in the top of its word.
 */
#define MAINS_WORD_BYTES 3u
#define MAINS_FRAME_BYTES (4u * MAINS_WORD_BYTES)

#define MAINS_COMMAND_NULL 0x0000u
#define MAINS_COMMAND_RREG(address) (0xA000u | ((uint32_t)(address) << 7))
#define MAINS_COMMAND_WREG(address) (0x6000u | ((uint32_t)(address) << 7))
#define MAINS_RESPONSE_WREG(address) (0x4000u | ((uint32_t)(address) << 7))

#define MAINS_REGISTER_ID 0x00u
#define MAINS_REGISTER_STATUS 0x01u
#define MAINS_REGISTER_MODE 0x02u
#define MAINS_REGISTER_CLOCK 0x03u
#define MAINS_REGISTER_GAIN 0x04u
#define MAINS_REGISTER_DCDC_CTRL 0x31u

/* The identity register's top byte: reserved bits 0010 and a channel count of 2. */
#define MAINS_ID_MASK 0xFF00u
#define MAINS_ID 0x2200u

/*
 * The settings written, each read back before the chip is trusted:
 *  - MODE: the reset flag cleared, 24-bit words, the SPI timeout on, the output
 *    CRC as CCITT, data-ready low from a sample until it has been read;
 *  - CLOCK: both channels on, the clock divided by 2, oversampling 1024, high
 *    resolution -- the part's own reset value, written so it is stated;
 *  - GAIN: channel 0 at 32, channel 1 at 1;
 *  - DCDC_CTRL: the isolated supply's converter on, in the range that holds a
 *    4 MHz modulator clock.
 */
#define MAINS_MODE_SETTING 0x0110u
#define MAINS_CLOCK_SETTING 0x030Eu
#define MAINS_GAIN_SETTING 0x0005u
#define MAINS_DCDC_SETTING 0x0001u

/* The status word every sample frame opens with, and the bits a sample is held to:
 * no reset since it was set up, 24-bit words, the isolated supply up, the
 * internal memory sound, and a new sample on both channels. */
#define MAINS_STATUS_RESET (1u << 10)
#define MAINS_STATUS_WLENGTH_MASK (3u << 8)
#define MAINS_STATUS_WLENGTH_24 (1u << 8)
#define MAINS_STATUS_FUSE_FAIL (1u << 7)
#define MAINS_STATUS_SEC_FAIL (1u << 6)
#define MAINS_STATUS_DRDY_BOTH 0x0003u

/*
 * How long the chip may go without a sound sample before its channels are
 * failed: from start, the time its isolated supply is given to come up; once
 * sampling, one control step, against a sample every 256 us.
 */
#define MAINS_START_ALLOWANCE_MS 100u
#define MAINS_SAMPLE_STALE_MS 10u

/* How many times, 1 ms apart, the status is read for the isolated supply to come
 * up once its converter is on, before the chip is given up on. */
#define MAINS_SUPPLY_POLLS 20u

/*
 * What the data-ready interrupt keeps: the last window's samples of both
 * channels, in the chip's channel order, as a ring; how many of them have been
 * sound since the window last began filling; whether a frame that was not sound
 * has been seen since then; and when the last sound one arrived.
 */
typedef struct {
    int32_t samples[MAINS_CHANNEL_COUNT][MAINS_WINDOW_SAMPLES];
    uint32_t next;
    uint32_t filled;
    bool faulted;
    bool sampling;
    uint32_t last_sample_tick;
} mains_window_t;

static mains_window_t mains_window;
static volatile bool mains_chip_ready;
static uint32_t mains_ready_tick;

/* The CRC the chip's frames carry: CCITT, x^16 + x^12 + x^5 + 1, seeded with all ones. */
static uint16_t mains_crc(const uint8_t *data, size_t count)
{
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0u; i < count; i++) {
        crc = (uint16_t)(crc ^ (uint16_t)((uint16_t)data[i] << 8));
        for (unsigned bit = 0u; bit < 8u; bit++) {
            crc = (crc & 0x8000u) != 0u ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

static uint32_t mains_word(const uint8_t *frame, size_t index)
{
    const uint8_t *at = &frame[index * MAINS_WORD_BYTES];
    return ((uint32_t)at[0] << 16) | ((uint32_t)at[1] << 8) | (uint32_t)at[2];
}

/* A sample word as the signed 24-bit code it is. */
static int32_t mains_code(uint32_t word)
{
    return (int32_t)(word << 8) / 256;
}

/*
 * One frame's exchange with the chip: `command` sent, and the frame that came
 * back with it in `frame`. False when the port did not move every byte, which
 * says the port is not running, not that the chip answered wrongly.
 */
static bool mains_exchange(uint16_t command, uint16_t data, uint8_t frame[MAINS_FRAME_BYTES])
{
    uint8_t out[MAINS_FRAME_BYTES] = { 0 };

    out[0] = (uint8_t)(command >> 8);
    out[1] = (uint8_t)command;
    out[3] = (uint8_t)(data >> 8);
    out[4] = (uint8_t)data;
    return serial_exchange(&serial_bus_select[MAINS_CHIP_SELECT], out, frame, MAINS_FRAME_BYTES);
}

/* Whether a frame's CRC matches its contents. */
static bool mains_frame_checks(const uint8_t frame[MAINS_FRAME_BYTES])
{
    return (mains_word(frame, 3u) >> 8) == mains_crc(frame, 3u * MAINS_WORD_BYTES);
}

/*
 * One frame with the chip, as mains_exchange(). False when the exchange did not
 * complete or the frame's CRC does not match its contents.
 */
static bool mains_frame(uint16_t command, uint16_t data, uint8_t frame[MAINS_FRAME_BYTES])
{
    return mains_exchange(command, data, frame) && mains_frame_checks(frame);
}

/* The 16-bit response a frame opens with. */
static uint16_t mains_response(const uint8_t frame[MAINS_FRAME_BYTES])
{
    return (uint16_t)(mains_word(frame, 0u) >> 8);
}

/* Write one register, and confirm the chip acknowledged it in the next frame. */
static bool mains_write_register(uint8_t address, uint16_t value)
{
    uint8_t frame[MAINS_FRAME_BYTES];

    return mains_frame((uint16_t)MAINS_COMMAND_WREG(address), value, frame) &&
           mains_frame(MAINS_COMMAND_NULL, 0u, frame) &&
           mains_response(frame) == (uint16_t)MAINS_RESPONSE_WREG(address);
}

/* Read one register: asked for in one frame and answered in the next. */
static bool mains_read_register(uint8_t address, uint16_t *value)
{
    uint8_t frame[MAINS_FRAME_BYTES];

    if (!mains_frame((uint16_t)MAINS_COMMAND_RREG(address), 0u, frame) ||
        !mains_frame(MAINS_COMMAND_NULL, 0u, frame)) {
        return false;
    }
    *value = mains_response(frame);
    return true;
}

static bool mains_register_holds(uint8_t address, uint16_t expected)
{
    uint16_t value = 0u;
    return mains_read_register(address, &value) && value == expected;
}

/* Begin the window afresh: no samples, nothing seen wrong. */
static void mains_window_clear(void)
{
    mains_window.next = 0u;
    mains_window.filled = 0u;
    mains_window.faulted = false;
    mains_window.sampling = false;
    mains_window.last_sample_tick = 0u;
}

/*
 * Reset the chip on its reset line, confirm it is the chip it should be, set it
 * up and read every setting back, and only then take its data-ready signal.
 * False, leaving the data-ready interrupt off and the channels failed, when the
 * chip does not answer as an AMC131M02 or does not hold a setting.
 */
static bool init_mains_chip(void)
{
    GPIO_InitTypeDef pins = { 0 };
    uint16_t id = 0u;

    HAL_NVIC_DisableIRQ(MAINS_DRDY_IRQ);
    mains_chip_ready = false;
    mains_window_clear();

    /* Held in reset while its lines are set up: low before the pin drives. */
    enable_port_clock(MAINS_RESET_PORT);
    HAL_GPIO_WritePin(MAINS_RESET_PORT, MAINS_RESET_PIN, GPIO_PIN_RESET);
    pins.Pin = MAINS_RESET_PIN;
    pins.Mode = GPIO_MODE_OUTPUT_PP;
    pins.Pull = GPIO_NOPULL;
    pins.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(MAINS_RESET_PORT, &pins);

    /* Data-ready interrupts on its falling edge; the interrupt stays off until
     * the chip is set up. */
    enable_port_clock(MAINS_DRDY_PORT);
    __HAL_RCC_SYSCFG_CLK_ENABLE();
    pins.Pin = MAINS_DRDY_PIN;
    pins.Mode = GPIO_MODE_IT_FALLING;
    HAL_GPIO_Init(MAINS_DRDY_PORT, &pins);

    /* Low for 1 ms, against the 2048 crystal periods (256 us) the part needs,
     * then 1 ms more before it is addressed, against its 5 us. */
    HAL_Delay(1u);
    HAL_GPIO_WritePin(MAINS_RESET_PORT, MAINS_RESET_PIN, GPIO_PIN_SET);
    HAL_Delay(1u);

    if (!mains_read_register(MAINS_REGISTER_ID, &id) || (id & MAINS_ID_MASK) != MAINS_ID) {
        return false;
    }
    if (!mains_write_register(MAINS_REGISTER_GAIN, MAINS_GAIN_SETTING) ||
        !mains_write_register(MAINS_REGISTER_CLOCK, MAINS_CLOCK_SETTING) ||
        !mains_write_register(MAINS_REGISTER_DCDC_CTRL, MAINS_DCDC_SETTING) ||
        !mains_write_register(MAINS_REGISTER_MODE, MAINS_MODE_SETTING)) {
        return false;
    }
    if (!mains_register_holds(MAINS_REGISTER_GAIN, MAINS_GAIN_SETTING) ||
        !mains_register_holds(MAINS_REGISTER_CLOCK, MAINS_CLOCK_SETTING) ||
        !mains_register_holds(MAINS_REGISTER_DCDC_CTRL, MAINS_DCDC_SETTING) ||
        !mains_register_holds(MAINS_REGISTER_MODE, MAINS_MODE_SETTING)) {
        return false;
    }

    /* The supply fault bit is latched from power-up, so the first read of the
     * status clears it and a later one says whether the isolated supply is up;
     * no sample is valid before it is (SBASA56, 8.4.2). */
    bool supply_up = false;
    for (uint32_t poll = 0u; poll < MAINS_SUPPLY_POLLS && !supply_up; poll++) {
        uint16_t status = 0u;
        if (!mains_read_register(MAINS_REGISTER_STATUS, &status)) {
            return false;
        }
        supply_up = poll > 0u && (status & MAINS_STATUS_SEC_FAIL) == 0u;
        if (!supply_up) {
            HAL_Delay(1u);
        }
    }
    if (!supply_up) {
        return false;
    }

    mains_ready_tick = HAL_GetTick();
    mains_chip_ready = true;
    __HAL_GPIO_EXTI_CLEAR_IT(MAINS_DRDY_PIN);
    HAL_NVIC_SetPriority(MAINS_DRDY_IRQ, 0u, 0u);
    HAL_NVIC_EnableIRQ(MAINS_DRDY_IRQ);
    return true;
}

/*
 * Read the sample the chip has ready and keep it. A frame whose CRC does not
 * match, or whose status says the chip was reset, its isolated supply is down,
 * its memory is unsound or the sample is not new, is not a sample: before the
 * first sound one it is the chip still coming up and is passed over, and after
 * it the window is begun again and the channels report failed until it fills.
 *
 * A port that does not move a byte within its bound is another matter: it has
 * already held the core here, at the top priority, for the whole bound, and
 * would do so again on every data-ready edge. The data-ready interrupt is taken
 * off and the chip given up on until the next start, so the channels report
 * failed from then on and the core is not held again.
 */
static void mains_take_sample(void)
{
    uint8_t frame[MAINS_FRAME_BYTES];

    if (!mains_exchange(MAINS_COMMAND_NULL, 0u, frame)) {
        HAL_NVIC_DisableIRQ(MAINS_DRDY_IRQ);
        mains_chip_ready = false;
        mains_window.faulted = true;
        return;
    }
    const uint32_t status = mains_response(frame);
    const bool sound = mains_frame_checks(frame) && (status & MAINS_STATUS_RESET) == 0u &&
                       (status & MAINS_STATUS_WLENGTH_MASK) == MAINS_STATUS_WLENGTH_24 &&
                       (status & (MAINS_STATUS_FUSE_FAIL | MAINS_STATUS_SEC_FAIL)) == 0u &&
                       (status & MAINS_STATUS_DRDY_BOTH) == MAINS_STATUS_DRDY_BOTH;

    if (!sound) {
        if (mains_window.sampling) {
            mains_window.next = 0u;
            mains_window.filled = 0u;
            mains_window.faulted = true;
        }
        return;
    }

    mains_window.samples[MAINS_CHANNEL_CURRENT][mains_window.next] = mains_code(mains_word(frame, 1u));
    mains_window.samples[MAINS_CHANNEL_VOLTAGE][mains_window.next] = mains_code(mains_word(frame, 2u));
    mains_window.next = (mains_window.next + 1u) % MAINS_WINDOW_SAMPLES;
    if (mains_window.filled < MAINS_WINDOW_SAMPLES) {
        mains_window.filled++;
    }
    if (mains_window.filled == MAINS_WINDOW_SAMPLES) {
        mains_window.faulted = false;
    }
    mains_window.sampling = true;
    mains_window.last_sample_tick = HAL_GetTick();
    mains_samples_taken++;
}

void EXTI9_5_IRQHandler(void)
{
    if (__HAL_GPIO_EXTI_GET_IT(MAINS_DRDY_PIN) != 0u) {
        __HAL_GPIO_EXTI_CLEAR_IT(MAINS_DRDY_PIN);
        if (mains_chip_ready) {
            mains_take_sample();
        }
    }
}

/* The samples one reading is taken over, copied out of the ring with the
 * data-ready interrupt held off, so a sample arriving meanwhile cannot leave the
 * copy half one window and half the next. */
static int32_t mains_samples[MAINS_WINDOW_SAMPLES];

static hw_reading_t read_mains(hw_sensor_channel_t channel)
{
    const mains_channel_t chip_channel =
        channel == HW_SENSOR_MAINS_VOLTAGE ? MAINS_CHANNEL_VOLTAGE : MAINS_CHANNEL_CURRENT;
    /* What is in use is taken once, before anything else: the reading's state
     * and the correction applied to it both come from this one copy, so a write
     * taking effect part-way through the reading cannot pair one write's state
     * with another's correction. */
    const mains_calibration_t in_use = mains_calibration_now();
    hw_reading_t reading = { HW_READING_FAILED, 0, in_use.state };

    if (!peripherals_ready || !mains_chip_ready) {
        return reading;
    }

    HAL_NVIC_DisableIRQ(MAINS_DRDY_IRQ);
    const uint32_t filled = mains_window.filled;
    const bool faulted = mains_window.faulted;
    const bool sampling = mains_window.sampling;
    const uint32_t last_sample_tick = mains_window.last_sample_tick;
    memcpy(mains_samples, mains_window.samples[chip_channel], sizeof mains_samples);
    HAL_NVIC_EnableIRQ(MAINS_DRDY_IRQ);

    const uint32_t now = HAL_GetTick();
    if (faulted) {
        return reading;
    }
    if (sampling ? now - last_sample_tick > MAINS_SAMPLE_STALE_MS
                 : now - mains_ready_tick > MAINS_START_ALLOWANCE_MS) {
        return reading;
    }
    if (filled < MAINS_WINDOW_SAMPLES) {
        reading.status = HW_READING_ABSENT;
        return reading;
    }

    int32_t rms_milli = 0;
    if (!mains_rms_milli(chip_channel, mains_samples, MAINS_WINDOW_SAMPLES,
                         &in_use.correction[chip_channel], &rms_milli)) {
        return reading;
    }
    reading.value_milli = rms_milli;
    reading.status = HW_READING_VALID;
    return reading;
}

/* Wait at least `micros`, counted off the system timer, which runs at the
 * core's clock and reloads each millisecond. */
static void spin_micros(uint32_t micros)
{
    const uint32_t period = SysTick->LOAD + 1u;
    const uint32_t wanted = micros * (SystemCoreClock / 1000000u);
    uint32_t last = SysTick->VAL;
    uint32_t passed = 0u;

    while (passed < wanted) {
        const uint32_t now = SysTick->VAL;
        passed += (last + period - now) % period; /* the timer counts down */
        last = now;
    }
}

void hw_proof_of_life_set(bool high)
{
    if (!peripherals_ready || high == proof_of_life_high) {
        return;
    }
    /* The phase being ended has lasted at least this long after the wait. */
    spin_micros(proof_of_life_high ? PROOF_OF_LIFE_HIGH_US : PROOF_OF_LIFE_LOW_US);
    HAL_GPIO_WritePin(proof_of_life_pin.port, proof_of_life_pin.pin,
                      high ? GPIO_PIN_SET : GPIO_PIN_RESET);
    proof_of_life_high = high;
}

void EXTI15_10_IRQHandler(void)
{
    if (__HAL_GPIO_EXTI_GET_IT(zero_cross_pin.pin) != 0u) {
        __HAL_GPIO_EXTI_CLEAR_IT(zero_cross_pin.pin);
        zero_cross_samples[zero_cross_edges % ZERO_CROSS_KEPT] = mains_samples_taken;
        zero_cross_edges++;
    }
}

uint32_t hw_zero_cross_count(void)
{
    return zero_cross_edges;
}

hw_reading_t hw_mains_current_over_cycles(uint32_t cycles)
{
    const mains_calibration_t in_use = mains_calibration_now();
    hw_reading_t reading = { HW_READING_FAILED, 0, in_use.state };

    if (!peripherals_ready || !mains_chip_ready) {
        return reading;
    }
    if (cycles == 0u || cycles > (ZERO_CROSS_KEPT - 1u) / 2u) {
        reading.status = HW_READING_ABSENT;
        return reading;
    }
    const uint32_t intervals = 2u * cycles;

    HAL_NVIC_DisableIRQ(ZERO_CROSS_IRQ);
    HAL_NVIC_DisableIRQ(MAINS_DRDY_IRQ);
    const uint32_t edges = zero_cross_edges;
    const bool faulted = mains_window.faulted;
    const bool sampling = mains_window.sampling;
    const uint32_t last_sample_tick = mains_window.last_sample_tick;
    uint32_t count = 0u;
    if (edges > intervals) {
        const uint32_t from = zero_cross_samples[(edges - 1u - intervals) % ZERO_CROSS_KEPT];
        const uint32_t to = zero_cross_samples[(edges - 1u) % ZERO_CROSS_KEPT];
        /* How far back the span starts, which the ring must still hold. */
        const uint32_t behind = mains_samples_taken - from;
        if (behind <= mains_window.filled) {
            count = to - from;
            const uint32_t first =
                (mains_window.next + MAINS_WINDOW_SAMPLES - behind) % MAINS_WINDOW_SAMPLES;
            for (uint32_t i = 0u; i < count; i++) {
                mains_samples[i] = mains_window.samples[MAINS_CHANNEL_CURRENT]
                                                       [(first + i) % MAINS_WINDOW_SAMPLES];
            }
        }
    }
    HAL_NVIC_EnableIRQ(MAINS_DRDY_IRQ);
    HAL_NVIC_EnableIRQ(ZERO_CROSS_IRQ);

    if (faulted || (sampling && HAL_GetTick() - last_sample_tick > MAINS_SAMPLE_STALE_MS)) {
        return reading;
    }
    if (count == 0u) {
        reading.status = HW_READING_ABSENT;
        return reading;
    }
    /* A reading over a window that cannot be trusted is not given: failed, as
     * every other reading that cannot be trusted is. */
    if (mains_window_in_doubt(mains_samples, count)) {
        return reading;
    }
    int32_t rms_milli = 0;
    if (!mains_rms_about_mean_milli(MAINS_CHANNEL_CURRENT, mains_samples, count,
                                    &in_use.correction[MAINS_CHANNEL_CURRENT], &rms_milli)) {
        return reading;
    }
    reading.value_milli = rms_milli;
    reading.status = HW_READING_VALID;
    return reading;
}

static bool anode_rail_on(void)
{
    return (anode_gate_pin.port->ODR & anode_gate_pin.pin) != 0u;
}

/* Where a pin's two mode bits sit in its port's mode register. */
static uint32_t line_mode_shift(const port_pin_t *line)
{
    uint32_t index = 0u;
    while (index < 15u && (line->pin & (1u << index)) == 0u) {
        index++;
    }
    return 2u * index;
}

static uint32_t line_mode(const port_pin_t *line)
{
    return (line->port->MODER >> line_mode_shift(line)) & 3u;
}

/* Change a pin's mode alone, leaving its output data bit as it stands. */
static void set_line_mode(const port_pin_t *line, uint32_t mode)
{
    MODIFY_REG(line->port->MODER, 3u << line_mode_shift(line), mode << line_mode_shift(line));
}

bool hw_panel_key_down(uint32_t key)
{
    if (!peripherals_ready || key >= HW_PANEL_KEY_COUNT) {
        return false;
    }
    const port_pin_t *const line = &panel_key_pin[key];
    const bool rail = anode_rail_on();
    const uint32_t mode = line_mode(line);

    /* A key reads only with the shared rail off and its own line not driven;
     * both are put back as they were. */
    if (rail) {
        HAL_GPIO_WritePin(anode_gate_pin.port, anode_gate_pin.pin, GPIO_PIN_RESET);
    }
    if (mode != GPIO_MODE_INPUT) {
        set_line_mode(line, GPIO_MODE_INPUT);
    }
    if (rail || mode != GPIO_MODE_INPUT) {
        spin_micros(KEY_SETTLE_US);
    }
    const bool down = HAL_GPIO_ReadPin(line->port, line->pin) == GPIO_PIN_RESET;
    if (mode != GPIO_MODE_INPUT) {
        set_line_mode(line, mode);
    }
    if (rail) {
        HAL_GPIO_WritePin(anode_gate_pin.port, anode_gate_pin.pin, GPIO_PIN_SET);
    }
    return down;
}

void hw_panel_indicators_set(uint32_t lit)
{
    if (!peripherals_ready) {
        return;
    }
    bool any = false;
    for (uint32_t key = 0u; key < HW_PANEL_KEY_COUNT; key++) {
        const port_pin_t *const line = &panel_key_pin[key];
        const bool on = (lit & (1u << key)) != 0u;
        /* An indicator is lit by sinking its key line; its output data bit is
         * left low, so making the line an output lights it. */
        HAL_GPIO_WritePin(line->port, line->pin, GPIO_PIN_RESET);
        set_line_mode(line, on ? GPIO_MODE_OUTPUT_PP : GPIO_MODE_INPUT);
        any = any || on;
    }
    HAL_GPIO_WritePin(anode_gate_pin.port, anode_gate_pin.pin,
                      any ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void hw_buzzer_set(bool sounding)
{
    if (peripherals_ready) {
        HAL_GPIO_WritePin(buzzer_pin.port, buzzer_pin.pin,
                          sounding ? GPIO_PIN_SET : GPIO_PIN_RESET);
    }
}

/*
 * The proof-of-life output low before it drives, the panel dark and silent with
 * its key lines as inputs, and the zero-crossing edge taken as an interrupt.
 */
static void init_switch_on_lines(void)
{
    GPIO_InitTypeDef pins = { 0 };
    const port_pin_t *const outputs[] = { &proof_of_life_pin, &anode_gate_pin, &buzzer_pin };

    HAL_NVIC_DisableIRQ(ZERO_CROSS_IRQ);
    zero_cross_edges = 0u;
    proof_of_life_high = false;

    pins.Mode = GPIO_MODE_OUTPUT_PP;
    pins.Pull = GPIO_NOPULL;
    pins.Speed = GPIO_SPEED_FREQ_LOW;
    for (size_t i = 0u; i < sizeof outputs / sizeof outputs[0]; i++) {
        enable_port_clock(outputs[i]->port);
        HAL_GPIO_WritePin(outputs[i]->port, outputs[i]->pin, GPIO_PIN_RESET);
        pins.Pin = outputs[i]->pin;
        HAL_GPIO_Init(outputs[i]->port, &pins);
    }

    pins.Mode = GPIO_MODE_INPUT;
    for (uint32_t key = 0u; key < HW_PANEL_KEY_COUNT; key++) {
        enable_port_clock(panel_key_pin[key].port);
        pins.Pin = panel_key_pin[key].pin;
        HAL_GPIO_Init(panel_key_pin[key].port, &pins);
    }

    enable_port_clock(zero_cross_pin.port);
    __HAL_RCC_SYSCFG_CLK_ENABLE();
    pins.Pin = zero_cross_pin.pin;
    pins.Mode = GPIO_MODE_IT_FALLING;
    HAL_GPIO_Init(zero_cross_pin.port, &pins);
    __HAL_GPIO_EXTI_CLEAR_IT(zero_cross_pin.pin);
    HAL_NVIC_SetPriority(ZERO_CROSS_IRQ, 0u, 0u);
    HAL_NVIC_EnableIRQ(ZERO_CROSS_IRQ);
}

hw_store_state_t hw_calibration_store_state(void)
{
    return mains_calibration_store_state();
}

bool hw_stm32_init(void)
{
    peripherals_ready = false;

    /* The stored calibration is read first, whatever becomes of the rest of the
     * start: the mains readings carry the state the store gives them even when
     * the converter, the serial port or the chip does not come up and they
     * report failed. The store is read from memory-mapped flash, which needs
     * nothing the start below sets up. */
    mains_calibration_start();

    if (HAL_Init() != HAL_OK) {
        return false;
    }

    /* The logs are read before any interrupt is enabled: reading every slot of
     * four sectors takes long enough, at the core's clock, that a mains chip
     * sampling by interrupt meanwhile would have its samples overlapped by the
     * scan. The scan needs the flash and the tick HAL_Init sets up and nothing
     * after it. */
    fault_log_start();

    if (!init_analogue_inputs()) {
        return false;
    }
    if (!init_outputs()) {
        return false;
    }
    if (!init_serial_bus()) {
        return false;
    }

    /* A chip that does not come up fails its own two channels, not the start:
     * every other channel and every output is still the machine's to use. */
    (void)init_mains_chip();
    init_switch_on_lines();

    peripherals_ready = true;
    return true;
}

hw_reading_t hw_sensor_read(hw_sensor_channel_t channel)
{
    /*
     * Failed rather than absent is what every refusal below reports: the
     * peripherals, the converter and the count are all things that went wrong
     * while sampling a channel this board does have an input for. The one
     * condition that is genuinely absence is the channel with no input behind
     * it, and it is answered before any of them.
     */
    hw_reading_t reading = { HW_READING_FAILED, 0, HW_CALIBRATION_NOT_APPLICABLE };
    ADC_ChannelConfTypeDef selection = { 0 };

    if ((unsigned)channel >= (unsigned)HW_SENSOR_CHANNEL_COUNT) {
        reading.status = HW_READING_ABSENT;
        return reading;
    }
    if (channel == HW_SENSOR_MAINS_VOLTAGE || channel == HW_SENSOR_MAINS_CURRENT) {
        return read_mains(channel);
    }
    if (sensor_adc_channel[channel] == SENSOR_INPUT_NONE) {
        reading.status = HW_READING_ABSENT;
        return reading;
    }
    if (!peripherals_ready) {
        return reading;
    }
    /* Sooner than the front end behind the pin has recovered from the last
     * sample: no conversion is started, and no earlier value stands in. */
    if (channel_converted[channel] &&
        HAL_GetTick() - channel_converted_at[channel] < ADC_REPEAT_INTERVAL_TICKS) {
        return reading;
    }

    selection.Channel = sensor_adc_channel[channel];
    selection.Rank = ADC_REGULAR_RANK_1;
    selection.SamplingTime = ADC_SAMPLETIME_810CYCLES_5;
    selection.SingleDiff = ADC_SINGLE_ENDED;
    selection.OffsetNumber = ADC_OFFSET_NONE;
    if (HAL_ADC_ConfigChannel(&adc, &selection) != HAL_OK) {
        return reading;
    }

    if (HAL_ADC_Start(&adc) != HAL_OK) {
        return reading;
    }
    channel_converted[channel] = true;
    channel_converted_at[channel] = HAL_GetTick();
    if (HAL_ADC_PollForConversion(&adc, ADC_CONVERSION_TIMEOUT_MS) != HAL_OK) {
        (void)HAL_ADC_Stop(&adc);
        return reading;
    }

    const uint32_t counts = HAL_ADC_GetValue(&adc);
    (void)HAL_ADC_Stop(&adc);

    if (!converter_counts_to_milli(counts, &reading.value_milli)) {
        return reading;
    }

    reading.status = HW_READING_VALID;
    return reading;
}

bool hw_output_set(hw_output_channel_t channel, uint16_t level_permille)
{
    if (!peripherals_ready || (unsigned)channel >= (unsigned)ACTUATION_CHANNEL_COUNT) {
        return false;
    }
    if (level_permille > ACTUATION_FULL_SCALE) {
        return false;
    }

    /* Held before the pin is driven, so a reader of the commanded levels that
     * acts on a pump's compare write finds every level written before it. */
    output_commanded_permille[channel] = level_permille;

    const output_line_t *line = &output_line[channel];
    if (line->drive == OUTPUT_DRIVE_PLAIN) {
        HAL_GPIO_WritePin(line->port, line->pin,
                          level_permille != 0u ? GPIO_PIN_SET : GPIO_PIN_RESET);
        return true;
    }
    __HAL_TIM_SET_COMPARE(output_timer_of[channel], line->channel, level_permille);
    return true;
}

bool hw_outputs_commanded_off(void)
{
    for (int channel = 0; channel < (int)ACTUATION_CHANNEL_COUNT; channel++) {
        if (output_commanded_permille[channel] != 0u) {
            return false;
        }
    }
    return true;
}

uint32_t hw_monotonic_millis(void)
{
    return HAL_GetTick();
}
