---
id: MAN-HP1
type: manual
label: Manual HP-1
title: CH-HP 150 Hydraulic Press: Operation and Maintenance Manual
language: en
machine_id: HP-1
owner: Maintenance planning
tags: press, hydraulic
---

# CH-HP 150 Hydraulic Press: Operation and Maintenance Manual

Charminar Hydraulics. Plant asset HP-1, Hydraulic press 1, Press shop, bay 1. Installed 10 May 2017. Criticality A.

## 1 General description and specifications

The CH-HP 150 is a four-column, down-stroking hydraulic press with a single main cylinder, a hydraulic accumulator for fast approach, and a Type 4 safety light curtain guarding the front opening.

| Item | Value |
|---|---|
| Nominal force | 150 t (1470 kN) |
| Main motor / pump | 22 kW, 1440 rpm, axial piston pump |
| System pressure | 250 bar maximum, relief valve set 265 bar |
| Stroke / daylight | 500 mm / 800 mm |
| Speeds | approach 150 mm/s, pressing 12 mm/s, return 120 mm/s |
| Bed size | 1000 x 800 mm |
| Hydraulic oil | ISO VG 46 anti-wear (SP-5001), tank 400 L |
| Oil temperature | normal 35 to 50 deg C, alarm and stop above 60 deg C (H-21) |
| Oil cleanliness | ISO 4406 18/16/13 or better |
| Return filter | 10 micron, SP-5004, change at 2.5 bar indicator |
| Slide drift limit | 2 mm in 10 min at top of stroke |
| Light curtain | Type 4, 14 mm resolution, receiver SP-5005 |
| Supply | 415 V, 3-phase, 50 Hz |

## 2 Safety

1. The press is a high-risk machine. Lock out as per SOP LOTO HP-1 (Hindi) at MCC-P feeder F1 and the press main isolator. Use padlock and tag set SP-9001.
2. Stored energy: the accumulator and cylinder hold pressure after the pump stops. All hydraulic stored energy must be released to zero and confirmed on the gauge as per SOP LOTO HP-1 before any work.
3. Gravity: the slide can fall under its own weight if pressure is released or a seal fails. Always lower the slide onto safety blocks or fit the mechanical slide lock before working in the die area.
4. The light curtain is a guard, not an isolation device. H-45 is safety-critical: never bypass, mute or relocate the light curtain. Only an authorised electrician may change the receiver, and the stopping-distance test must be repeated afterwards.
5. Hot oil: oil and pipes may be above 60 deg C. High-pressure oil jets can inject oil through skin; never feel for leaks with the hand. Use cardboard.
6. PPE: safety glasses, safety shoes, oil-resistant gloves, ear protection.

## 3 Operation

### 3.1 Before start

1. Check oil level in the tank sight glass and oil temperature (minimum 20 deg C; run the pump unloaded to warm).
2. Check light curtain function with the 14 mm test rod at top, middle and bottom.
3. Check die is clamped and the clamp bolts torqued to 210 Nm (M20).

### 3.2 Running

1. Select mode (inch, single stroke). Use two-hand control for single stroke.
2. Confirm pressing pressure on the main gauge against job card.
3. Record oil temperature and pressure every two hours.

### 3.3 Stop

1. Bring slide to top dead centre, switch pump off, switch off main isolator at end of shift.

## 4 Troubleshooting

### 4.1 Symptoms

| Symptom | Probable cause | Action |
|---|---|---|
| Slow approach | low accumulator pre-charge, worn pump | check pre-charge (5.5) |
| Jerky motion | air in oil, low level | top up, bleed |
| Noisy pump | cavitation, clogged suction strainer | clean strainer |
| Oil leak at cylinder | rod seal worn | replace seals (5.3) |

### 4.2 Error codes

