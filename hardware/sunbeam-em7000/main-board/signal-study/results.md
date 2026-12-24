# Results of the signal study, as worked out by run_study.py

Generated: do not edit. Every number is a figure of figures.json.

## Lines the field solver gives (0.2 mm track)

| Layer | Outer dielectric mm | Z0 ohm | Delay ps/mm | Capacitance pF/mm |
|---|---|---|---|---|
| F.Cu | 0.07 | 36.171 | 5.9773 | 0.16525 |
| F.Cu | 0.10 | 45.413 | 5.8803 | 0.12949 |
| F.Cu | 0.20 | 66.362 | 5.7296 | 0.08634 |
| In3.Cu | centred | 65.224 | 6.9169 | 0.10605 |

## Section 1: the nets

| Net | Length mm | Layers (mm) | Vias | Plane under | Longest run with no plane mm | Stub mm | Driver to pad: delay |
|---|---|---|---|---|---|---|---|
| SPI3_SCK | 43.196 | F 12.498, In3 30.698 | 2 | 95 % | 0.57 | 0 | R610.1 0.2796 ns (42.135 mm, straight 21.094); R655.1 0.02 ns (3.401 mm, straight 3.143) |
| RTD_SCK | 46.295 | B 27.46, F 13.735, In3 5.1 | 3 | 93 % | 0.59 | 0 | U620.12 0.1891 ns (32.156 mm, straight 27.349); U621.12 0.262 ns (43.656 mm, straight 31.676) |
| AMC_SCLK | 10.101 | F 10.101 | 0 | 80 % | 2.0 | 0 | R610.2 0.0594 ns (10.101 mm, straight 9.716) |
| SPI3_MOSI | 47.954 | F 16.015, In3 31.939 | 2 | 95 % | 0.6 | 0 | R611.1 0.2951 ns (44.561 mm, straight 26.582); R656.1 0.0414 ns (7.033 mm, straight 5.749) |
| RTD_MOSI | 43.429 | B 28.176, F 10.203, In3 5.05 | 3 | 93 % | 0.58 | 0 | U620.11 0.1793 ns (30.49 mm, straight 25.748); U621.11 0.2522 ns (41.99 mm, straight 30.719) |
| AMC_DIN | 8.214 | F 5.583, In3 2.631 | 2 | 59 % | 1.05 | 0 | R611.2 0.051 ns (8.214 mm, straight 7.219) |
| SPI3_MISO | 82.887 | B 39.378, F 15.533, In3 27.976 | 5 | 93 % | 0.6 | 0 | R613.2 0.2371 ns (36.18 mm, straight 26.363); TP610.1 0.1861 ns (27.517 mm, straight 22.776); U620.14 0.2126 ns (36.16 mm, straight 30.977); U621.14 0.2849 ns (47.659 mm, straight 36.336) |
| AMC_DOUT_PIN | 7.164 | F 7.164 | 0 | 73 % | 1.96 | 0 | R613.1 0.0421 ns (7.164 mm, straight 6.391) |
| AMC_CLKIN | 14.555 | B 10.655, F 3.9 | 2 | 70 % | 1.96 | 0 | TP602.1 0.0206 ns (3.5 mm, straight 3.5); U601.17 0.0856 ns (14.555 mm, straight 12.121) |
| AMC_CLK_OUT | 2.445 | F 2.445 | 0 | 100 % | 0.0 | 0 | Y601.3 0.0144 ns (2.445 mm, straight 2.319) |
| USB_DP | 32.471 | B 7.445, F 25.026 | 2 | 90 % | 1.19 | 0 | D401.1 0.1423 ns (24.199 mm, straight 20.746); D401.6 0.1557 ns (26.474 mm, straight 19.865); J402.1 0.1851 ns (31.471 mm, straight 19.079); TP411.1 0.0818 ns (13.918 mm, straight 12.816) |
| USB_DM | 29.271 | B 7.957, F 21.314 | 2 | 88 % | 1.19 | 0 | D401.3 0.1293 ns (21.997 mm, straight 19.294); D401.4 0.1427 ns (24.274 mm, straight 18.28); J402.2 0.1721 ns (29.271 mm, straight 16.653); TP412.1 0.0794 ns (13.506 mm, straight 11.963) |
| HSE_IN | 16.848 | B 1.0, F 6.355, In3 9.492 | 2 | 82 % | 0.61 | 0 | C414.1 0.0854 ns (12.842 mm, straight 11.328); TP406.1 0.0826 ns (12.367 mm, straight 12.161); Y401.1 0.0944 ns (14.373 mm, straight 13.371) |
| HSE_OUT | 13.711 | F 13.711 | 0 | 100 % | 0.0 | 0 | C415.1 0.0759 ns (12.911 mm, straight 8.405); Y401.2 0.0577 ns (9.805 mm, straight 9.638) |
| LSE_IN | 11.556 | F 11.556 | 0 | 100 % | 0.0 | 0 | C416.1 0.0425 ns (7.233 mm, straight 6.799); Y402.1 0.068 ns (11.556 mm, straight 7.773) |
| LSE_OUT | 6.998 | F 6.998 | 0 | 100 % | 0.0 | 0 | C417.1 0.0281 ns (4.776 mm, straight 4.755); Y402.2 0.0407 ns (6.928 mm, straight 5.267) |

