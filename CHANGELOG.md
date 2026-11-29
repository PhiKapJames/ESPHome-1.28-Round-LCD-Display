# Changelog

## Unreleased

- No unreleased changes.

## 0.10.0 — 2026-11-28

- Camera detector states are now read from live HA sensor callbacks when an
  automatic alert starts. Queued requests are reconciled against current state,
  fully clear requests are dropped, and a detector already ON at boot is
  represented without opening an alert by itself. Person, vehicle, combined,
  and manual-only sources remain supported. Cooldown is stamped only when an
  alert is actually accepted, so a dropped queue entry cannot suppress the next
  real detection. Queued requests recheck the originating source's own cooldown
  when execution starts. Raw HA state drives new triggers, so an ON after an
  availability gap is not lost to an earlier boolean edge; `unknown`/`unavailable`
  does not end a capped active alert, but clears the active camera's detector
  when the hard cap is disabled so an uncapped alert still ends. Admission
  requires a fresh, healthy detector epoch; an HA source loss ends uncapped
  alerts while capped alerts retain their last valid detector state.
- Automatic alert completion is now a single condition in which a positive hard
  maximum always wins over the minimum hold and detector-clear delay. Elapsed
  time uses rollover-safe `uint32_t` subtraction from the first accepted image;
  cancellation cleanup and the fixed manual hold are preserved. Optional refresh
  stops at the hard cap, shortens its last delay to the remaining time, and
  discards frames that finish after the cap.
- Public duration substitutions are validated in Jinja's arbitrary-precision
  integer domain before narrowing to ESPHome's 32-bit scheduler time. Negative,
  zero where invalid, non-integer-literal, overflowing, and scheduler-sentinel
  values fail at compile time. Zero is accepted only for settings that explicitly
  document it; depending on the setting it either disables the feature or
  requests immediate release/clear. Other guarded durations retain their
  documented positive minimum. See the configuration reference for each setting's
  exact behavior. Guards apply to every generated C++ duration token and to
  remote package consumers through the shared YAML.
- The remaining native time fields moved to guarded integer milliseconds and
  explicit `!lambda` values: `camera_hold_time_ms` (`15000`),
  `camera_clear_delay_ms` (`2000`), `camera_download_timeout_ms` (`20000`),
  `camera_error_hold_time_ms` (`4000`), and `ha_heartbeat_timeout_ms`
  (`30000`). `camera_download_timeout_ms` and `ha_heartbeat_timeout_ms` must be
  at least 1; `camera_hold_time_ms`, `camera_clear_delay_ms`, and
  `camera_error_hold_time_ms` use `0` to release or clear immediately.
- HA data availability now distinguishes unavailable, unknown, non-finite, and
  stale values from current readings using source generations, qualified
  authenticated transport connections, and heartbeat freshness. Overlapping
  qualified connections are counted individually; only the final qualified
  disconnect advances the generation once. A heartbeat lapse hides values
  without changing the generation, and only an accepted heartbeat—including a
  same-value replay—confirms liveness. A qualified login does not clear a
  heartbeat lapse, and log-only clients can neither invalidate nor restore HA
  data. The heartbeat timeout is armed at boot before the first heartbeat
  state. Weather condition and attributes carry their own generations; an
  unavailable condition hides metrics without erasing valid same-session
  attribute generations. Availability redraws use the normal profiled path,
  never change the backlight, and never draw over camera alerts.
- Text substitutions embedded in C++ lambdas are emitted as UTF-8 byte arrays.
  Labels, suffixes, clock styles, camera strings, and HA origins now safely
  carry quotes, backslashes, apostrophes, astral-plane Unicode such as emoji,
  percent signs, and escaped control characters. U+0000 is rejected by a
  generated C++ `static_assert` at compile time because these values cross
  C-string interfaces.
- Breaking configuration change: `camera_min_hold_time` becomes
  `camera_min_hold_ms`; `camera_hold_time`, `camera_clear_delay`,
  `camera_download_timeout`, `camera_error_hold_time`, and
  `ha_heartbeat_timeout` become `camera_hold_time_ms`, `camera_clear_delay_ms`,
  `camera_download_timeout_ms`, `camera_error_hold_time_ms`, and
  `ha_heartbeat_timeout_ms` with integer millisecond literals.
