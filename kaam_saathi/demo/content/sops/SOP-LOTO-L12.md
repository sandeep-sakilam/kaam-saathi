---
id: SOP-LOTO-L12
type: sop
label: SOP LOTO L-12
title: Lock-out/Tag-out Procedure for L-12 CNC Lathe
language: en
machine_id: L-12
owner: Safety officer
tags: safety, loto, lathe, cnc
---

# SOP LOTO L-12: Lock-out/Tag-out, CNC Lathe 12

Applies to: L-12, NMT-TC 250 CNC turning centre, Line 1, Bay A. Read with SOP-GEN-001. Rev 2.

## Scope

Any work inside the machine guarding or electrical cabinet: chuck and jaw changes beyond normal setting, belt work, turret sensor work, hydraulic unit, coolant pump, axis and ballscrew work. Normal tool changes and offset setting with the door interlock active are not covered.

## Energy sources

| Energy | Source | Isolation point | Verification |
|---|---|---|---|
| Electrical | 415 V supply, servo drives, spindle drive | MCC-1 feeder F3 and machine main isolator Q1 | Try-start (control will not power up) |
| Stored electrical | DC bus capacitors in spindle and servo drives | wait 5 min after isolation | DC bus LED off, measure below 50 V DC |
| Hydraulic | hydraulic unit 35 bar, accumulator, chuck cylinder | isolator Q1 stops pump | hydraulic gauge reads 0 bar |
| Gravity / motion | X-axis cross slide, turret | support cross slide on wooden block | no movement when brake released |
| Coolant | 0.37 kW coolant pump, 180 L tank | via Q1 | no flow |
| Sharp edges / hot chips | inserts, chips | remove with chip hook | - |

## Steps

1. Notify. Inform the Line 1 supervisor and the operator. If the line stop will exceed 30 minutes, get supervisor approval first. Enter the job in the LOTO register.
2. Identify. Check asset tag L-12 on the machine and on MCC-1 feeder F3. Review the energy table.
3. Shut down. Stop the program, stop the spindle, park the turret at home, unclamp and remove the part if safe. Press the control OFF button.
4. Isolate. Switch the main isolator Q1 to OFF. Switch MCC-1 feeder F3 to OFF.
5. Lock and tag. Each worker fits a personal padlock and danger tag from padlock set SP-9001 on Q1 and on F3 (multi-lock hasp). Fill in name, date, job and phone number.
6. Release stored energy. Wait 5 minutes for drive capacitors to discharge. Open the accumulator bleed screw at the hydraulic unit until the gauge reads 0 bar. Hold chuck jaws by hand when pressure falls; the chuck opens. Support the cross slide before any X-axis work.
7. Verify zero energy. Press control ON and cycle start: nothing must power up. Check hydraulic gauge 0 bar. Electrician checks DC bus below 50 V DC before opening drives.
8. Work. Carry out the job as per Manual L-12. Never bypass the door interlock to run tests with the door open; test runs are done only after locks are removed.
9. Restore. Refit covers and guards, remove tools, close bleed screw. Count persons. Each person removes their own lock. Power on, reference axes, check hydraulic pressure 35 bar and chuck pressure. Inform the supervisor and close the LOTO register entry.

## Do not

- Do not use E-stop or feed hold as isolation.
- Do not bridge door or chuck pressure switches at any time.