## Section 2: worst overshoot or undershoot in volts, over both signals, three heights and every receiver or pad of its group

| Receiver | Clamp | 15 ohm 1 ns | 15 ohm 2.5 ns | 15 ohm 5 ns | 15 ohm 10 ns | 50 ohm 1 ns | 50 ohm 2.5 ns | 50 ohm 5 ns | 50 ohm 10 ns |
|---|---|---|---|---|---|---|---|---|---|
| MAX31865 pins (U620, U621 behind R655/R656) | no clamp | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| MAX31865 pins (U620, U621 behind R655/R656) | clamp diodes | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| AMC pins (U601 behind R610/R611) | no clamp | 0.18 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| AMC pins (U601 behind R610/R611) | clamp diodes | 0.18 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| Pads R610.1, R611.1 (before the 33 ohm) | no clamp | 0.23 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| Pads R610.1, R611.1 (before the 33 ohm) | clamp diodes | 0.23 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |

## Section 2: the maker's IBIS driver corner at GPIO speed Low (ibis-low-speed.yaml), worst overshoot / undershoot in volts over the three heights

| Node | SCK no clamp | SCK clamp diodes | MOSI no clamp | MOSI clamp diodes |
|---|---|---|---|---|
| MAX31865 pin U620 (.12 SCK, .11 MOSI) | 0.003 / 0.003 | 0.003 / 0.003 | 0.001 / 0.001 | 0.001 / 0.001 |
| MAX31865 pin U621 (.12 SCK, .11 MOSI) | 0.003 / 0.003 | 0.003 / 0.003 | 0.001 / 0.001 | 0.001 / 0.001 |
| AMC pin U601 (.18 SCLK, .20 DIN) | 0.101 / 0.101 | 0.101 / 0.101 | 0.102 / 0.102 | 0.102 / 0.102 |
| Pads R610.1, R611.1 | 0.104 / 0.104 | 0.104 / 0.104 | 0.101 / 0.101 | 0.101 / 0.101 |

## Section 2: the maker's IBIS driver corner at the fastest GPIO speed (ibis-fastest-speed.yaml), worst overshoot / undershoot in volts over the three heights