- Camera alerts now use one effective detector mask for readiness and the clear
  timer, start the hold clock at the first accepted frame, coalesce at most one
  pending automatic request per source with explicit queue-capacity admission,
  and never treat an uncapped wait as a finite scheduler timeout. An
  availability recovery only reconciles an already-active uncapped alert.
- CI runs offline checks once in a `shared-checks` job that both the build
  matrix and preview job depend on. Branch protection must require
  `shared-checks` itself; requiring only downstream jobs lets a skipped
  `shared-checks` pass the merge gate.
- Known follow-ups (pre-existing): periodic camera refresh still reuses the
  token-bearing snapshot URL captured at alert start. Token rotation during an
  alert can break refresh until the next alert. A safe fix needs a keyed getter
  with origin/path/token checks and token-free logs; it is not changed here.
  The public C-string encoder still keeps one static `std::string` copy per
  emitted value; removing that optional allocation is deferred.
- Added executable host-side regressions that extract real lambda bodies from
  expanded YAML and compile/run them. CI runs the suite once in `shared-checks`;
  the 14-profile firmware matrix and weather-station host preview depend on
  that job.

## 0.9.0 — 2026-11-20

- Raised the minimum supported ESPHome version to **2026.11.0** and pinned CI
  to `ghcr.io/esphome/esphome:2026.11.0`. This picks up JPEG decoding that runs
  as the response arrives (the `online_image` download buffer now only has to
  hold JPEG headers), the new `on_download_started` / `on_download_progress`
  triggers, and the reworked RGB565 display blit path.
- `Component::cancel_defer()` became protected in ESPHome 2026.11, so the two
  call sites that cancelled the pending profiled display draw by name
  (`suspend_display` and camera takeover) no longer compile. The deferred draw
  now invalidates itself: it checks `display_profile_update_done` and returns
  without repainting when display suspension or a camera alert has already
  invalidated it. Behaviour is unchanged — the deferred work and the invalidating
  code both run on the main loop, so they cannot interleave. This was caught only
  by the CI compile legs; `esphome config` does not compile lambdas.
- The camera engine deliberately keeps its explicit two-image ping-pong
  (`camera_snapshot` / `camera_snapshot_next`). ESPHome 2026.11's
  `double_buffer: true` was evaluated and not adopted: no public API can cancel
  an in-flight download while keeping the displayed frame and leaving the image
  ready for the next request, which the whole-download timeout requires. It
  would also raise retained frame memory on the no-PSRAM C3/C6 boards. See
  `docs/RELEASE_NOTES.md`.
- No public configuration syntax changed. The `online_image` download buffer
  stays at 4096 bytes and the camera heap/contiguous-memory guard thresholds are
  unchanged, pending measurement on physical hardware.

## 0.8.0 — 2026-10-14

- Clock face lineup is now seven faces: `original`, `classic_analog`,
  `modern_dashboard`, `fitness_ring`, `clean_arc`, `minimalist`, and
  `weather_station`.
- Added the `weather_station` face: a seven-segment time with dark "off
  segment" ghosts, a centered weekday abbreviation, calendar date, live
  weather-condition icon, and temperature/humidity placed up the lower
  diagonals, all driven by a single Home Assistant `weather.*` entity through
  `clock_weather_entity`. Metrics and icon degrade to placeholders while the
  entity is unavailable.
- Reworked `modern_dashboard` around a cleaned-up dashboard layout with a
  **live** weather-condition icon above the time; it now subscribes to
  `clock_weather_entity` like `weather_station`. The weather source package is
  included only for these two faces, so every other face still needs no
  weather entity.
- Brought `fitness_ring` back as a refined smartwatch minute-progress ring,
  and added `minimalist` (oversized digital time and day/date). `clean_arc`
  is restored to its established cyan/red side-arc design; `original` and
  `classic_analog` are unchanged.
- Added synthetic CI fixture `tests/esp32-c3-weather-clock.yaml`; the Actions
  matrix and validation docs now cover 14 profiles.
- Added a host-platform snapshot preview harness (`tests/host-clock-preview.yaml`
  + `tests/preview/<style>.yaml`) that renders any clock face to a real 240x240
  image without hardware, and committed the resulting review images under
  `docs/media/clock-previews/` (lineup plus a 0.7.3-vs-0.8.0 face-off sheet).
