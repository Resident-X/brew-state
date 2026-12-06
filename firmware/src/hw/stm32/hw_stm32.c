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
 * board's signal study asks for, and sends nothing on it: the exchanges with
 * those chips belong to the drivers that make them. The emulation tier reads the
 * edge and clock settings the built artefact applies and judges them.
 */
#include "hw_stm32.h"

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "stm32h7xx_hal.h"

#include "converter_scaling.h"
#include "hw_interface.h"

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
    SENSOR_INPUT_NONE /* HW_SENSOR_STEAM_KNOB */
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
    { NULL, 0u }           /* HW_SENSOR_STEAM_KNOB */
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

bool hw_stm32_init(void)
{
    peripherals_ready = false;

    if (HAL_Init() != HAL_OK) {
        return false;
    }
    if (!init_analogue_inputs()) {
        return false;
    }
    if (!init_outputs()) {
        return false;
    }
    if (!init_serial_bus()) {
        return false;
    }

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
    hw_reading_t reading = { HW_READING_FAILED, 0 };
    ADC_ChannelConfTypeDef selection = { 0 };

    if ((unsigned)channel >= (unsigned)HW_SENSOR_CHANNEL_COUNT) {
        reading.status = HW_READING_ABSENT;
        return reading;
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

uint32_t hw_monotonic_millis(void)
{
    return HAL_GetTick();
}
