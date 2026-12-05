---
id: MAN-L12
type: manual
label: Manual L-12
title: NMT-TC 250 CNC Turning Centre: Operation and Maintenance Manual
language: en
machine_id: L-12
owner: Maintenance planning
tags: lathe, cnc
---

# NMT-TC 250 CNC Turning Centre: Operation and Maintenance Manual

Nizam Machine Tools. Plant asset L-12, CNC lathe 12, Line 1, Bay A. Installed 2 July 2020. Criticality A.

## 1 General description and specifications

The NMT-TC 250 is a two-axis slant-bed CNC turning centre with a hydraulic chuck, a 12-station servo turret and a flood coolant system.

| Item | Value |
|---|---|
| Max turning diameter / length | 250 mm / 400 mm |
| Chuck | 8 inch, 3-jaw hydraulic, hard jaws SP-2002 |
| Spindle motor | 15 kW (30 min rating), 11 kW continuous |
| Spindle speed | 50 to 4000 rpm |
| Spindle drive | poly-V belt set SP-2001, tension 380 to 420 N per strand |
| X / Z rapid traverse | 24 / 30 m/min |
| Positioning accuracy | 0.005 mm, repeatability 0.003 mm |
| Hydraulic unit | 2.2 kW, ISO VG 32, set 35 bar |
| Chuck pressure range | 8 to 30 bar (alarm below set minus 3 bar) |
| Coolant | 5 percent semi-synthetic emulsion, tank 180 L, pump 0.37 kW (SP-2005) |
| Way lube | ISO VG 68 slideway oil, automatic every 15 min |
| Spindle bearing temperature | normal below 55 deg C |
| Supply | 415 V, 3-phase, 50 Hz, 30 kVA |

## 2 Safety

1. Lock out at main isolator Q1 on the machine electrical cabinet and at MCC-1 feeder F3 as per SOP LOTO L-12. Use padlock and tag set SP-9001.
2. Stored energy: the hydraulic accumulator and chuck cylinder hold pressure after power-off. Bleed to zero at the hydraulic unit gauge before touching chuck or turret clamps.
3. The chuck opens if hydraulic pressure is lost. Never stand in line with the chuck when releasing pressure with a part clamped.
4. Vertical gravity is not an issue on this slant bed, but the X-axis can drift when the brake is released. Support the cross slide before removing the X servo motor.
5. The door interlock is a safety-critical device. Never bypass or bridge the door switch. AL-3007 and spindle alarms must never be cleared by defeating interlocks.
6. PPE: safety glasses, safety shoes, cut-resistant gloves when handling inserts and chips. No gloves near a rotating spindle.
7. Chips are sharp and hot. Use a chip hook.

## 3 Operation

### 3.1 Start of shift

1. Check hydraulic oil level, way lube level and coolant level and concentration (4 to 6 percent by refractometer).
2. Switch on main isolator, release E-stop, power on the control.
3. Reference all axes. Warm up the spindle with program O9000 (10 min stepped up to 3000 rpm).

### 3.2 Running

1. Confirm chuck pressure on the gauge matches the job card setting.
2. Load program, verify tool offsets, run first-off in single block with 25 percent rapid.
3. Measure first-off and record in the inspection sheet.

### 3.3 End of shift

1. Clean chips from bed and chip conveyor. Wipe ways.
2. Park turret at home, stop spindle, switch off control and isolator.

## 4 Troubleshooting

### 4.1 Symptoms

| Symptom | Probable cause | Action |
|---|---|---|
| Chatter marks | worn insert, loose belt, spindle bearing wear | change insert, check belt (5.1) |
| Size drift through shift | thermal growth, ballscrew wear | warm-up, check backlash (5.4) |
| Part slips in chuck | low chuck pressure, worn jaws | check AL-2045 steps, replace jaws SP-2002 |
| Turret clunk on index | clamp not seating, low hydraulic pressure | see AL-3007 |

### 4.2 Error codes