| Node | SCK no clamp | SCK clamp diodes | MOSI no clamp | MOSI clamp diodes |
|---|---|---|---|---|
| MAX31865 pin U620 (.12 SCK, .11 MOSI) | 0.059 / 0.059 | 0.067 / 0.067 | 0.038 / 0.038 | 0.038 / 0.038 |
| MAX31865 pin U621 (.12 SCK, .11 MOSI) | 0.078 / 0.078 | 0.088 / 0.088 | 0.056 / 0.056 | 0.055 / 0.055 |
| AMC pin U601 (.18 SCLK, .20 DIN) | 1.000 / 1.000 | 0.732 / 0.732 | 1.000 / 1.000 | 0.733 / 0.733 |
| Pads R610.1, R611.1 | 1.044 / 1.044 | 1.039 / 1.038 | 1.029 / 1.029 | 1.020 / 1.020 |

Largest number of threshold re-crossings in any run (both signals, every corner, every receiver): 0.

## Return path: delay the line and its load add at the controller's 70 percent threshold, ns

| Driver and output impedance | 0.07 mm | 0.10 mm | 0.20 mm |
|---|---|---|---|
| AMC.r100 | 6.4201 | 6.0879 | 5.6414 |
| AMC.r330 | 18.8694 | 17.9123 | 16.7586 |
| AMC.r660 | 36.7562 | 34.916 | 32.6964 |
| U620.r50 | 2.3982 | 2.2219 | 1.9504 |
| U620.r250 | 13.1721 | 12.5007 | 11.7027 |
| U621.r50 | 2.3301 | 2.2308 | 1.989 |
| U621.r250 | 13.1658 | 12.4933 | 11.6819 |

## Read-back budget

| Figure | Value |
|---|---|
| budget.amc.added_ns | 36.756 |
| budget.amc.margin_ns.2mhz | 187.991 |
| budget.amc.margin_ns.4mhz | 62.991 |
| budget.amc.margin_ns.5mhz | 37.991 |
| budget.amc.total_ns | 62.009 |
| budget.max31865.added_ns | 13.172 |
| budget.max31865.margin_ns.2mhz | 151.576 |
| budget.max31865.margin_ns.4mhz | 26.576 |
| budget.max31865.margin_ns.5mhz | 1.576 |
| budget.max31865.total_ns | 98.424 |
| budget.miso.h0.07.load_pf | 37.025 |
| budget.miso.h0.10.load_pf | 34.805 |
| budget.miso.h0.20.load_pf | 32.126 |
| budget.sck_arrival_ns | 3.252 |

## Section 3: board stray capacitance per node, pF

| Node | Track mm | 0.07 mm | 0.10 mm | 0.20 mm |
|---|---|---|---|---|
| HSE_IN | 16.848 | 6.903 | 5.476 | 3.8 |
| HSE_OUT | 13.711 | 5.603 | 4.111 | 2.352 |
| LSE_IN | 11.556 | 3.615 | 2.69 | 1.594 |
| LSE_OUT | 6.998 | 2.862 | 2.1 | 1.201 |

| Figure | Value |
|---|---|
| crystal.hse.an4938.margin | 2.5449 |
| crystal.hse.high_corner.cl_pf | 21.371 |
| crystal.hse.high_corner.margin | 2.3048 |
| crystal.hse.low_corner.cl_pf | 18.281 |
| crystal.hse.low_corner.margin | 2.9028 |
| crystal.hse.nominal.cl_pf | 19.891 |
| crystal.hse.nominal.margin | 2.5656 |
| crystal.lse.high_corner.cl_pf | 13.566 |
| crystal.lse.high_corner.margin | 1.0721 |
| crystal.lse.low_corner.cl_pf | 11.748 |
| crystal.lse.low_corner.margin | 1.3998 |
| crystal.lse.nominal.cl_pf | 12.696 |
| crystal.lse.nominal.margin | 1.2128 |

## Section 4: worst-case step injected onto each sense input

