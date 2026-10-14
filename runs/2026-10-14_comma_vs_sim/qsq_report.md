# QSQ report (MVP): ISO/TS 18571 objective rating (corridor, phase, magnitude, slope)

- Reference: comma.ai commaCarSegments (real Hyundai Ioniq 5 drives, raw CAN decoded with opendbc)
- Comparison: Simulation, Hyundai Ioniq 5 vehicle model, closed-loop replay of the recorded pedal and steering trace
- Metric: `iso18571-objective-rating@1.0.0`, implementation `objective-rating-metrics==1.3`

## Aggregate

| Signal | mean R | class | min | max | n |
|---|---|---|---|---|---|
| accel_long_mps2 (primary) | 0.709 | fair | 0.603 | 0.762 | 4 |
| speed_mps | 0.504 | poor | 0.441 | 0.578 | 4 |

## Per case

| Case | Signal | R | Z | E_P | E_M | E_S | class |
|---|---|---|---|---|---|---|---|
| 0a7f2b1e_a2fd543d25_5_0 | accel_long_mps2 | 0.723 | 0.826 | 0.963 | 0.724 | 0.276 | fair |
| 0a7f2b1e_a2fd543d25_5_0 | speed_mps | 0.578 | 0.430 | 0.875 | 0.429 | 0.723 | poor |
| 17e1d36a_de72cdeadd_4_0 | accel_long_mps2 | 0.762 | 0.825 | 0.995 | 0.591 | 0.576 | fair |
| 17e1d36a_de72cdeadd_4_0 | speed_mps | 0.441 | 0.412 | 0.001 | 0.738 | 0.641 | poor |
| 22901377_1755344842_2_0 | accel_long_mps2 | 0.603 | 0.678 | 0.951 | 0.196 | 0.512 | fair |
| 22901377_1755344842_2_0 | speed_mps | 0.509 | 0.287 | 0.799 | 0.498 | 0.672 | poor |
| ed5922e0_721b6e4d43_4_0 | accel_long_mps2 | 0.748 | 0.821 | 0.999 | 0.613 | 0.485 | fair |
| ed5922e0_721b6e4d43_4_0 | speed_mps | 0.491 | 0.190 | 0.955 | 0.396 | 0.723 | poor |

## Preparation decisions (reviewed at gate 1)

- **pairing**: pair files by identical case id (file name without _runN / _sent). 4 case ids found in both folders
- **signal mapping**: {'REAL': 'a_real', 'SIM': 'local_acceleration.x'}. first contract candidate present in the file
- **signal mapping**: {'REAL': 'speed_mps', 'SIM': 'speed_mps'}. first contract candidate present in the file
- **time axis**: {'REAL': {'column': 't_s'}, 'SIM': {'column': 'sim_time_s'}}. first column matching a known time-axis name
- **time alignment**: input_command_match. simulation log starts before the first command; the offset is recovered by matching the input the simulation applied against the input that was sent (input side), so the phase score still measures the dynamic lag of the model
- **resampling**: {'step_s': 0.01, 'window': 'common overlap after alignment', 'interpolation': 'linear'}. native reference rate; ISO/TS 18571 is specified for 10 kHz crash signals, upsampling 100 Hz data to 10 kHz adds no information and makes DTW O(N^2) intractable
- **deviation**: ISO/TS 18571 native domain is 10 kHz crash signals; this comparison runs on a 100 Hz grid. Ratings are defined (relative windows, ratio-based errors) but not calibrated for this domain.

## Interpretation notes (reviewed at gate 2)

- 17e1d36a_de72cdeadd_4_0 / speed_mps: phase score 0.00 from a +7.5 s shift. On slowly varying signals (e.g. speed) the cross-correlation maximum is ill-defined; read E_P with care and look at the other sub-scores.
- 22901377_1755344842_2_0 / speed_mps: low corridor score but good slope score, typical for an accumulating offset (drift) rather than wrong dynamics.
- ed5922e0_721b6e4d43_4_0 / speed_mps: low corridor score but good slope score, typical for an accumulating offset (drift) rather than wrong dynamics.

## Approvals

- preparation: approved by Jonas Freyer (demo) at 2026-10-14T13:39:17+0200 (bound to sha256 8e1e697e4847)
- report: approved by Jonas Freyer (demo) at 2026-10-14T13:39:43+0200 (bound to sha256 9cd96921b30f)

Result hash: `c1fe1e6db57d1aaf`, prepared data hash: `8e1e697e4847cc94`
