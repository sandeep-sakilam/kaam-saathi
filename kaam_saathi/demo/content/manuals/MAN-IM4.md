---
id: MAN-IM4
type: manual
label: Manual IM-4
title: TPM-IM 180 Injection Moulding Machine: Operation and Maintenance Manual
language: en
machine_id: IM-4
owner: Maintenance planning
tags: moulding, injection, hydraulic
---

# TPM-IM 180 Injection Moulding Machine: Operation and Maintenance Manual

Tungabhadra Plastics Machinery. Plant asset IM-4, Injection moulding machine 4, Moulding bay, machine 4. Installed 8 February 2022. Criticality B.

## 1 General description and specifications

The TPM-IM 180 is a horizontal, toggle-clamp, hydraulic injection moulding machine with a servo-driven pump, five barrel heater zones and a front and rear safety gate.

| Item | Value |
|---|---|
| Clamping force | 180 t (1765 kN) |
| Screw diameter / L:D | 45 mm / 22:1 |
| Shot weight (PS) | 320 g |
| Max injection pressure | 1850 bar (on material) |
| System hydraulic pressure | 160 bar |
| Pump drive | 18.5 kW servo motor |
| Heater power | 5 zones plus nozzle, 14.5 kW total |
| Barrel temperature range | up to 350 deg C, control accuracy +/-1 deg C |
| Thermocouples | J-type (SP-6002) |
| Hydraulic oil | ISO VG 46 anti-wear (SP-5001), tank 250 L |
| Oil temperature | normal 35 to 50 deg C, alarm 55 deg C (M-220) |
| Cooling water | 15 to 25 deg C, 2 to 4 bar, 40 L/min |
| Tie-bar distance | 470 x 470 mm |
| Supply | 415 V, 3-phase, 50 Hz |

## 2 Safety

1. Lock out at MCC-M feeder F4 and the machine main isolator, as per SOP LOTO IM-4. Use padlock and tag set SP-9001.
2. Stored energy: hydraulic accumulator (injection) and clamp circuit hold pressure. Release to zero and check the system gauge before work on hydraulics or the mould area.
3. Hot surfaces: barrel, nozzle and mould up to 350 deg C. Heaters stay hot for 2 hours after switching off. Molten plastic can spurt from the nozzle. Wear face shield and heat-resistant gloves when purging.
4. The safety gate interlocks (M-505) are safety-critical. Never bypass, bridge or tape the gate limit switches. The machine must not move with the gate open; if it does, stop and report immediately.
5. Cooling water and heater band terminals: keep water away from heater wiring. Heater bands are 240 V.
6. PPE: safety glasses, safety shoes, heat-resistant gloves, face shield for purging.

## 3 Operation

### 3.1 Start up

1. Open cooling water to oil cooler and mould. Check oil level.
2. Switch on heaters and wait until all zones are at setpoint plus a 20 minute soak.
3. Start pump. Check gate interlock: open the front gate during dry cycle; all motion must stop.
4. Purge the barrel at low speed into a purge tray, then run first shots.

### 3.2 Running

1. Monitor cushion (target 5 to 8 mm), cycle time, injection peak pressure.
2. Record oil temperature and zone temperatures every two hours.

### 3.3 Shut down

1. Close hopper slide, run screw empty or leave purged with stable material.
2. Retract injection unit, switch off heaters, pump, then cooling water after 30 minutes.

## 4 Troubleshooting

### 4.1 Symptoms

| Symptom | Probable cause | Action |
|---|---|---|
| Flash on parts | low clamp force, worn mould | check tonnage |
| Sink marks | low hold pressure, short cushion | see M-118 |
| Black specks | degraded material, dead spots in barrel | purge, check temperatures |
| Zone does not heat | heater band or thermocouple failure | see M-310 |

### 4.2 Error codes