| Code | Meaning | Checks | Corrective action |
|---|---|---|---|
| AL-1021 | Spindle overload: check tool wear, belt tension, spindle bearings | Check insert wear and cutting data. Read spindle load meter (above 120 percent for 5 s trips). Check belt tension with a sonic meter (380 to 420 N). Listen to spindle bearings at 2000 rpm; measure housing temperature. | Change insert, reduce feed. Re-tension or replace belt set SP-2001 (5.1). If bearing noise or temperature above 55 deg C, call OEM for spindle cartridge repair. |
| AL-2045 | Hydraulic chuck pressure low: check pressure setting and cylinder seals | Read chuck gauge against setting. Check hydraulic oil level and pump pressure (35 bar). Listen for internal leak; watch pressure drop with chuck clamped and pump stopped (more than 3 bar in 1 min is a leak). | Reset pressure regulator. Top up ISO VG 32. Replace chuck cylinder seals with kit SP-2003 (5.2). |
| AL-3007 | Turret index timeout: check indexing proximity sensor and clamp | Check sensor LED on each index. Gap between sensor and target must be 1.0 to 1.5 mm. Check clamp pressure switch and coupling teeth for chips. | Clean turret. Reset sensor gap. Replace sensor SP-2004 (5.3). Never jumper the sensor or clamp switch. |
| AL-0410 | Coolant level low: top up and check coolant pump | Check tank level and float switch. Check pump runs and delivers. Check strainer and pump for chips. | Top up with premixed emulsion. Clean strainer. Replace pump SP-2005 if motor or impeller failed. |
| AL-5120 | X-axis servo following error: check ballscrew, gib, servo cable | Check X-axis following error on diagnostic page (limit 0.5 mm). Move X by handwheel and feel for tight spots. Check gib adjustment, way lube supply, servo cable and connector for damage. Measure backlash with dial (limit 0.010 mm). | Lubricate ways, adjust gib, replace damaged cable. If backlash above limit or ballscrew noisy, call OEM. |

## 5 Maintenance procedures

### 5.1 Spindle belt tension and replacement

1. Apply LOTO as per SOP LOTO L-12.
2. Remove the rear spindle cover (6 x M8).
3. Measure tension with the sonic meter. Target 380 to 420 N per strand.
4. To replace: loosen motor plate bolts (4 x M12), slide motor up, fit new belt set SP-2001 as a matched set.
5. Tension to 420 N, torque motor plate bolts to 80 Nm. Recheck after 8 hours running (new belts settle to about 380 N).

### 5.2 Chuck cylinder seal replacement

1. Apply LOTO and bleed hydraulic pressure to zero.
2. Remove the chuck jaws and the chuck (6 x M12, 100 Nm on refit).
3. Disconnect the draw tube and remove the rotary cylinder from the spindle rear.
4. Replace piston and rod seals with kit SP-2003. Lightly oil seals with ISO VG 32.
5. Refit, torque cylinder bolts to 45 Nm. Bleed air by cycling chuck 10 times at 10 bar.
6. Check gripping force with the force gauge before production.

### 5.3 Turret indexing sensor replacement

1. Apply LOTO.
2. Remove the turret rear cover. Unplug sensor SP-2004.
3. Fit new sensor, set gap 1.0 to 1.5 mm with feeler gauge, tighten lock nuts to 10 Nm.
4. Power up, index all 12 stations twice, confirm no AL-3007.

### 5.4 Backlash check and gib adjustment

1. Mount dial indicator on bed, touch on turret.
2. Move X +0.100 mm and back in 0.001 mm handwheel steps; record lost motion. Limit 0.010 mm.
3. Adjust gib screw in 1/8 turn steps until the axis moves without tight spots. Recheck load meter below 30 percent at rapid.

### 5.5 Coolant tank cleaning

1. Pump out coolant to the waste drum. Remove chips and sludge.
2. Clean strainer, refill with 180 L of 5 percent emulsion. Check pump flow.

## 6 Preventive maintenance schedule

| Interval | Task | Section |
|---|---|---|
| Daily | Check oil, lube and coolant levels; clean chips | 3.1, 3.3 |
| Weekly | Check coolant concentration and chuck pressure | 3.1 |
| Monthly | Check belt tension; clean turret coupling | 5.1 |
| Every 3 months | Backlash check, gib adjustment, clean coolant tank | 5.4, 5.5 |
| Every 6 months | Change hydraulic oil filter; check chuck gripping force | 5.2 |
| Every 12 months | Change hydraulic oil; replace belt set; geometry check | 5.1 |

## 7 Spare parts list

| Part id | Description | Location | Unit price |
|---|---|---|---|
| SP-2001 | Spindle drive belt set | Store A, bin A30 | Rs 3,400 |
| SP-2002 | Hard chuck jaw set | Store A, cabinet C1 | Rs 7,800 |
| SP-2003 | Hydraulic chuck cylinder seal kit | Store A, bin A31 | Rs 2,900 |
| SP-2004 | Turret indexing proximity sensor | Store A, bin A32 | Rs 2,250 |
| SP-2005 | Lathe coolant pump 0.37 kW | Store B, rack B5 | Rs 5,600 |
