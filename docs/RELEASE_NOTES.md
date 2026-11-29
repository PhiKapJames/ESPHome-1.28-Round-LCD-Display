# Release notes and current source state

The current source version is **0.10.0**. The `esphome.project.version` value
describes the source/firmware behavior; it does not by itself imply that a
matching GitHub release tag exists. For the complete version-by-version history,
see the [changelog](../CHANGELOG.md).

## Current 0.10.0 architecture

- ESPHome **2026.11.0 or newer** is required. CI is pinned to
  `ghcr.io/esphome/esphome:2026.11.0`.
- The project is reusable ESPHome YAML delivered through `packages:`; it is not
  an `external_components:` repository.
- Private device YAML owns device identity, Home Assistant entity mappings,
  network settings, API/OTA authentication, schedules, and secrets.
- Normal content uses an ordered runtime registry populated by repeated
  `page-numeric.yaml`, `page-battery.yaml`, and optional
  `page-camera.yaml` template instances. There is no fixed page-count limit in
  shared code. Every registered normal page has its own Home Assistant config
  switch and can be excluded from rotation without removing its YAML instance;
  `page_enabled_restore_mode` controls the switch's boot/restore behavior.
- The clock remains a shared interstitial page with seven selectable renderers:
  `original`, `classic_analog`, `modern_dashboard`, `fitness_ring`,
  `clean_arc`, `minimalist`, and `weather_station`. `modern_dashboard` and
  `weather_station` are the only faces that subscribe to an additional Home
  Assistant entity: the `weather.*` entity named by `clock_weather_entity`
  (condition state plus temperature, temperature_unit, and humidity
  attributes), included via a conditional package so other faces create no
  weather subscriptions. `modern_dashboard` uses the condition as a live
  complication above the time; `weather_station` builds its whole layout
  around the weather data.
- Numeric and battery pages intentionally omit trend/history graphs. Numeric
  pages use the shared 84 px `number_font` by default and may select a different
  value font per page through `page_value_font`; the shared theme includes a
  64 px `number_font_compact` option.
- The `LCD Backlight` switch is the display-enabled gate. Turning it OFF stops
  rotation/redraw/camera-display work while networking, Home Assistant, time,
  and diagnostics remain online.
- Normal rotation updates are page-profiled. Slow updates log the page label and
  full render+flush duration under `round_minion.display`; the default threshold
  is 50 ms. The physical update is deferred onto the MIPI display component so
  ESPHome's stock blocking warning is attributed to display work rather than
  `display_rotation`. Display suspension and camera takeover invalidate a pending
  deferred draw by setting the profiling-done flag; the deferred work checks it
  and skips the repaint. It is no longer cancelled by name because
  `Component::cancel_defer()` became protected in ESPHome 2026.11.
- Camera alerts are separate from normal rotation unless a
  `page-camera.yaml` instance is explicitly added. Each source has its own alphabetically grouped
  `Camera Alert · <source>` switch and manual snapshot button.
- Automatic camera alerts support person, vehicle, both (OR), or manual-only
  sources. They have a minimum hold, detector-clear delay, and a shared hard
  maximum that can be overridden per source. Optional refresh remains serialized
  and retains the last good image on refresh failure.
- Camera token/origin validation, queue limits, cooldowns, download timeout, and
  heap/contiguous-memory guards remain in the shared camera engine.
- Alerts intentionally keep the explicit two-image ping-pong
  (`camera_snapshot` / `camera_snapshot_next`) instead of ESPHome 2026.11's
  `double_buffer: true`. No public API can cancel an in-flight download while
  keeping the displayed frame and leaving the image ready for the next request,
  which the whole-download timeout needs, and releasing the only image would
  discard the last good frame. ESPHome 2026.11 does decode JPEG as the response
  arrives, so the download buffer now only has to hold JPEG headers.

## 0.10.0 reliability fixes

- Camera detector state is registered by live readers and re-read when a queued
  alert starts. A detector already ON at boot is represented in that mask but
  does not open an alert by itself; a fully clear queue entry is dropped and
  does not consume that source's cooldown. Queued requests also recheck the
  originating source's own cooldown at execution time. Raw HA state drives new
  triggers, so an ON after an availability gap is not lost to an earlier boolean
  edge; `unknown`/`unavailable` does not end a capped active alert, but clears
  the active camera's detector when the hard cap is disabled so an uncapped
  alert still ends. Detector admission also requires a fresh, healthy HA epoch,
  and an HA source loss ends an uncapped alert while a capped alert keeps its
  last valid detector state.
- The automatic alert maximum now wins over the minimum hold and detector-clear
  delay, and its elapsed time is rollover-safe from the first accepted image.
  Optional refresh stops at the hard cap, shortens its last delay to the
  remaining time, and discards a frame that finishes after the cap. Manual
  snapshots keep the fixed hold.
- All configurable durations, including `camera_hold_time_ms`,
  `camera_clear_delay_ms`, `camera_download_timeout_ms`,
  `camera_error_hold_time_ms`, and `ha_heartbeat_timeout_ms`, must be strict
  integer milliseconds validated in Jinja before narrowing to ESPHome's 32-bit
  scheduler time. Zero is accepted only for settings that explicitly document
  it; it either disables the feature or requests immediate release/clear. Other
  guarded durations retain their documented positive minimum. Scheduler-sentinel,
  fractional, and overflowing values are rejected. The five migrated native
  fields emit bounded `uint32_t` values through `!lambda`.