- Raised the minimum supported ESPHome version to **2026.9.1** and pinned CI
  to `ghcr.io/esphome/esphome:2026.9.1`. This picks up the upstream
  `[mipi_spi] Fix reversion in dc/cs sequence for spi_16` fix relevant to the
  ESP32-S3 round-display boards.

## 0.7.3 — 2026-10-13

- Queued automatic camera alerts now re-check the originating source's
  `Camera Alert · <source>` enable switch when the queued execution starts.
  Previously the switch was consulted only when the request was submitted, so
  turning a camera's alerts off while a request waited in the queue could still
  display that camera's snapshot.
- Registered a per-source enable-callback lookup in the shared camera engine so
  the execution-time check reads the switch's current state (script parameters
  are captured at enqueue time and cannot carry it).
- Added local synthetic mirror fixtures for all three public examples
  (`tests/esp32-c3-example.yaml`, `tests/esp32-c3-example-multi-camera.yaml`,
  `tests/esp32-s3-example-template-pages.yaml`) and expanded the CI matrix to
  13 profiles, so the copy-paste examples are validated and compiled against
  current template interfaces.
- Replaced the fixed CI-profile-count check with derived consistency checks
  between the Actions matrix, `tests/` fixtures, and `docs/VALIDATION.md`, and
  added an offline check that fails if an example's package files/`vars` drift
  from its mirror or a mirror accumulates unresolved/dangling references.
- Documented that local offline checks use `python3` (stock Debian/Ubuntu hosts
  have no unversioned `python`).
- Corrected stale documentation/examples: the per-camera switch name in
  `docs/CONFIGURATION.md`, the "Commute Screen" comment in
  `examples/template-pages.example.yaml`, and the current-version statements in
  `README.md`/`docs/RELEASE_NOTES.md`.
- Recorded the pre-1.0.0 policy in `AGENTS.md`: breaking changes and
  documentation/example updates are expected without compatibility aliases or
  breaking-change notes until 1.0.0.

## 0.7.2 — 2026-10-08

- Renamed the shared numeric fonts from `temp_font` / `temp_font_compact` to
  `number_font` / `number_font_compact`. No compatibility aliases are kept;
  private YAML using the old font IDs must be updated.
- Changed normal page configuration-switch names from `<page> Screen` to
  `Screen · <page>` so Home Assistant's alphabetical Configuration list keeps
  all page controls together.
- Changed per-camera automatic alert-switch names from `<SOURCE> Alerts` to
  `Camera Alert · <SOURCE>` so camera alert controls sort together.
- Kept Firmware and other built-in configuration entities unchanged.
- Added regression coverage for the new font IDs and grouped Home Assistant
  configuration names.

## 0.7.1 — 2026-10-08

- Added `page_value_font` to `page-numeric.yaml`, allowing each numeric page
  to select its own value font while preserving `temp_font` as the default.
- Added shared `temp_font_compact` at 64 px for longer values such as commute
  durations rendered with a ` min` suffix.
- Updated numeric width measurement, vertical centering, and rendering to use
  the selected per-page font consistently.
- Added synthetic regression coverage for an explicit compact-font page and
  updated the public Commute example and configuration documentation.

## 0.7.0 — 2026-10-08

- Added one Home Assistant configuration switch per normal rotation page:
  `<page label> Screen`.
- Added `page_enabled_restore_mode` to numeric, battery, and rotation-camera
  templates. The backward-compatible default is `RESTORE_DEFAULT_ON`;
  schedule-only pages can use `RESTORE_DEFAULT_OFF`.
- Rotation now skips disabled pages while preserving configured page order and
  duration for enabled pages.
- Camera-alert resume no longer restores a normal page that was disabled while
  the alert was active.
- Numeric and battery page indicators now count enabled pages only, so disabled
  pages do not leave ghost dots.
- Added synthetic and structural regression coverage for per-page switches,
  default-off configuration, scheduler filtering, and enabled-only indicators.

- Audited all repository Markdown against the current 0.6.9 packages, hardware
  profiles, and CI workflow.
- Corrected S3 battery-keyline wording to match the optimized bold-underlay
  renderer introduced in 0.6.8.
