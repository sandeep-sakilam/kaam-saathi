---
id: MAN-P301
type: manual
label: Manual P-301
title: DP-CF 65-200 Centrifugal Pump: Operation and Maintenance Manual
language: en
machine_id: P-301
owner: Maintenance planning
tags: pump, coolant
---

# DP-CF 65-200 Centrifugal Pump: Operation and Maintenance Manual

Deccan Pumps Ltd. Plant asset P-301, Line 3 coolant pump, Line 3, Bay C, coolant sump. Installed 14 March 2019. Criticality A: Line 3 stops if this pump is down.

## 1 General description and specifications

The DP-CF 65-200 is a single-stage, end-suction, back pull-out centrifugal pump. It supplies coolant from the Line 3 sump to the machining centres via a jaw coupling to the motor.

| Item | Value |
|---|---|
| Model | DP-CF 65-200 |
| Motor | 7.5 kW, 415 V, 3-phase, 50 Hz, IE3, 2900 rpm |
| Rated flow | 50 m3/h at 32 m head |
| Discharge pressure (normal) | 3.0 to 3.4 bar |
| Low discharge pressure alarm | below 2.2 bar for 10 s |
| Suction / discharge flange | DN 80 / DN 65 |
| Impeller | closed, 200 mm, bronze (SP-1002) |
| Impeller to wear-ring clearance | 0.3 to 0.5 mm diametral |
| Shaft seal | single mechanical seal, SiC/carbon, EPDM elastomers (SP-1001) |
| Bearings | DE 6309-2Z (SP-1003), NDE 6308-2Z (SP-1004), sealed for life |
| Coupling | jaw coupling with spider element (SP-1005) |
| Coupling alignment tolerance | 0.05 mm parallel, 0.05 mm per 100 mm angular |
| Vibration alarm / trip | 4.5 mm/s RMS alarm, 7.1 mm/s RMS trip (on DE bearing housing) |
| Bearing housing temperature | normal below 70 deg C, alarm 85 deg C |
| Coolant temperature | 15 to 45 deg C |
| Motor bearing grease | EP2 lithium complex (SP-9002) |

## 2 Safety

1. Lock out and tag out the pump before any work, as per SOP LOTO P-301. Electrical isolation point: MCC-3 feeder F7. Use padlock and tag set SP-9001.
2. Stored energy: the discharge line holds pressure up to 3.4 bar after stop. Close the discharge valve and suction valve, then open the casing drain to release pressure before loosening any flange or the seal gland.
3. The pump may rotate backwards if the non-return valve leaks. Confirm the shaft is stationary before removing the coupling guard.
4. Coolant contains biocide and mineral oil. Wear nitrile gloves, safety glasses and safety shoes. Wash skin contact with soap and water.
5. Casing and bearing housings can exceed 60 deg C after long running. Allow to cool or wear heat-resistant gloves.
6. Lifting: use the lifting lugs on the motor only for the motor. Lift the back pull-out unit with a sling around the bearing bracket, never by the shaft.
7. Never run the pump dry. Dry running destroys the mechanical seal within seconds.

## 3 Operation

### 3.1 Before first start or after maintenance

1. Check the sump level is above the minimum mark (300 mm above the suction strainer).
2. Open the suction valve fully. Open the discharge valve to one quarter.
3. Vent the casing through the vent plug until coolant flows without air.
4. Turn the shaft by hand at the coupling; it must turn freely without rubbing.
5. Bump the motor and confirm rotation is clockwise when viewed from the motor fan end.

### 3.2 Start and normal running

1. Start from the Line 3 panel. Open the discharge valve slowly over 10 to 15 s.
2. Confirm discharge pressure 3.0 to 3.4 bar and motor current at or below 14.5 A.
3. During each shift, record pressure, current, vibration and bearing housing temperature in the Line 3 log.

### 3.3 Stopping

1. Close the discharge valve to one quarter.
2. Stop the motor. Do not close the suction valve while the pump runs.

## 4 Troubleshooting

### 4.1 Symptoms

| Symptom | Probable cause | Action |
|---|---|---|
| Noise like gravel in casing | cavitation, blocked strainer, low sump level | clean strainer SP-1006, raise level |
| Rising vibration | seal damage, impeller imbalance or erosion, misalignment, worn bearings | see E-42 |
| Coolant dripping at seal | worn seal faces, damaged O-ring | replace seal, section 5.3 |
| Hot bearing housing | bearing failure, over-greased motor, misalignment | section 5.5 |

### 4.2 Error codes

| Code | Meaning | Checks | Corrective action |
|---|---|---|---|
| E-42 | High vibration: check mechanical seal and impeller, verify alignment | Read vibration on DE housing (alarm 4.5 mm/s RMS, trip 7.1 mm/s RMS). Look for seal leakage or noise at seal. Check coupling spider for wear. Check alignment with dial or laser method against 0.05 mm parallel and 0.05 mm per 100 mm angular. Check base bolts and pipe strain. | Replace seal if faces are damaged (section 5.3). Pull impeller and inspect for vane erosion, imbalance and wear-ring clearance (section 5.4). Re-align coupling. Replace bearings if noisy (section 5.5). |
| E-17 | Low discharge pressure: check suction strainer, air lock, impeller wear | Confirm discharge below 2.2 bar. Check sump level, suction valve open, strainer differential. Vent casing. Measure impeller to wear-ring clearance. | Clean or replace strainer mesh SP-1006. Vent and re-prime. If clearance above 0.5 mm, replace impeller SP-1002 and wear rings. |
| E-08 | Motor overload / over-temperature: check bearings, supply voltage, coupling | Measure phase voltages (415 V +/-10 percent) and currents (imbalance under 5 percent). Turn shaft by hand for drag. Check coupling spider and bearing temperatures. | Correct supply fault with electrician. Replace bearings or spider SP-1005. Reset overload only after cause is found. |
| E-55 | Seal leak detected by moisture sensor: replace mechanical seal | Inspect the seal drain and moisture sensor. Confirm leak is from seal, not casing gasket. | Replace mechanical seal with kit SP-1001 (section 5.3). Replace casing gasket SP-1007 if disturbed. |