| Input | Filter nF | 0.07 mm uV | 0.10 mm uV | 0.20 mm uV | One converter step uV | Worst / step | Corner shift % |
|---|---|---|---|---|---|---|---|
| NTC_COF | 47.0 | 7.33117 | 8.21157 | 13.07692 | 50.35 | 0.2597 | 0.0198 |
| NTC_STM | 47.0 | 3.32533 | 3.7414 | 5.95801 | 50.35 | 0.118323 | 0.0134 |
| NTC_WAND | 47.0 | 0.23535 | 0.25142 | 0.32182 | 50.35 | 0.006391 | 0.0055 |
| STMP_AN | 47.0 | 0.52369 | 0.57097 | 0.82136 | 50.35 | 0.016312 | 0.0027 |
| BREW_AN | 47.0 | 0.8186 | 0.86362 | 1.07907 | 50.35 | 0.02143 | 0.0108 |
| SPARE_AN2 | 47.0 | 0.59862 | 0.61776 | 0.70119 | 50.35 | 0.013925 | 0.0063 |
| CURR1_AN | 47.0 | 1.27134 | 1.37208 | 1.89319 | 50.35 | 0.037598 | 0.0053 |
| CURR2_AN | 47.0 | 0.4785 | 0.4984 | 0.58752 | 50.35 | 0.011668 | 0.0033 |
| VREF+ | 1000.0 | 0.04578 | 0.04647 | 0.04973 | 50.35 | 0.000988 | 0.0005 |
| PT1_RTDINP | 100.0 | 0.11773 | 0.1349 | 0.22806 | 62.56 | 0.003645 | 0.0046 |
| PT2_RTDINP | 100.0 | 0.17792 | 0.20666 | 0.35985 | 62.56 | 0.005752 | 0.004 |
| WT1_SN_RAW | 100.0 | 0.11566 | 0.11875 | 0.13223 | 0.002384 | 55.462486 | 0.0047 |
| WT1_SP_RAW | 100.0 | 0.10979 | 0.11074 | 0.11486 | 0.002384 | 48.177423 | 0.0046 |
| WT2_SN_RAW | 100.0 | 7e-05 | 8e-05 | 0.00014 | 0.002384 | 0.059057 | 0.0017 |
| WT2_SP_RAW | 100.0 | 0.0 | 0.0 | 0.0 | 0.002384 | 0.0 | 0.0021 |
| WT1_INA_N | 100.0 | 0.0 | 0.0 | 0.0 | 0.002384 | 0.0 | 0.0005 |
| WT1_INA_P | 100.0 | 0.0 | 0.0 | 0.0 | 0.002384 | 0.0 | 0.0005 |
| WT2_INA_N | 100.0 | 0.00987 | 0.01169 | 0.02005 | 0.002384 | 8.409724 | 0.0015 |
| WT2_INA_P | 100.0 | 0.2458 | 0.24992 | 0.26963 | 0.002384 | 113.08986 | 0.0015 |
| AMC_AIN0P | 4.7 | 0.0 | 0.0 | 0.0 | 0.00447 | 0.0 | 0.014 |
| AMC_AIN1P | 4.7 | 0.0 | 0.0 | 0.0 | 0.00447 | 0.0 | 0.0145 |

| Figure | Value |
|---|---|
| sense4.0.8_to_2_mm | 613.14 |
| sense4.mains_within_2_mm | 0.0 |
| sense4.nets | 58.0 |
| sense4.noisy_fast_5v_mains_3v3_within_0.8_mm | 137.47 |
| sense4.noisy_fast_5v_mains_within_0.8_mm | 118.18 |
| sense4.within_0.8_mm | 461.39 |
| shunt.kelvin_mm | 45.523 |
| shunt.loop_area_mm2 | 33.025 |
| shunt.mutual_nh_upper | 2.2837 |
| shunt.pickup_pct_of_signal | 0.05265 |
| shunt.pickup_uv_rms_at_11a | 7.892 |
| shunt.trunk_segments | 19.0 |

## Section 5: supply impedance at each supply pin, ohm (base corner), and the first frequency above 1.4 ohm, MHz (base, pessimistic; -1 none to 1 GHz)