- Fixed the hardware-override table shape and documented the normal-rotation
  display profiler threshold and scope consistently.
- Expanded validation documentation with the exact 10-profile matrix and current
  physical-test checklist.
- Reworked release notes so the current 0.6.9 source state is primary while the
  original v0.1.0 migration-candidate note is retained as historical context.
- Standardized API/OTA wording around private authentication/credentials rather
  than assuming password-based OTA.

## 0.6.9 — 2026-09-26

- Added page-aware profiling for normal rotation display updates.
- Numeric, battery, and optional rotation-camera templates now register their `page_label` alongside the ordered page registry; the shared clock reports as `clock`.
- Added `display_profile_warn_ms` with a default of `50` ms. Slow updates log the page name and complete render+flush duration under `round_minion.display`; faster updates are DEBUG-only.
- Moved normal-rotation `main_display.update()` work into a defer owned by the display component, so ESPHome's stock blocking warning is attributed to the MIPI display rather than `display_rotation`.
- Preserved page-duration semantics by waiting for the deferred display update to finish before starting each page's visible-duration timer.
- Display suspension and camera takeover cancel any pending profiled normal-page update so a stale deferred render cannot overwrite the new display state.
- Added regression coverage for profiler registration, page-label alignment, deferred display ownership, and camera-takeover cancellation.

## 0.6.8 — 2026-09-26

- Reduced display-render framebuffer work without lowering S3 color depth, full-buffer mode, or 80 MHz LCD SPI rate.
- Replaced overlapping rounded-box construction on numeric/battery pages with single-pass scanline fills.
- Replaced frequent small filled-circle arc markers with equivalent non-overlapping scanline dots.
- Reworked the S3/high-quality battery value keyline from eight offset 84 px font renders to one glyph-restricted bold underlay plus the regular white value.
- Reworked the original clock's large digit cleanup to erase only ring pixels crossing the text fields instead of filling large black rectangles.
- Preserved C3/C6 four-direction battery keyline behavior.
- Added structural regression checks for the optimized renderer paths.

## 0.6.7 — 2026-09-26

- Added a shared automatic-alert hard maximum through `camera_max_hold_ms`, defaulting to `30000` ms.
- The maximum is measured from the first successful image/hold phase, so initial download time does not consume the visible hold budget.
- Individual camera-source entries can override the shared maximum by supplying `camera_max_hold_ms` in that entry's `vars`.
- A per-camera value of `0` disables the hard cap for that source.
- The hard maximum wins over a detector that remains ON or a clear-delay tail that would otherwise extend past the limit.
- Manual snapshot duration remains controlled only by `camera_hold_time`.
- Added an INFO log when an automatic alert ends because its maximum hold was reached.
- Added CI coverage for inherited, overridden, and unlimited per-camera maximum values.

## 0.6.6 — 2026-09-26

- Reworked optional camera detector package selection to use ESPHome's supported conditional `!include` filename pattern.
- Removed the intermediate `_person_trigger` / `_vehicle_trigger` IncludeFile substitutions that produced spurious unresolved-variable warnings during config parsing and remote builds.
- Preserved existing behavior: disabled detector types still create no Home Assistant subscription, and enabled detectors retain the same press/release lifetime tracking.
- Added structural coverage for dynamic package include filenames.
- GitHub Actions now fails the config-validation step if ESPHome reports `Could not resolve substitution variable`, preventing this warning class from silently returning.

## 0.6.5 — 2026-09-26

- Renamed the shared Home Assistant time component ID from the misleading `sntp_time` to `ha_time`; the time platform remains Home Assistant.
- Added `backlight_restore_mode` with the existing `ALWAYS_ON` default, allowing scheduled devices to opt into `ALWAYS_OFF` privately.
- Documented the intentional direct use of the public ESP-IDF heap-capability API for camera RAM guards and heap diagnostics.
- Clarified that ESPHome 2026.9.0 requires Python 3.12+ for native installs and that the pinned Docker image avoids host-Python coupling.
- Updated validation documentation to describe the current 10-profile GitHub Actions config/compile matrix instead of retired six-slot-era checks.
- Added regression coverage for the Home Assistant time ID and backlight restore-mode override.

## 0.6.4 — 2026-09-25