- Unavailable, unknown, non-finite, and stale HA values render as placeholders.
  Effective availability requires qualified authenticated transport connections
  and, when configured, fresh heartbeat confirmation. Overlapping qualified
  connections are counted individually; only the final qualified disconnect
  advances the generation once. A heartbeat lapse hides values without
  advancing the generation, and only an accepted heartbeat—including a repeated
  same-value state—restores liveness. Log-only clients do not invalidate or
  restore data, and the heartbeat timeout is armed at boot. Weather condition
  gates the display while preserving valid same-session attribute generations,
  so stale values never look current. Availability redraws never change the
  backlight or draw over a camera alert.
- Public text substitutions embedded in C++ lambdas are emitted as UTF-8 byte
  arrays, including quotes, backslashes, apostrophes, astral-plane Unicode such
  as emoji, percent signs, and escaped control characters. U+0000 is rejected by
  a generated C++ `static_assert` at compile time with a field-specific message.
- Breaking syntax change: `camera_min_hold_time` became `camera_min_hold_ms`.
  `camera_hold_time`, `camera_clear_delay`, `camera_download_timeout`,
  `camera_error_hold_time`, and `ha_heartbeat_timeout` became
  `camera_hold_time_ms`, `camera_clear_delay_ms`, `camera_download_timeout_ms`,
  `camera_error_hold_time_ms`, and `ha_heartbeat_timeout_ms` with integer
  millisecond literals.
- Known pre-existing follow-up: periodic refresh reuses the token-bearing
  snapshot URL captured at alert start. A safe fix needs a keyed getter with
  origin/path/token checks and token-free logs; it is not included in 0.10.0.
  Removing the remaining static `std::string` copies in the public text encoder
  is an optional cleanup deferred past 0.10.0.

## Hardware profiles

- **ESP32-C3:** 160 MHz, 4 MB flash, no PSRAM, 8-bit color, 50% framebuffer.
- **ESP32-C6:** 160 MHz, 4 MB flash, no PSRAM, 8-bit color, 50% framebuffer,
  native USB Serial/JTAG logging, and a separate reference GC9A01 pin map.
- **ESP32-S3 quad-PSRAM:** 240 MHz, 4 MB flash, quad PSRAM at 80 MHz, 16-bit
  color, full framebuffer, and the optimized high-quality battery keyline.

Base and camera-enabled profile variants exist for C3, C6, and S3. The S3
quad-PSRAM profile must not be used on an S3 module whose PSRAM/flash
configuration has not been confirmed.

## Validation state

GitHub Actions runs repository privacy/structure checks and the behavioral
regression suite once in `shared-checks`. The 14-profile firmware matrix and
weather-station host preview depend on that job. Each firmware matrix job runs
`esphome config` and a full `esphome compile`; configuration validation also
rejects unresolved-substitution warnings.

Synthetic CI proves source/configuration/toolchain compatibility. It does not
replace validation of a private device YAML or physical-device testing. See
[validation](VALIDATION.md) for the exact matrix and local commands, and
[configuration](CONFIGURATION.md) for the public settings contract.

## Important upgrade milestones

- **0.5.0:** replaced the fixed six-slot model with the ordered template-driven
  runtime page registry.
- **0.5.1:** added ESP32-C6 profiles and C6-safe reference display wiring.
- **0.6.0:** added selectable clock faces.
- **0.6.2:** added optional serialized camera refresh with ping-pong image slots.
- **0.6.3:** made LCD Backlight the authoritative display suspension gate.
- **0.6.4:** made automatic camera-alert lifetime follow detector state.
- **0.6.5:** renamed the shared Home Assistant time ID to `ha_time`, added
  configurable backlight restore behavior, and refreshed validation guidance.
- **0.6.6:** removed spurious conditional camera-trigger substitution warnings
  and added a CI guard against their return.
- **0.6.7:** added the global/per-camera automatic alert maximum.
- **0.6.8:** reduced repeated framebuffer work in numeric, battery, and clock
  renderers without lowering S3 display quality.
- **0.6.9:** added page-aware normal-rotation display profiling and moved the
  physical normal-page update onto the display component's scheduler context.
- **0.7.0:** added per-page Home Assistant configuration switches, default-off
  restore support for schedule-only pages, enabled-page scheduler filtering,
  and enabled-only page indicators.
- **0.7.1:** added per-page numeric value-font selection with the existing
  84 px font as the default and a shared 64 px compact option for longer values.
- **0.7.2:** renamed the shared numeric fonts to `number_font` and
  `number_font_compact`, and renamed configuration switches to
  `Screen · <page>` / `Camera Alert · <source>` so Home Assistant sorts them
  into visual groups. This is intentionally a breaking naming cleanup.
- **0.7.3:** queued automatic camera alerts now re-check the originating
  source's enable switch when the queued execution starts, added public-example
  mirror fixtures to the CI matrix, made the CI matrix/fixture/docs consistency
  check derived instead of a fixed count, and corrected stale documentation.
- **0.8.0:** added the seven-face clock lineup and ESPHome 2026.9.1 support.
- **0.9.0:** rebuilt the weather-station face and raised the toolchain floor to
  ESPHome 2026.11.0.
- **0.10.0:** applied the five reliability fixes summarized above and added
  executable host-side lambda regressions to CI.

## Historical v0.1.0 migration note

Version 0.1.0 was the original public-safe source extraction of the established
GC9A01A display configuration. Its goals were to separate private identity,
Home Assistant mappings, credentials, and origins from reusable display code;
provide C3 and S3 profiles; preserve the established page geometry and
detection-only snapshots; remove trend/history graph components; and introduce
synthetic CI plus privacy checks.

That original release note described the repository as a **source migration
candidate** and explicitly did not claim that offline checks proved an ESPHome
compile or physical-device pass. Those statements remain historically accurate,
but they no longer describe the current 0.10.0 feature set or CI coverage.