| Code | Meaning | Checks | Corrective action |
|---|---|---|---|
| M-310 | Barrel heater zone 3 fault: check thermocouple and heater band | Compare zone 3 reading to adjacent zones and to a handheld probe. Check thermocouple resistance and connection. With LOTO, measure heater band resistance (approx. 21 ohm for the 2.7 kW band) and insulation to earth (above 1 Mohm). Check SSR and fuse. | Replace thermocouple SP-6002 or heater band SP-6001 (5.1, 5.2). Replace SSR or fuse if failed. |
| M-220 | Hydraulic oil over-temperature: check cooling water and oil level | Check cooling water flow, inlet temperature (15 to 25 deg C) and valve open. Check oil level. Feel cooler inlet and outlet; little difference means fouled cooler. | Restore water flow, clean strainer, descale cooler. Top up with SP-5001. |
| M-505 | Mould safety gate interlock open: safety-critical, check limit switch | Check gate fully closed. Check both gate limit switches (mechanical and electrical channel) for damage, cam alignment and wiring. Read safety relay status LEDs. | Realign cam, replace limit switch SP-6003 (5.3). Never bypass. After repair, test that opening the gate stops all motion before release to production. |
| M-118 | Short shots / low injection pressure: check check-ring and material feed | Check hopper level and feed throat (bridging, too hot). Check cushion: if cushion drops to zero during hold, the check ring leaks. Check material drying. | Clear feed throat, check throat cooling. Replace screw check ring SP-6004 (5.4). |

## 5 Maintenance procedures

### 5.1 Thermocouple replacement

1. Apply LOTO; heaters may stay on only if the job allows hot work; normally let the barrel cool below 60 deg C.
2. Unscrew the zone 3 thermocouple. Fit new SP-6002 with the tip touching the bottom of the well. Torque the bayonet nut hand tight plus quarter turn.
3. Check polarity (red is negative on J-type). Verify reading against a handheld probe.

### 5.2 Heater band replacement

1. Apply LOTO. Let barrel cool below 60 deg C.
2. Disconnect heater terminals and note wiring. Loosen the clamp screw.
3. Fit new band SP-6001 with full contact on the barrel. Tighten clamp screw to 6 Nm; retighten after first heat-up.
4. Measure resistance and insulation before power on.

### 5.3 Safety gate limit switch replacement

1. Apply LOTO.
2. Remove the switch cover; mark wiring. Replace with SP-6003 of the same type and coding.
3. Set cam engagement so the switch operates with the gate 10 mm from fully closed.
4. Function test by authorised electrician: all motion must stop with the gate open; record in the safety log.

### 5.4 Check ring replacement

1. Heat barrel to processing temperature, purge empty, then apply LOTO on hydraulics (heaters on, under supervisor permit).
2. Remove nozzle and end cap. Push screw forward and unscrew the screw tip (left-hand thread).
3. Replace check ring SP-6004 and seat. Coat threads with anti-seize. Torque tip to 200 Nm.
4. Reassemble nozzle, torque to 150 Nm when hot.

### 5.5 Oil filter and oil change

1. Change suction strainer and return filter every 6 months. Change oil (250 L, SP-5001) every 6000 h or on oil analysis.

## 6 Preventive maintenance schedule

| Interval | Task | Section |
|---|---|---|
| Every shift | Gate interlock test, oil level, water flow | 3.1 |
| Weekly | Check heater zones and thermocouples; clean hopper magnet | 5.1 |
| Monthly | Lubricate toggle (auto lube check), tie-bar cleaning | - |
| Every 3 months | Check cushion stability, check-ring wear | 5.4 |
| Every 6 months | Filters, cooler descale | 5.5 |
| Every 12 months | Safety circuit validation, clamp parallelism | 5.3 |

## 7 Spare parts list

| Part id | Description | Location | Unit price |
|---|---|---|---|
| SP-6001 | Barrel heater band, zone 3 | Store A, bin A50 | Rs 3,600 |
| SP-6002 | Thermocouple J-type | Store A, bin A51 | Rs 850 |
| SP-6003 | Safety gate limit switch | Store A, bin A52 | Rs 2,700 |
| SP-6004 | Screw check ring (non-return valve) | Store A, cabinet C3 | Rs 11,200 |
| SP-5001 | Hydraulic oil ISO VG 46, 20 L | Oil store | Rs 6,800 |