| Code | Meaning | Checks | Corrective action |
|---|---|---|---|
| H-21 | Hydraulic oil over-temperature (above 60 deg C): cooler, oil level, relief valve | Check tank oil level. Check cooler: water inlet and outlet temperature (expect 4 to 8 deg C rise), cooler fan or water valve. Check if the relief valve is passing continuously (hissing, hot valve body, pressure held at relief setting during idle). Check return filter indicator. | Top up with SP-5001. Clean cooler and restore cooling water flow. Replace relief valve cartridge SP-5003 if passing. Replace return filter SP-5004. Restart only when oil is below 50 deg C. |
| H-30 | Pressure not building: relief valve, pump, directional solenoid | Read pressure on main gauge. Check relief setting (265 bar). Check directional valve solenoid coil voltage (24 V DC) and LED. Check pump case drain flow for wear. | Reset or replace relief cartridge SP-5003. Replace solenoid coil. If case drain flow above 5 L/min, pump overhaul by OEM. |
| H-45 | Light curtain fault: safety-critical, do not bypass | Check curtain alignment LEDs, dirt on lenses, cable connectors, mounting damage. Read fault code on the safety relay. | Clean lenses, realign. Replace receiver SP-5005 if faulty. Never bypass. After any change, authorised electrician repeats the test-rod check and stopping-distance test before release. |
| H-50 | Slide drift under load: check cylinder seals and check valve | Measure drift at top of stroke with dial (limit 2 mm in 10 min). Check pilot-operated check valve for dirt. Check cylinder for bypass. | Clean or replace check valve. Replace main cylinder seal kit SP-5002 (5.3). Keep slide on blocks until repaired. |

## 5 Maintenance procedures

### 5.1 Oil level and top up

1. Lower slide to bottom on safety blocks, stop pump.
2. Read level. Top up through the filler breather with SP-5001 filtered through a 10 micron transfer cart.

### 5.2 Return filter replacement

1. Apply LOTO as per SOP LOTO HP-1 and release stored pressure.
2. Unscrew the filter bowl, remove element. Fit new element SP-5004 with new O-ring. Torque bowl to 60 Nm.
3. Run and check for leaks.

### 5.3 Main cylinder seal replacement

1. Apply LOTO. Lower slide fully onto safety blocks. Release all stored hydraulic energy and confirm zero pressure.
2. Remove the die. Disconnect cylinder hoses and cap them.
3. Remove gland bolts (12 x M20). Withdraw the rod gland with a hoist.
4. Replace rod seals, wiper and piston seals with kit SP-5002. Check rod surface for scoring (max 0.02 mm).
5. Refit gland, torque bolts crosswise to 380 Nm.
6. Bleed air by cycling at low pressure (50 bar) 10 times. Check drift as per H-50.

### 5.4 Relief valve cartridge replacement

1. Apply LOTO and release stored energy.
2. Unscrew the cartridge and fit SP-5003 with new seals, torque 150 Nm.
3. Set relief to 265 bar using the test gauge; lock the adjuster and seal it.

### 5.5 Accumulator pre-charge check

1. With hydraulic pressure at zero, connect the charging kit to the accumulator.
2. Nitrogen pre-charge must be 90 bar plus or minus 5 bar. Recharge with dry nitrogen only.

## 6 Preventive maintenance schedule

| Interval | Task | Section |
|---|---|---|
| Every shift | Light curtain test-rod check, oil level and temperature | 3.1 |
| Weekly | Check hoses and fittings for leaks; check drift | 4.2 |
| Monthly | Clean cooler; check filter indicator | 5.2 |
| Every 6 months | Replace return filter; accumulator pre-charge; oil sample | 5.2, 5.5 |
| Every 12 months | Relief valve test; stopping-distance test of light curtain | 5.4 |
| Every 4000 h or on oil analysis | Change oil (400 L) | 5.1 |

## 7 Spare parts list

| Part id | Description | Location | Unit price |
|---|---|---|---|
| SP-5001 | Hydraulic oil ISO VG 46, 20 L | Oil store | Rs 6,800 |
| SP-5002 | Main cylinder seal kit | Store B, rack B7 | Rs 22,000 |
| SP-5003 | Pressure relief valve cartridge | Store B, rack B7 | Rs 8,900 |
| SP-5004 | Return-line filter element | Store B, rack B8 | Rs 1,900 |
| SP-5005 | Safety light curtain receiver | Store A, cabinet C2 | Rs 31,000 |
