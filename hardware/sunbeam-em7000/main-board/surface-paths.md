# Surface paths of the main board with the part bodies counted

The pre-order check measures the bare board. A part's body that stands less than 1 mm off the board, or less than 1 mm from the body beside it, bridges that gap at pollution degree 2, so the shortest surface path can run up a lead, over a body and across a slot. This record lists every such path between mains and low voltage that is under the 10.0 mm the separation basis signs, on the finished board.

**What was run.** `python3 hardware/tools/surface_paths.py --board hardware/sunbeam-em7000/main-board/main-board.kicad_pcb --bodies hardware/sunbeam-em7000/main-board/part-bodies.yaml --basis hardware/sunbeam-em7000/separation-basis.yaml`, on 2026-12-24, on the board file with sha256 `9c8bd7985b2501d3e07a213cb3bad7b9b88f0b98b6594683de9fa923b456c759`. The check fails by design, since it lists each path under 10.0 mm and does not read what the owner has accepted.

**Method and grid.** The board's faces, edges and slots and every face of every body are surfaces on a 0.1 mm grid, and a distance is good to about 0.1 mm. A gap in air under 1 mm is crossed in a straight line. Leads, feet, pads, tracks and ground pours are metal. "Nominal" has each part at its nominal size and place. "Limits" is the shortest path found with each part at the worst of its maker's sizes and stand-off and up to 0.2 mm out of place both ways along both axes. The search shows a path that exists and does not prove that no combination gives a shorter one. The bodies and their makers' documents are in `part-bodies.yaml`. Q701, Q711 and R614 have no recorded body and are taken as blocks over their pads and courtyard resting on the board, which can only shorten a path. All figures are calculated; no built board has been measured.

**Result.** The least path between mains and low voltage is 6.00 mm, across U602's own body. Every path under 10.0 mm is at U601, U602, U701, U711, K731 or K741, and each is at least the distance the owner accepted there. The last column names the acceptance; `../separation-basis.yaml` states it in the barrier texts.

**The same method on the board before the change.** With U602 and U701 at their old places it gives 2.59 mm at the limits (4.34 mm nominal), from U701 pin 4 to U602 pin 3 and from U711 pin 6 to U602 pin 4. The 2.7 to 2.8 mm found before the build moved each part along one axis only.

## Mains to low voltage, under 10.0 mm