| Pin | Capacitors (distance, joined by) | 1 MHz | 10 MHz | 100 MHz | First above 1.4 base | pessimistic |
|---|---|---|---|---|---|---|
| U401.6 (+3V3) | C404 100 nF 2.3 mm (track), C405 100 nF 4.8 mm (track), C401 100 nF 6.7 mm (pour), C407 4700 nF 27.2 mm (pour), C305 22000 nF 31.0 mm (pour), C304 22000 nF 32.0 mm (pour), C610 1000 nF 38.6 mm (pour) | 0.007 | 0.0172 | 0.2471 | 595.66 | 446.68 |
| U401.11 (+3V3) | C404 100 nF 3.4 mm (pour), C405 100 nF 5.6 mm (pour), C401 100 nF 9.1 mm (pour), C407 4700 nF 28.2 mm (pour), C305 22000 nF 30.0 mm (pour), C304 22000 nF 30.9 mm (pour), C610 1000 nF 38.9 mm (pour) | 0.007 | 0.0163 | 0.2545 | 562.34 | 446.68 |
| U401.27 (+3V3) | C403 100 nF 4.1 mm (pour), C404 100 nF 12.0 mm (pour), C405 100 nF 13.6 mm (pour), C305 22000 nF 25.9 mm (pour), C304 22000 nF 26.1 mm (pour), C407 4700 nF 31.2 mm (pour), C610 1000 nF 39.2 mm (pour) | 0.0069 | 0.0151 | 0.2565 | 562.34 | 446.68 |
| U401.50 (+3V3) | C406 100 nF 3.3 mm (track), C403 100 nF 11.7 mm (pour), C305 22000 nF 14.4 mm (pour), C304 22000 nF 14.9 mm (pour), C407 4700 nF 23.9 mm (pour), C610 1000 nF 28.9 mm (pour) | 0.0067 | 0.0259 | 0.3008 | 473.15 | 375.84 |
| U401.75 (+3V3) | C402 100 nF 3.4 mm (pour), C407 4700 nF 12.4 mm (pour), C401 100 nF 13.4 mm (pour), C305 22000 nF 20.4 mm (pour), C304 22000 nF 22.1 mm (pour), C610 1000 nF 23.1 mm (pour) | 0.0069 | 0.0246 | 0.2975 | 473.15 | 375.84 |
| U401.100 (+3V3) | C401 100 nF 2.2 mm (track), C404 100 nF 5.8 mm (pour), C405 100 nF 7.4 mm (pour), C407 4700 nF 24.4 mm (pour), C305 22000 nF 31.7 mm (pour), C304 22000 nF 32.9 mm (pour), C610 1000 nF 36.7 mm (pour) | 0.007 | 0.0216 | 0.2455 | 595.66 | 446.68 |
| U601.13 (+3V3) | C609 1 nF 4.4 mm (track), C610 1000 nF 6.0 mm (track), C407 4700 nF 19.7 mm (pour), C305 22000 nF 23.9 mm (pour), C304 22000 nF 25.5 mm (pour) | 0.0069 | 0.0464 | 2.4668 | 94.41 | 94.41 |
| U620.19 (+3V3) | C641 100 nF 1.8 mm (track), C647 100 nF 16.4 mm (pour), C646 100 nF 20.7 mm (pour), C407 4700 nF 28.2 mm (pour), C610 1000 nF 37.7 mm (pour), C305 22000 nF 51.4 mm (pour), C304 22000 nF 53.5 mm (pour) | 0.0072 | 0.0163 | 0.2454 | 595.66 | 446.68 |
| U620.20 (+3V3) | C641 100 nF 1.9 mm (pour), C647 100 nF 16.3 mm (pour), C646 100 nF 20.6 mm (pour), C407 4700 nF 28.8 mm (pour), C610 1000 nF 38.3 mm (pour), C305 22000 nF 52.0 mm (pour), C304 22000 nF 54.1 mm (pour) | 0.0072 | 0.0145 | 0.2574 | 562.34 | 421.7 |
| U621.19 (+3V3) | C647 100 nF 5.9 mm (pour), C641 100 nF 8.7 mm (pour), C646 100 nF 10.2 mm (pour), C407 4700 nF 30.1 mm (pour), C610 1000 nF 35.9 mm (pour), C305 22000 nF 52.7 mm (pour), C304 22000 nF 54.9 mm (pour) | 0.0072 | 0.0161 | 0.2573 | 562.34 | 446.68 |
| U621.20 (+3V3) | C647 100 nF 5.8 mm (pour), C641 100 nF 8.8 mm (pour), C646 100 nF 10.1 mm (pour), C407 4700 nF 30.7 mm (pour), C610 1000 nF 36.6 mm (pour), C305 22000 nF 53.4 mm (pour), C304 22000 nF 55.5 mm (pour) | 0.0072 | 0.0162 | 0.2573 | 562.34 | 446.68 |
| U630.1 (+5V_WT1) | C674 100 nF 3.1 mm (pour), C671 10000 nF 20.8 mm (pour) | 0.0134 | 0.0682 | 0.8024 | 177.83 | 133.35 |
| U630.3 (+5V_WT1) | C674 100 nF 1.9 mm (track), C671 10000 nF 18.3 mm (pour) | 0.0135 | 0.2172 | 0.6349 | 223.87 | 158.49 |
| U630.16 (+3V3) | C401 100 nF 18.0 mm (pour), C642 100 nF 18.5 mm (pour), C673 100 nF 20.8 mm (pour), C407 4700 nF 25.5 mm (pour), C610 1000 nF 39.4 mm (pour), C305 22000 nF 44.3 mm (pour), C304 22000 nF 46.1 mm (pour) | 0.0071 | 0.0094 | 0.2722 | 530.88 | 421.7 |
| U631.1 (+5V_WT2) | C679 100 nF 3.5 mm (pour), C676 10000 nF 17.6 mm (track) | 0.026 | 0.0413 | 1.2129 | 5.31 | 94.41 |
| U631.3 (+5V_WT2) | C679 100 nF 2.4 mm (track), C676 10000 nF 20.1 mm (pour) | 0.0135 | 0.1243 | 0.7262 | 199.53 | 149.62 |
| U631.16 (+3V3) | C407 4700 nF 5.9 mm (pour), C402 100 nF 6.9 mm (pour), C610 1000 nF 20.0 mm (pour), C305 22000 nF 26.3 mm (pour), C304 22000 nF 28.4 mm (pour) | 0.0069 | 0.1344 | 0.3603 | 398.11 | 316.23 |

