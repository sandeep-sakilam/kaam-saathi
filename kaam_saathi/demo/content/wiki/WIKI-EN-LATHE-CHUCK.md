---
id: WIKI-EN-LATHE-CHUCK
type: wiki
label: Wiki: Lathe chuck pressure
title: L-12 hydraulic chuck pressure — handling AL-2045
language: en
machine_id: L-12
owner: Imran Shaikh
tags: lathe, chuck, hydraulic
---

# L-12 hydraulic chuck pressure — handling AL-2045

AL-2045 on CNC lathe 12 (NMT-TC 250) means the hydraulic chuck clamping pressure has dropped below the alarm limit. The spindle will not start, which is the right thing: a part clamped with low pressure can fly out of the chuck. Never raise the alarm limit or jumper the pressure switch to keep running.

## Normal values

- Chuck clamping pressure: 18 bar for the standard hard jaws (SP-2002).
- Alarm limit: 15 bar.
- Thin-walled parts: as per the program sheet, never below 15 bar.

## Step-by-step check

1. **Read the gauge.** Compare the chuck pressure gauge with the set value. If it is steady but low, go to step 2. If it falls slowly after setting, go to step 3.
2. **Pressure setting.** Check the pressure reducing valve knob and lock nut. The knob can vibrate loose if the lock nut is not tight (ticket #1112). Reset to 18 bar, tighten the lock nut and mark the position with paint.
3. **Hold test.** Set 18 bar, stop the power pack pump, and watch the gauge for 10 minutes. A drop of more than 1 bar means internal leakage, usually the chuck cylinder seals (ticket #1147). Seal kit is SP-2003 (Store A, bin A31, 7 day lead time).
4. **Power pack oil level.** Low level makes the pump cavitate and the pressure fluctuate (ticket #1228). Check the level and look for leaks at the hose ferrules on the chuck supply line.
5. **Pressure switch.** If the gauge shows 18 bar but the alarm stays, check the pressure switch wiring and connector before changing anything else.

## After the repair

- Clamp a test bar, run the spindle at the program speed and confirm no alarm for 5 cycles.
- Run 5 trial components and get the first-off inspected.
- Record the pressure reading and the cause in the CMMS ticket.

## Notes

- AL-2045 has come three times on L-12 this year with three different causes (setting, seals, oil level). Do not assume it is the same as last time; follow the steps in order.
- SP-2003 stock is low (reorder level 2). If you use one, tell Venkat Prasad the same day.