- Added per-camera detector state tracking for automatic person/vehicle alerts.
- Automatic alerts now remain visible for at least `camera_min_hold_time` (default `7s`), continue while any enabled detector for that camera is ON, then remain visible until every enabled detector has stayed OFF for `camera_clear_delay` (default `2s`).
- Detector reactivation during the clear delay cancels the pending exit and restarts the clear delay after the next OFF transition.
- Person + vehicle sources use combined OR lifetime semantics: either active detector keeps the alert visible.
- Manual snapshot requests retain the existing fixed `camera_hold_time` behavior.
- Display OFF still cancels alerts immediately and releases camera resources.

## 0.6.3 — 2026-09-25

- Made the shared `LCD Backlight` switch the authoritative display-enabled gate, independent of whether Home Assistant or a local schedule changes it.
- Stopped page rotation and display redraw activity while the backlight switch is OFF; turning it ON starts a clean normal rotation.
- Added an extensible display-suspend callback path so optional feature packages can release resources without making the base profile depend on them.
- Camera alerts and manual snapshot requests are ignored while the display is OFF.
- Turning the display OFF during an active camera alert stops the alert/refresh scripts and releases both decoded image slots.
- Optional normal-rotation camera pages now avoid redraws/download startup while the display is OFF.
- Wi-Fi, Home Assistant subscriptions, time, Tailscale/other networking, and diagnostics remain active; this is display suspension, not deep sleep.

## 0.6.2 — 2026-09-25

- Added optional periodic alert-camera refresh through `camera_refresh_interval_ms`; the default `'0'` preserves existing single-snapshot behavior.
- Added ping-pong decoded-image slots so the current good frame remains visible while the next still downloads.
- Kept JPEG requests strictly serial with no overlapping downloads.
- Refresh errors and timeouts now keep the last good frame on screen instead of replacing it with an error screen.
- Intended 1 Hz usage on PSRAM-equipped S3 devices can be enabled privately with `camera_refresh_interval_ms: '1000'`.

## 0.6.1 — 2026-09-24

- Fixed the clock renderer so `clock_face_style` is actually expanded by ESPHome instead of being escaped as a literal.
- Added a structural regression check that rejects escaped ESPHome substitutions in the clock renderer.
- No private YAML setting name changed; existing `clock_face_style` values remain valid.

## 0.6.0 — 2026-09-24

- Added selectable clock faces through the `clock_face_style` substitution.
- Preserved the established nested-ring clock as the default `original` style.
- Added `classic_analog`, `modern_dashboard`, `fitness_ring`, and `clean_arc` styles inspired by round smartwatch/instrument layouts.
- Added shared clock fonts needed by the new renderers; no private entities are required.
- Invalid clock style names render an on-screen diagnostic instead of silently selecting a different face.

## 0.5.2 — 2026-09-23

- Removed trend/history lines from all reusable numeric and battery pages.
- Removed the underlying ESPHome graph components rather than only hiding them.
- Removed obsolete graph interval/color settings from examples, tests, and configuration documentation.
- Preserved the existing panels, arcs, primary readings, clock placement, and page-position indicators.

## 0.5.1 — 2026-09-23

- Added ESP32-C6 4 MB/no-PSRAM base and camera-enabled profiles.
- Added an explicit C6 target/variant, native USB Serial/JTAG logging, and a reference GC9A01 pin map that avoids C6 strapping, USB, UART0, and flash-reserved pins.
- Added synthetic ESPHome validation/compile coverage for C6 base and camera configurations.
- Kept C6 on the conservative 8-bit/50% framebuffer path; no Bluetooth or IEEE 802.15.4 feature is enabled by default.

## 0.5.0 — 2026-09-22

- Replaced the fixed six-slot scheduler with an ordered dynamic page registry.
- Added reusable numeric, battery, and optional camera rotation-page templates.
- Removed the fixed metric_1..metric_6 slot model entirely; all content pages are explicit templates.
- Added an independent Alerts switch for every camera source and removed the global master alert switch.
- Added a compact Last Camera Alert diagnostic; engine progress status is internal.
- Added CI coverage for 10 numeric + 1 battery + 1 camera rotation page.

## 0.1.0 — 2026-09-22

Initial public-safe package extraction. See [release notes](docs/RELEASE_NOTES.md).
No visual redesign or camera performance claim accompanies this migration.