| From (mains) | To (low voltage) | Nominal, mm | Limits, mm | Bodies crossed | Accepted by the owner |
| --- | --- | --- | --- | --- | --- |
| U602.1 `NEUTRAL` | U602.4 `ZC_IN` | 7.36 | 6.00 | U602 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | U602.3 `GND` | 7.36 | 6.00 | U602 | 5.06 mm (2026-12-23) |
| U602.1 `NEUTRAL` | U711.1 `PUMP_S_LED_A` | 7.89 | 6.15 | U602, U711 | 5.06 mm (2026-12-23) |
| U711.6 `PUMP_S_TRIAC_G` | U602.4 `ZC_IN` | 7.88 | 6.15 | U602, U711 | 5.06 mm (2026-12-23) |
| U602.1 `NEUTRAL` | track or pour `GND` | 7.18 | 6.29 | U602 | 5.06 mm (2026-12-23) |
| U701.6 `PUMP_C_TRIAC_G` | K731.A2 `VALVE_2W_COIL_K` | 7.81 | 6.52 | K731, U701 | 5.06 mm (2026-12-23) |
| U701.6 `PUMP_C_TRIAC_G` | track or pour `GND` | 8.08 | 6.65 | U701 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | track or pour `GND` | 7.59 | 6.65 | U711 | 5.06 mm (2026-12-23) |
| U711.6 `PUMP_S_TRIAC_G` | track or pour `GND` | 7.58 | 6.65 | U711 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | U701.3 | 7.90 | 6.76 | U701 | 5.06 mm (2026-12-23) |
| U701.6 `PUMP_C_TRIAC_G` | U701.1 `PUMP_C_LED_A` | 7.90 | 6.76 | U701 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | U711.3 | 7.90 | 6.76 | U711 | 5.06 mm (2026-12-23) |
| U711.6 `PUMP_S_TRIAC_G` | U711.1 `PUMP_S_LED_A` | 7.90 | 6.76 | U711 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | track or pour `GND` | 7.77 | 6.93 | U602 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | U602.3 `GND` | 9.11 | 7.21 | U602, U701 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | track or pour `GND` | 8.74 | 7.33 | U701 | 5.06 mm (2026-12-23) |
| U602.1 `NEUTRAL` | U602.3 `GND` | 7.91 | 7.37 | U602 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | U602.4 `ZC_IN` | 7.91 | 7.37 | U602 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | U701.3 | 8.21 | 7.43 | U602 | 5.06 mm (2026-12-23) |
| U711.5 | U711.2 `PUMP_S_LED_K` | 7.90 | 7.47 | U711 | 5.06 mm (2026-12-23) |
| U701.5 | U701.2 `PUMP_C_LED_K` | 7.90 | 7.47 | U701 | 5.06 mm (2026-12-23) |
| U711.5 | track or pour `GND` | 8.48 | 7.48 | U711 | 5.06 mm (2026-12-23) |
| U711.5 | U602.4 `ZC_IN` | 8.82 | 7.49 | U711 | 5.06 mm (2026-12-23) |
| U602.1 `NEUTRAL` | U711.2 `PUMP_S_LED_K` | 8.81 | 7.49 | U711 | 5.06 mm (2026-12-23) |
| U601.1 `AMC_DCDC_OUT` | U601.20 `AMC_DIN` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.10 `AMC_AIN0N` | U601.11 `AMC_RESET` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.2 `AMC_DCDC_HGND` | U601.19 `AMC_CS_PIN` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | U601.12 `AMC_DOUT_PIN` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.18 `AMC_SCLK` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.13 `+3V3` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.17 `AMC_CLKIN` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.14 `AMC_DCDC_CAP` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.16 `AMC_DRDY` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.15 `GND` | 7.64 | 7.61 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `PUMP_S_OPTO_MT` | track or pour `GND` | 7.82 | 7.65 | K741 | 5.06 mm at K741 (2026-12-24) |
| U711.5 | U711.1 `PUMP_S_LED_A` | 7.97 | 7.65 | U711 | 5.06 mm (2026-12-23) |
| U601.2 `AMC_DCDC_HGND` | U601.18 `AMC_SCLK` | 7.68 | 7.65 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | U601.13 `+3V3` | 7.68 | 7.65 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.19 `AMC_CS_PIN` | 7.68 | 7.65 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.12 `AMC_DOUT_PIN` | 7.68 | 7.65 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.15 `GND` | 7.68 | 7.65 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.16 `AMC_DRDY` | 7.68 | 7.65 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U701.5 | track or pour `GND` | 8.67 | 7.66 | U701 | 5.06 mm (2026-12-23) |
| U701.5 | U701.3 | 7.97 | 7.66 | U701 | 5.06 mm (2026-12-23) |
| U701.5 | U701.1 `PUMP_C_LED_A` | 7.97 | 7.66 | U701 | 5.06 mm (2026-12-23) |
| U601.1 `AMC_DCDC_OUT` | U601.19 `AMC_CS_PIN` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.10 `AMC_AIN0N` | U601.12 `AMC_DOUT_PIN` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.2 `AMC_DCDC_HGND` | U601.20 `AMC_DIN` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | U601.11 `AMC_RESET` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.17 `AMC_CLKIN` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.14 `AMC_DCDC_CAP` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.18 `AMC_SCLK` | 7.70 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.13 `+3V3` | 7.70 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.16 `AMC_DRDY` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.15 `GND` | 7.69 | 7.66 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.17 `AMC_CLKIN` | 7.70 | 7.67 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.14 `AMC_DCDC_CAP` | 7.70 | 7.67 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U711.5 | U711.3 | 7.97 | 7.67 | U711 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | U701.2 `PUMP_C_LED_K` | 7.97 | 7.67 | U701 | 5.06 mm (2026-12-23) |
| U711.6 `PUMP_S_TRIAC_G` | U711.2 `PUMP_S_LED_K` | 7.97 | 7.67 | U711 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | U711.2 `PUMP_S_LED_K` | 7.97 | 7.67 | U711 | 5.06 mm (2026-12-23) |
| U701.6 `PUMP_C_TRIAC_G` | U701.2 `PUMP_C_LED_K` | 7.97 | 7.67 | U701 | 5.06 mm (2026-12-23) |
| U711.6 `PUMP_S_TRIAC_G` | U602.3 `GND` | 9.10 | 7.68 | U602, U711 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | U711.1 `PUMP_S_LED_A` | 8.86 | 7.68 | U602, U711 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_S_OPTO_MT` | U711.3 | 8.50 | 7.72 | K741, U711 | 5.06 mm (2026-12-23) and at K741 (2026-12-24) |
| U601.5 `AMC_HGND` | U601.14 `AMC_DCDC_CAP` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.17 `AMC_CLKIN` | 7.89 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.19 `AMC_CS_PIN` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.12 `AMC_DOUT_PIN` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.20 `AMC_DIN` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.11 `AMC_RESET` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.15 `GND` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.16 `AMC_DRDY` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.2 `AMC_DCDC_HGND` | U601.17 `AMC_CLKIN` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | U601.14 `AMC_DCDC_CAP` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.1 `AMC_DCDC_OUT` | U601.18 `AMC_SCLK` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.10 `AMC_AIN0N` | U601.13 `+3V3` | 7.88 | 7.85 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.18 `AMC_SCLK` | 7.91 | 7.87 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.13 `+3V3` | 7.91 | 7.87 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.16 `AMC_DRDY` | 7.91 | 7.87 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.15 `GND` | 7.91 | 7.87 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `PUMP_C_OPTO_MT` | U701.3 | 9.22 | 7.92 | U701 | 5.06 mm (2026-12-23) |
| U701.5 | K731.A2 `VALVE_2W_COIL_K` | 9.11 | 8.00 | K731, U701 | 5.06 mm (2026-12-23) |
| U601.10 `AMC_AIN0N` | R614.2 `AMC_CS_PIN` | 8.33 | 8.14 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.13 `+3V3` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.18 `AMC_SCLK` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.19 `AMC_CS_PIN` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.12 `AMC_DOUT_PIN` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.15 `GND` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.16 `AMC_DRDY` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.20 `AMC_DIN` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.11 `AMC_RESET` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.14 `AMC_DCDC_CAP` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.17 `AMC_CLKIN` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.1 `AMC_DCDC_OUT` | U601.17 `AMC_CLKIN` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.10 `AMC_AIN0N` | U601.14 `AMC_DCDC_CAP` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.2 `AMC_DCDC_HGND` | U601.16 `AMC_DRDY` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | U601.15 `GND` | 8.29 | 8.26 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | U701.1 `PUMP_C_LED_A` | 8.60 | 8.26 | U701 | 5.06 mm (2026-12-23) |
| U701.6 `PUMP_C_TRIAC_G` | U701.3 | 8.60 | 8.26 | U701 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | U711.1 `PUMP_S_LED_A` | 8.60 | 8.26 | U711 | 5.06 mm (2026-12-23) |
| U711.6 `PUMP_S_TRIAC_G` | U711.3 | 8.60 | 8.26 | U711 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | U701.2 `PUMP_C_LED_K` | 9.55 | 8.34 | U602, U701 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | U602.4 `ZC_IN` | 9.90 | 8.46 | U602, U701 | 5.06 mm (2026-12-23) |
| track or pour `NEUTRAL` | U602.4 `ZC_IN` | 9.49 | 8.55 | U602 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_OPTO_MT` | U701.2 `PUMP_C_LED_K` | 9.54 | 8.58 | U701 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_OPTO_MT` | U602.3 `GND` | 9.48 | 8.59 | U602 | 5.06 mm (2026-12-23) |
| U602.1 `NEUTRAL` | U701.3 | 9.35 | 8.60 | U602 | 5.06 mm (2026-12-23) |
| U601.9 `AMC_AIN0P` | R614.2 `AMC_CS_PIN` | 8.68 | 8.63 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U701.6 `PUMP_C_TRIAC_G` | track or pour `VALVE_2W_COIL_K` | 10.03 | 8.64 | K731, U701 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_S_OPTO_MT` | U711.2 `PUMP_S_LED_K` | 9.47 | 8.69 | U711 | 5.06 mm (2026-12-23) |
| U701.5 | U602.3 `GND` | 10.23 | 8.69 | U602, U701 | 5.06 mm (2026-12-23) |
| U701.5 | track or pour `PUMP_C_LED_K` | 9.62 | 8.70 | U701 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | track or pour `PUMP_C_LED_K` | 9.69 | 8.72 | U701 | 5.06 mm (2026-12-23) |
| U601.10 `AMC_AIN0N` | track or pour `AMC_CS_PIN` | 8.91 | 8.75 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.12 `AMC_DOUT_PIN` | 8.83 | 8.79 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.19 `AMC_CS_PIN` | 8.83 | 8.79 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.2 `AMC_DCDC_HGND` | U601.15 `GND` | 8.83 | 8.80 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | U601.16 `AMC_DRDY` | 8.83 | 8.80 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.14 `AMC_DCDC_CAP` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.17 `AMC_CLKIN` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.13 `+3V3` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.18 `AMC_SCLK` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.1 `AMC_DCDC_OUT` | U601.16 `AMC_DRDY` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.10 `AMC_AIN0N` | U601.15 `GND` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | U601.20 `AMC_DIN` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.11 `AMC_RESET` | 8.88 | 8.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `ZC_LED_A` | U602.3 `GND` | 9.79 | 8.85 | U602 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_TRIAC_G` | K731.A2 `VALVE_2W_COIL_K` | 10.36 | 8.85 | U701 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | U602.4 `ZC_IN` | 10.32 | 8.87 | U711 | 5.06 mm (2026-12-23) |
| U602.1 `NEUTRAL` | U711.3 | 10.33 | 8.87 | U711 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_S_TRIAC_G` | U602.4 `ZC_IN` | 9.80 | 8.89 | U602 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_S_TRIAC_G` | track or pour `GND` | 9.24 | 8.94 | U602 | 5.06 mm (2026-12-23) |
| track or pour `NEUTRAL` | track or pour `GND` | 8.96 | 8.94 | U602 | 5.06 mm (2026-12-23) |
| U701.6 `PUMP_C_TRIAC_G` | track or pour `PUMP_C_LED_K` | 10.05 | 8.97 | U701 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_S_TRIAC_G` | U711.1 `PUMP_S_LED_A` | 9.92 | 8.97 | U711 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | K741.A1 `+5V` | 9.85 | 8.99 | K741, U711 | 5.06 mm (2026-12-23) and at K741 (2026-12-24) |
| track or pour `NEUTRAL` | U711.1 `PUMP_S_LED_A` | 9.63 | 9.12 | U602, U711 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_TRIAC_G` | track or pour `GND` | over 10.6 | 9.15 | U701 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_TRIAC_G` | U701.1 `PUMP_C_LED_A` | 10.45 | 9.17 | U701 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_OPTO_MT` | track or pour `GND` | 9.63 | 9.18 | U602 | 5.06 mm (2026-12-23) |
| U601.9 `AMC_AIN0P` | track or pour `AMC_CS_PIN` | 9.26 | 9.23 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U602.1 `NEUTRAL` | track or pour `ZC_IN` | 9.28 | 9.28 | U602 | 5.06 mm (2026-12-23) |
| U601.8 `AMC_AIN1P` | R614.2 `AMC_CS_PIN` | 9.33 | 9.29 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U711.5 | track or pour `PUMP_S_LED_K` | 10.44 | 9.31 | Q711, U711 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | track or pour `ZC_IN` | 9.35 | 9.34 | U602 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_OPTO_MT` | U701.1 `PUMP_C_LED_A` | over 10.6 | 9.38 | U701 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | track or pour `PUMP_S_LED_K` | 10.51 | 9.38 | Q711, U711 | 5.06 mm (2026-12-23) |
| track or pour `ZC_LED_A` | U602.4 `ZC_IN` | 9.93 | 9.40 | U602 | 5.06 mm (2026-12-23) |
| track or pour `NEUTRAL` | U602.3 `GND` | 9.93 | 9.41 | U602 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_OPTO_MT` | U602.4 `ZC_IN` | 10.16 | 9.48 | U602 | 5.06 mm (2026-12-23) |
| U711.5 | U602.3 `GND` | 10.56 | 9.51 | U602, U711 | 5.06 mm (2026-12-23) |
| U601.5 `AMC_HGND` | U601.11 `AMC_RESET` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | U601.20 `AMC_DIN` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.1 `AMC_DCDC_OUT` | U601.15 `GND` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.10 `AMC_AIN0N` | U601.16 `AMC_DRDY` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.2 `AMC_DCDC_HGND` | U601.14 `AMC_DCDC_CAP` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | U601.17 `AMC_CLKIN` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U602.2 `ZC_LED_A` | U711.2 `PUMP_S_LED_K` | 10.27 | 9.51 | U602, U711 | 5.06 mm (2026-12-23) |
| U601.4 `AMC_HLDO_OUT` | U601.12 `AMC_DOUT_PIN` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | U601.19 `AMC_CS_PIN` | 9.55 | 9.51 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.3 `AMC_HLDO_IN` | U601.13 `+3V3` | 9.61 | 9.57 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | U601.18 `AMC_SCLK` | 9.61 | 9.57 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `ZC_LED_A` | track or pour `GND` | 9.69 | 9.58 | U602 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_S_OPTO_MT` | U711.1 `PUMP_S_LED_A` | over 10.6 | 9.58 | U711 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | K731.A2 `VALVE_2W_COIL_K` | over 10.6 | 9.61 | K731, U701 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_S_TRIAC_G` | U711.2 `PUMP_S_LED_K` | 10.56 | 9.62 | U711 | 5.06 mm (2026-12-23) |
| U701.4 `PUMP_C_OPTO_MT` | Q701.3 `PUMP_C_LED_K` | over 10.6 | 9.63 | Q701, U701 | 5.06 mm (2026-12-23) |
| U711.5 | Q711.3 `PUMP_S_LED_K` | over 10.6 | 9.66 | Q711, U711 | 5.06 mm (2026-12-23) |
| U601.10 `AMC_AIN0N` | R614.1 `+3V3` | 9.80 | 9.66 | U601, R614 | about 7.6 mm across U601 (2026-12-23) |
| U711.6 `PUMP_S_TRIAC_G` | track or pour `PUMP_S_LED_K` | over 10.6 | 9.67 | Q711, U711 | 5.06 mm (2026-12-23) |
| U602.2 `ZC_LED_A` | track or pour `PUMP_C_LED_K` | 10.37 | 9.69 | U602 | 5.06 mm (2026-12-23) |
| track or pour `AMC_HLDO_IN` | U601.18 `AMC_SCLK` | 9.74 | 9.71 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U701.5 | Q701.3 `PUMP_C_LED_K` | over 10.6 | 9.72 | Q701, U701 | 5.06 mm (2026-12-23) |
| U711.4 `PUMP_S_OPTO_MT` | Q711.3 `PUMP_S_LED_K` | over 10.6 | 9.73 | Q711, U711 | 5.06 mm (2026-12-23) |
| track or pour `PUMP_C_OPTO_MT` | track or pour `PUMP_C_LED_K` | over 10.6 | 9.73 | U701 | 5.06 mm (2026-12-23) |
| track or pour `AMC_HLDO_IN` | U601.17 `AMC_CLKIN` | 9.78 | 9.75 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `PUMP_C_TRIAC_G` | U701.2 `PUMP_C_LED_K` | over 10.6 | 9.76 | U701 | 5.06 mm (2026-12-23) |
| track or pour `AMC_HLDO_IN` | U601.19 `AMC_CS_PIN` | 9.85 | 9.82 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | track or pour `AMC_CS_PIN` | 9.87 | 9.83 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `AMC_DCDC_HGND` | U601.19 `AMC_CS_PIN` | 9.87 | 9.84 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.6 | track or pour `GND` | 9.89 | 9.86 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `PUMP_S_OPTO_MT` | K741.A1 `+5V` | 10.01 | 9.87 | K741 | 5.06 mm at K741 (2026-12-24) |
| track or pour `AMC_DCDC_HGND` | U601.20 `AMC_DIN` | 9.91 | 9.88 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | track or pour `GND` | 9.93 | 9.90 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `AMC_HLDO_IN` | U601.16 `AMC_DRDY` | 9.93 | 9.90 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `PUMP_S_TRIAC_G` | U602.3 `GND` | 10.48 | 9.91 | U602 | 5.06 mm (2026-12-23) |
| track or pour `AMC_HGND` | U601.16 `AMC_DRDY` | 9.97 | 9.94 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.8 `AMC_AIN1P` | track or pour `+3V3` | 9.97 | 9.94 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `AMC_AIN0P` | U601.12 `AMC_DOUT_PIN` | 9.97 | 9.94 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `AMC_DCDC_OUT` | U601.20 `AMC_DIN` | 9.97 | 9.94 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `AMC_DCDC_HGND` | U601.18 `AMC_SCLK` | 9.98 | 9.95 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.5 `AMC_HGND` | track or pour `GND` | 10.00 | 9.97 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.9 `AMC_AIN0P` | track or pour `+3V3` | 10.00 | 9.97 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `AMC_AIN0P` | U601.11 `AMC_RESET` | 10.01 | 9.98 | U601 | about 7.6 mm across U601 (2026-12-23) |
| U601.7 `AMC_AIN1N` | track or pour `+3V3` | 10.01 | 9.98 | U601 | about 7.6 mm across U601 (2026-12-23) |
| track or pour `AMC_HGND` | U601.17 `AMC_CLKIN` | 10.01 | 9.98 | U601 | about 7.6 mm across U601 (2026-12-23) |

## Between two mains nets

The check lists a path between two mains nets only where a body or lead makes it shorter than the bare board does. These are the ones at the optocouplers and the interlock relay. The owner's acceptances, each at the makers' limits: `LINE` to `LINE1` over K201's open contact at 3.0 mm, `LINE_IN` to `LINE1` over K201's body at 4.86 mm, pin 5 to pins 4 and 6 of U701 and U711 at 0.33 mm, and U602 pin 2 to U701 pin 4 at 1.98 mm, all on 2026-12-24. Pin 5 is joined to nothing outside the part, but it stands between pins 4 and 6, so the two gaps beside it share the mains voltage between those pins. The copper of `PUMP_C_OPTO_MT` to U701 pin 5 is covered by the entry of the separation basis that accepts 2.32 mm for that pair. U602 pin 1 and the `NEUTRAL` copper are neutral, and U711 pin 6 is the steam pump's gate, about 1 V from it, so no mains voltage stands across those two.

| From | To | Nominal, mm | Limits, mm | Bodies crossed | Asked, mm |
| --- | --- | --- | --- | --- | --- |
| U701.4 `PUMP_C_OPTO_MT` | U701.5 | 0.81 | 0.33 | none | 2.6 |
| U701.5 | U701.6 `PUMP_C_TRIAC_G` | 0.81 | 0.33 | none | 2.6 |
| U711.4 `PUMP_S_OPTO_MT` | U711.5 | 0.81 | 0.33 | none | 2.6 |
| U711.5 | U711.6 `PUMP_S_TRIAC_G` | 0.81 | 0.33 | none | 2.6 |
| U602.1 `NEUTRAL` | U711.6 `PUMP_S_TRIAC_G` | 1.67 | 0.87 | none | 2.6 |
| track or pour `NEUTRAL` | U711.6 `PUMP_S_TRIAC_G` | over 10.6 | 1.61 | none | 2.6 |
| U602.2 `ZC_LED_A` | U701.4 `PUMP_C_OPTO_MT` | 2.77 | 1.98 | none | 2.6 |
| track or pour `PUMP_C_OPTO_MT` | U701.5 | over 10.6 | 2.48 | none | 2.6 |
| track or pour `LINE` | track or pour `LINE1` | 3.10 | 3.01 | K201 | 10 |
| track or pour `LINE1` | K201.14 `LINE` | 3.10 | 3.01 | K201 | 10 |
| K201.13 `LINE1` | K201.14 `LINE` | 3.30 | 3.21 | K201 | 10 |
| track or pour `LINE` | K201.13 `LINE1` | 3.30 | 3.21 | K201 | 10 |
| track or pour `LINE_IN` | track or pour `LINE1` | 5.23 | 4.86 | K201 | 10 |
| track or pour `LINE_IN` | K201.13 `LINE1` | 6.24 | 6.11 | K201 | 10 |

A further 77 paths, 1.00 to 2.6 mm long, run over the small resistors, capacitors and ferrite beads of the mains metering front end (C601, C602, C604 to C608, R604 to R608, F601, F602), whose bodies are not recorded. They join nets that stand at most a few volts apart, all within the metering chip's own supply and input range, so no mains voltage stands across any of them.
