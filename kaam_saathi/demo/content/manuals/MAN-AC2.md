---
id: MAN-AC2
type: manual
label: Manual AC-2
title: GAS-SC 37 Oil-Injected Screw Compressor: Operation and Maintenance Manual
language: en
machine_id: AC-2
owner: Maintenance planning
tags: compressor, utilities, air
---

# GAS-SC 37 Oil-Injected Screw Compressor: Operation and Maintenance Manual

Godavari Air Systems. Plant asset AC-2, Screw air compressor 2, Utility room, north wall. Installed 20 November 2018. Criticality A: plant air for all lines.

## 1 General description and specifications

The GAS-SC 37 is an oil-injected, single-stage rotary screw compressor with an air-cooled oil and air aftercooler, a three-stage oil separator and a microprocessor controller.

| Item | Value |
|---|---|
| Model | GAS-SC 37 |
| Main motor | 37 kW, 415 V, 3-phase, 50 Hz, 1480 rpm, star-delta start |
| Drive | direct, jaw coupling with spider element (SP-1005) |
| Free air delivery | 6.1 m3/min at 7.5 bar |
| Working pressure | load 6.8 bar, unload 7.5 bar, safety valve 8.5 bar |
| Discharge temperature (normal) | 80 to 95 deg C |
| High discharge temperature trip | above 105 deg C (F-01) |
| Thermostatic valve opening | starts 71 deg C, fully open 85 deg C |
| Oil | synthetic compressor oil ISO VG 46 (SP-3004), sump 18 L |
| Oil carry-over | below 3 ppm |
| Separator differential pressure | new 0.2 bar, replace at 0.8 bar (F-07) |
| Cooling air | 4800 m3/h, ambient 5 to 45 deg C |
| Noise | 72 dB(A) at 1 m |

## 2 Safety

1. Lock out at MCC-U feeder F2 and the local isolator on the compressor panel, as per SOP LOTO AC-2. Use padlock and tag set SP-9001.
2. Stored energy: the oil separator vessel and receiver hold up to 8.5 bar. Close the outlet ball valve to the air receiver, then confirm the separator vessel gauge reads 0 bar before opening any oil plug, filter or pipe. The blow-down valve normally vents the vessel within 60 s of stop; never rely on it alone.
3. Hot surfaces and hot oil: oil can be above 90 deg C after stop. Wait at least 15 minutes and wear heat-resistant gloves.
4. The compressor restarts automatically on pressure demand when in AUTO. Never open the canopy with the unit in AUTO and not locked out.
5. The cooling fan can windmill. Keep hands clear of the fan guard.
6. PPE: ear defenders inside the utility room, safety glasses, safety shoes, nitrile gloves for oil.
7. Never direct compressed air at skin or towards people.

## 3 Operation

### 3.1 Before start

1. Check oil level in the sight glass: between MIN and MAX with unit stopped for 5 minutes.
2. Open the outlet ball valve. Drain condensate from the receiver.
3. Check the controller shows no active alarms.

### 3.2 Start and running

1. Press START. The unit runs star-delta and loads after 10 s.
2. Confirm load and unload at 6.8 and 7.5 bar, discharge temperature 80 to 95 deg C.
3. Record running hours, load hours, discharge temperature and separator differential pressure daily.

### 3.3 Stop

1. Press STOP. The unit unloads and runs for 30 s before stopping. Use the emergency stop only in an emergency.

## 4 Troubleshooting

### 4.1 Symptoms

| Symptom | Probable cause | Action |
|---|---|---|
| Oil in the air line | separator damaged, oil level too high, scavenge line blocked | check level, replace separator SP-3002 |
| Unit does not reach 7.5 bar | air demand too high, leak, inlet valve stuck | leak survey, check inlet valve |
| Safety valve blows | pressure switch or controller fault | stop, check setpoints |
| Frequent load/unload cycling | receiver too small, drain valve stuck open | check auto-drain |

### 4.2 Error codes