## Section 6: bring-up access points on the board as it stands

| Signal | Test point on its net |
|---|---|
| SPI3_SCK | none: probe at R610.1 |
| SPI3_MOSI | none: probe at R611.1 |
| RTD_SCK | none: probe at R655.2 |
| RTD_MOSI | none: probe at R656.2 |
| AMC_SCLK | none: probe at R610.2 |
| AMC_DIN | none: probe at R611.2 |
| SPI3_MISO | TP610 |
| AMC_CLKIN | TP602 |
| USB_DP | TP411 |
| USB_DM | TP412 |
| HSE_IN | TP406 |
| LSE_IN | none: probe at C416.1 |
| NTC_COF | TP501 |
| NTC_STM | TP502 |
| NTC_WAND | TP503 |
| STMP_AN | TP527 |
| BREW_AN | TP529 |
| SPARE_AN2 | TP531 |
| CURR1_AN | TP570 |
| CURR2_AN | TP571 |
| VREF+ | TP402 |
| PT1_RTDINP | TP621 |
| PT2_RTDINP | TP623 |
| WT1_INA_P | TP671 |
| WT2_INA_P | TP673 |
| AMC_AIN1P | none: probe at C601.1 |
| +3V3 | none: probe at C401.1 |
| +3V3A | TP403 |
| +5V | TP206 |