## 5 Maintenance procedures

### 5.1 Suction strainer cleaning

1. Apply LOTO as per SOP LOTO P-301. Close suction valve.
2. Remove strainer cover (4 x M12 bolts).
3. Remove mesh, wash with water, inspect for tears. Replace with SP-1006 if torn.
4. Refit with a new cover O-ring. Torque cover bolts to 40 Nm.

### 5.2 Coupling alignment check

1. Apply LOTO. Remove coupling guard.
2. Check spider element; replace with SP-1005 if cracked or hardened.
3. Mount dial indicators or a laser alignment system across the coupling.
4. Correct parallel offset to 0.05 mm or less and angular error to 0.05 mm per 100 mm or less using stainless shims under the motor feet.
5. Torque motor foot bolts (M16) to 120 Nm and recheck.
6. Refit the guard before removing locks.

### 5.3 Mechanical seal replacement

Seal kit SP-1001 (Store B, rack B2). The kit costs Rs 6,200 and needs supervisor approval. See also SOP-MNT-P301-SEAL.

1. Apply LOTO as per SOP LOTO P-301. Close suction and discharge valves and drain the casing.
2. Remove the coupling guard and the coupling spacer.
3. Remove the casing bolts (8 x M16) and withdraw the back pull-out unit.
4. Lock the shaft and remove the impeller nut (left-hand thread). Pull the impeller.
5. Remove the seal gland nuts and slide the old rotating and stationary seal parts off the shaft.
6. Inspect the shaft sleeve at the seal area. Scoring deeper than 0.1 mm requires sleeve replacement.
7. Clean the seal chamber and the shaft with a clean lint-free cloth. Check the seat bore for burrs.
8. Fit the new stationary seat into the gland, pressing evenly by hand.
9. Slide the rotating unit onto the shaft and set the working length to 43.0 mm as marked on the kit drawing.
10. Refit the gland. Tighten gland nuts evenly, crosswise, to 25 Nm.
11. Refit the impeller with a new impeller nut washer. Torque impeller nut to 90 Nm.
12. Refit the back pull-out unit with a new casing gasket SP-1007. Torque casing bolts crosswise to 110 Nm.
13. Check coupling alignment as per 5.2. Refit guard.
14. Prime and vent, then start as per 3.1 and 3.2. Check for leakage and record vibration.

### 5.4 Impeller inspection and replacement

1. Dismantle as per 5.3 steps 1 to 4.
2. Inspect vanes for erosion, cavitation pitting and cracks. Replace the impeller with SP-1002 if there is any vane erosion or if imbalance is suspected (vibration above 4.5 mm/s with good alignment and bearings).
3. Measure impeller to wear-ring clearance with an inside micrometer. Limit 0.3 to 0.5 mm diametral. Above 0.5 mm, replace wear ring and impeller.
4. A new impeller must be dynamically balanced to grade G6.3 before fitting.
5. Reassemble as per 5.3 steps 11 to 14.

### 5.5 Bearing replacement

1. Remove the back pull-out unit as per 5.3 steps 1 to 4 and remove the seal.
2. Remove the bearing covers and press the shaft out of the bracket.
3. Pull bearings with a puller. Never reuse a removed bearing.
4. Heat new bearings on an induction heater to 100 deg C maximum. Fit DE bearing 6309-2Z (SP-1003) and NDE bearing 6308-2Z (SP-1004).
5. Fit circlip and covers. Shaft end float must be 0.05 to 0.15 mm.
6. Fit a new mechanical seal (SP-1001) as per 5.3.
7. Note: after a bearing change, always check the impeller (5.4) and the coupling alignment (5.2) before return to service. Bearing failure often follows impeller imbalance or misalignment.

## 6 Preventive maintenance schedule

| Interval | Task | Section |
|---|---|---|
| Every shift | Record pressure, current, vibration, temperature; check seal for leaks | 3.2 |
| Weekly | Clean suction strainer | 5.1 |
| Monthly | Check coupling spider and alignment | 5.2 |
| Every 3 months | Grease motor bearings (EP2, 15 g each, SP-9002) | - |
| Every 6 months | Vibration spectrum check by condition monitoring team | - |
| Every 12 months | Inspect impeller and wear-ring clearance | 5.4 |
| Every 24 months or on failure | Replace mechanical seal and pump bearings | 5.3, 5.5 |

## 7 Spare parts list

| Part id | Description | Location | Unit price |
|---|---|---|---|
| SP-1001 | Mechanical seal kit (DP-CF 65-200) | Store B, rack B2 | Rs 6,200 |
| SP-1002 | Impeller 200 mm, bronze | Store B, rack B3 | Rs 14,500 |
| SP-1003 | Bearing 6309-2Z, drive end | Store A, bin A14 | Rs 1,150 |
| SP-1004 | Bearing 6308-2Z, non-drive end | Store A, bin A15 | Rs 980 |
| SP-1005 | Jaw coupling spider element | Store A, bin A21 | Rs 650 |
| SP-1006 | Suction strainer mesh | Store B, rack B2 | Rs 1,800 |
| SP-1007 | Pump casing gasket set | Store B, rack B2 | Rs 420 |