| Code | Meaning | Checks | Corrective action |
|---|---|---|---|
| F-01 | High discharge temperature (above 105 deg C): oil level, cooler fins, thermostatic valve | Check oil level after stop. Inspect the oil cooler fins for dust and oily dirt. Check cooling fan runs and room ventilation (room above 45 deg C?). Measure oil temperature before and after cooler; less than 10 deg C drop suggests a blocked cooler or a stuck thermostatic valve. Check oil filter age. | Top up with SP-3004. Clean cooler fins with compressed air and degreaser (5.4). Replace thermostatic valve kit SP-3005 if it does not open at 71 to 85 deg C. Replace oil filter SP-3003. |
| F-07 | High oil-separator differential pressure: replace separator element | Read separator differential on controller (limit 0.8 bar). Check oil grade and change interval; degraded oil fouls the element. | Replace separator element SP-3002 (5.3). Change oil if dark or varnished. |
| F-12 | Main motor overload: check supply, belt/coupling, airend | Measure supply voltage on three phases and current against nameplate (66 A). Turn the airend by hand: it must turn smoothly. Inspect coupling spider. Check discharge pressure not above 7.5 bar. | Correct supply with electrician. Replace coupling spider SP-1005. If airend is tight or noisy, stop and call OEM. Reset only after cause is found. |
| W-03 | Air filter service due: replace air filter element | Check service hours counter (2000 h) and filter restriction indicator. | Replace air filter element SP-3001 (5.1). Reset service counter. |

## 5 Maintenance procedures

### 5.1 Air filter replacement

1. Apply LOTO as per SOP LOTO AC-2.
2. Open the filter housing clips. Remove the element and wipe the housing with a damp cloth.
3. Fit new element SP-3001. Check the sealing ring seats evenly.
4. Close clips, reset W-03 service counter.

### 5.2 Oil and oil filter change

1. Run the unit to warm the oil to about 60 deg C, then stop and apply LOTO. Confirm 0 bar on the separator vessel.
2. Drain oil from the drain valve into a 25 L container.
3. Unscrew oil filter SP-3003 with a strap wrench. Oil the new gasket and tighten by hand three quarter turn after contact.
4. Fill with 18 L of SP-3004 synthetic oil to the MAX mark. Torque filler plug to 50 Nm.
5. Run for 5 minutes, stop, recheck level.

### 5.3 Oil separator element replacement

1. Apply LOTO. Confirm 0 bar on the separator vessel gauge.
2. Disconnect the scavenge line and minimum pressure valve pipe.
3. Remove the separator cover bolts (8 x M16) and lift the cover.
4. Remove old element SP-3002. Do not drop dirt into the vessel.
5. Fit the new element with the earthing staple in place (static discharge).
6. Fit cover with new gasket. Torque bolts crosswise to 120 Nm.
7. Set the scavenge line tip 5 mm above the element bottom.

### 5.4 Cooler cleaning

1. Apply LOTO. Remove the cooler access panel.
2. Cover the motor and electrical panel with plastic sheet.
3. Spray degreaser on oily fins, wait 10 minutes.
4. Blow the fins clean with compressed air at maximum 3 bar, keeping the nozzle at least 150 mm away so the fins do not bend.
5. Straighten bent fins with a fin comb. Refit panel.

### 5.5 Thermostatic valve check

1. Remove the valve insert (SP-3005 kit) and heat it in water with a thermometer.
2. It must begin to open at 71 deg C and be fully open at 85 deg C. Replace if not.

## 6 Preventive maintenance schedule

| Interval | Task | Section |
|---|---|---|
| Daily | Oil level, discharge temperature, drain condensate | 3.1 |
| Weekly | Check cooler fins and air filter indicator | 5.4 |
| 1000 h | Clean cooler | 5.4 |
| 2000 h | Replace air filter, oil filter | 5.1, 5.2 |
| 4000 h | Change oil, replace separator element | 5.2, 5.3 |
| 8000 h | Thermostatic valve check, coupling spider, safety valve test | 5.5 |

## 7 Spare parts list

| Part id | Description | Location | Unit price |
|---|---|---|---|
| SP-3001 | Air filter element | Store C, shelf C1 | Rs 2,100 |
| SP-3002 | Oil separator element | Store C, shelf C1 | Rs 9,800 |
| SP-3003 | Compressor oil filter | Store C, shelf C1 | Rs 1,450 |
| SP-3004 | Synthetic compressor oil, 20 L | Oil store | Rs 16,500 |
| SP-3005 | Thermostatic valve kit | Store C, shelf C2 | Rs 4,700 |
| SP-1005 | Jaw coupling spider element | Store A, bin A21 | Rs 650 |
