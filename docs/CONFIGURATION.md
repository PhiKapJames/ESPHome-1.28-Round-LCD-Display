# Local configuration reference

All settings below are `substitutions` unless stated otherwise. Real values go
in your local device/site YAML, outside this repository. `api`, `ota`, and
`wifi` blocks stay local and contain or reference the device's private
authentication/network settings. The shared packages deliberately contain no
`!secret` lookups.

## Package architecture

Use this project through ESPHome's `packages:` feature. It is not an
`external_components:` repository: there is no custom ESPHome component
implementation to load. The public repository owns reusable YAML renderers and
shared profiles; the private device YAML owns the concrete page/camera instances
and their Home Assistant entity mappings.

Remote package `files:` entries may intentionally reference the same template
more than once with different `vars`. This is the supported mechanism used by
the page and camera-source templates below.

## Identity and rendering

| Setting | Default | Notes |
| --- | --- | --- |
| `device_name` | `round-minion` | Set a unique name; preserve it across firmware updates. |
| `friendly_name` | `Round Minion` | User-facing device name. |
| `timezone` | `Etc/UTC` | Device timezone. |
| `clock_page_duration_ms` | `'8000'` | Clock interstitial duration after every content page. |
| `clock_face_style` | `original` | Clock renderer: `original`, `classic_analog`, `modern_dashboard`, `fitness_ring`, `clean_arc`, `minimalist`, or `weather_station`. |
| `clock_weather_entity` | `weather.home` | Home Assistant `weather.*` entity for the `modern_dashboard` and `weather_station` faces. No Home Assistant subscription is created for any other face. |

## Clock face styles

The clock is still a single shared interstitial page, but its renderer is
selectable per device with one substitution:

```yaml
substitutions:
  clock_face_style: modern_dashboard
```

Real 240x240 preview renders of every face (produced by the host snapshot
harness, no hardware required) are committed under
[`docs/media/clock-previews/`](media/clock-previews/README.md); see
[validation](VALIDATION.md#clock-face-preview-renders) for how they are made.

Available values:

- `original` — the established nested cyan/blue/purple digital face; this remains the default.
- `classic_analog` — traditional 12/3/6/9 dial, cyan tick marks, white hour/minute hands, and an AM/PM indicator.
- `modern_dashboard` — large digital time with day/date and colored perimeter markers, plus a live weather condition icon above the time.
- `fitness_ring` — smartwatch minute-progress ring around a large digital time with day/date and AM/PM.
- `clean_arc` — large centered time with cyan/red side arcs, day/date, AM/PM, and a minute-progress bar.
- `minimalist` — oversized minimal digital time and enlarged day/date, nothing else.
- `weather_station` — seven-segment time with ghosted off-segments, weekday abbreviation, larger date, live weather icon, and temperature/humidity placed up the lower diagonals, all from `clock_weather_entity`.

Every face other than `modern_dashboard` and `weather_station` intentionally
requires no weather, battery, or other Home Assistant entities. This keeps
clock selection independent of each site's available sensors. `modern_dashboard`
and `weather_station` are the exceptions: they subscribe to the single
`weather.*` entity named by `clock_weather_entity` and degrade gracefully
(placeholder temperature, humidity, and icon) while that entity is unavailable.
A later optional-data
layer can enrich individual faces without changing the base selector.

An unknown value displays a visible `CLOCK STYLE / UNKNOWN` diagnostic on the
device so configuration mistakes are obvious.

## Home Assistant data availability

| Setting | Default | Notes |
| --- | --- | --- |
| `ha_heartbeat_entity` | `''` | Optional private `binary_sensor.*` that HA updates periodically. Leave empty when no suitable entity exists. |
| `ha_heartbeat_timeout_ms` | `'30000'` | Strict integer milliseconds (1..2147483647) without a heartbeat state after which HA data is treated as stale. |

Numeric pages, battery pages, and weather clock fields carry the HA source
generation with each received value. `unavailable`/`unknown` text, non-finite
numbers, empty strings, and values from an older generation render as
placeholders. Effective availability requires a qualified authenticated HA
transport connection and, when `ha_heartbeat_entity` is set, fresh heartbeat
confirmation. Overlapping qualified connections are counted individually; only
the final qualified disconnect advances the generation once. A heartbeat lapse
hides values without changing the generation, and a qualified login alone does
not clear that lapse. Only an accepted heartbeat confirms liveness, including a
same-value replay that a binary sensor may deduplicate. The timeout is armed at
boot before the first heartbeat, so a device starting before HA's first
heartbeat can briefly show placeholders. When heartbeat tracking is enabled, a
transport gap also requires a fresh heartbeat after reconnect. Log-only clients
can neither invalidate nor restore HA data. Availability transitions redraw
through the normal profiled path only: display OFF and camera alert ownership
are still respected. `api.connected` alone is not used as proof that HA data is
current. The weather condition is the parent gate: an unavailable condition
hides metrics while preserving otherwise valid same-session attribute
generations, so a stale attribute never appears current.

Public text substitutions that appear inside generated C++ strings—page labels
and suffixes, `clock_face_style`, camera labels and entities, and `ha_base_url`—are emitted
as UTF-8 byte arrays. Quotes, backslashes, apostrophes, astral-plane Unicode
such as emoji, percent signs, and escaped control characters such as tab remain a
single valid C++ string literal; do not add your own C++ escaping. U+0000 is the
one exception: a generated C++ `static_assert` rejects it at compile time with
a field-specific message because the value crosses C-string interfaces.
Byte-preserving binary strings are not supported.

## Rotation page templates

Version 0.5.0 removes the six-page limit from the rotation engine. The display
maintains an ordered registry populated by page-template instances at boot.
Each template has a unique `page_id`, integer `page_order`, and
`page_duration_ms`. All normal-page, clock interstitial, and camera duration
settings, including the migrated native delays/timeouts, must be strict integer
milliseconds within their documented ranges; negative, zero where invalid,
overflowing, scheduler-sentinel, or non-integer-literal values fail at compile
time. Every normal
rotation page also exposes a Home Assistant configuration switch named
**Screen · <page label>**. Turning that switch OFF
removes the page from rotation; turning it back ON makes it eligible again.
The clock is still inserted automatically after every enabled normal content
page.

The `Screen · ` prefix is intentional: Home Assistant presents ESPHome
configuration entities in one Configuration list, so the prefix keeps all page
controls together under alphabetical sorting. Camera-source alert switches use
the matching `Camera Alert · ` prefix; Firmware and built-in entities keep
their native names.

Page switches default to `RESTORE_DEFAULT_ON` for backward compatibility.
Use `page_enabled_restore_mode: RESTORE_DEFAULT_OFF` for a schedule-only page
such as a commute ETA screen. Home Assistant or Node-RED can then call
`switch.turn_on` and `switch.turn_off` for that page's switch. A state change
is picked up at the next normal page boundary, so an already-visible page may
remain for the rest of its configured `page_duration_ms`.

### Numeric / temperature page

Include `packages/page-numeric.yaml` once for every numeric page. There is no
shared-code count limit.

```yaml
- path: packages/page-numeric.yaml
  vars:
    page_id: kitchen
    page_label: Kitchen
    page_entity: sensor.kitchen_temperature
    page_duration_ms: '4000'
    page_order: '10'
    page_enabled_restore_mode: RESTORE_DEFAULT_ON
    page_unit: °F
    page_suffix: °
    page_decimals: '1'
    page_value_font: number_font
    page_panel_style: '1'
    page_color_red: 0%
    page_color_green: 62%
    page_color_blue: 45%
```

`page_unit` is Home Assistant sensor metadata and does not convert values.
`page_suffix` is the text rendered after the number. Colors are independent
per page.

`page_value_font` selects the font used for the large numeric value on that
specific page. It defaults to `number_font` (84 px), preserving existing layouts.
The shared theme also provides `number_font_compact` (64 px) for longer values,
for example a commute page rendering `37 min`:

```yaml
- path: packages/page-numeric.yaml
  vars:
    page_id: commute
    page_label: Commute
    page_entity: sensor.example_commute_minutes
    page_value_font: number_font_compact
    page_suffix: " min"
    page_decimals: "0"
```

Any font ID defined in the final ESPHome configuration can be supplied through
`page_value_font`, so a private device YAML may add its own font and select it
for only the pages that need it.

Numeric and battery pages do not render history/trend graphs. No graph interval
or graph-color variables are required in local device YAMLs.

### Battery page

Include `packages/page-battery.yaml` for each battery percentage page:

```yaml
- path: packages/page-battery.yaml
  vars:
    page_id: main_battery
    page_label: Battery
    page_entity: sensor.main_battery_percent
    page_duration_ms: '4000'
    page_order: '50'
    page_enabled_restore_mode: RESTORE_DEFAULT_ON
```

The battery renderer keeps the 0–25 red, 25–50 yellow, 50–75 cyan/blue, and
75–100 green bands. Multiple battery pages are allowed.

### Camera rotation page

`packages/page-camera.yaml` deliberately puts a still camera view into normal
rotation. It is optional and separate from alert snapshots. It requires a
camera-enabled profile because it reuses that profile's shared HTTP requester.

```yaml
- path: packages/page-camera.yaml
  vars:
    page_id: driveway_view
    page_label: DRIVEWAY
    page_entity: camera.driveway
    page_duration_ms: '5000'
    page_order: '60'
    page_enabled_restore_mode: RESTORE_DEFAULT_ON
```

The page requests the camera's current `entity_picture` when it enters
rotation, releases the decoded image when it leaves, and uses the same
origin/token validation and RAM guards as the alert design. Adding a camera
rotation page does **not** change camera-alert trigger rules.

Practical limits remain the device's RAM, flash, component count, and Home
Assistant subscriptions rather than an artificial page-count constant. CI
includes a synthetic 12-content-page configuration containing 10 numeric pages,
one battery page, and one camera page.

Numeric and battery pages show a sliding page-position indicator for enabled
pages only. Up to nine page dots are displayed at once. Disabled pages do not
leave placeholder dots. When earlier enabled pages are outside the visible
window a left chevron is shown; when later enabled pages are outside the visible
window a right chevron is shown. The active page stays centered when possible.
Camera rotation pages remain clean full-screen images and do not overlay the
indicator.

## Hardware overrides

| Setting | Default | Notes |
| --- | --- | --- |
| `spi_clk_pin` | `GPIO1` | Shared C3/S3 reference wiring; hardware profiles may override it. |
| `spi_mosi_pin` | `GPIO2` | Shared C3/S3 reference wiring; hardware profiles may override it. |
| `display_cs_pin` | `GPIO5` | Shared C3/S3 reference wiring; hardware profiles may override it. |
| `display_dc_pin` | `GPIO4` | Shared C3/S3 reference wiring; hardware profiles may override it. |
| `display_reset_pin` | `GPIO9` | Shared C3/S3 reference wiring; hardware profiles may override it. |
| `backlight_pin` | `GPIO6` | Shared C3/S3 reference wiring; hardware profiles may override it. |
| `backlight_restore_mode` | `ALWAYS_ON` | Override to `ALWAYS_OFF` for devices that must boot dark until a private schedule decides otherwise. |
| `display_rotation_degrees` | `'0'` | LCD rotation in degrees. |
| `display_spi_rate` | `80MHz` | Lower locally, for example to `40MHz`, only if the physical display is unstable. |
| `display_profile_warn_ms` | `'50'` | Page-aware profiler threshold for normal rotation updates; at-or-below-threshold results are DEBUG-only. |
| `battery_outline_quality` | hardware profile | `1` = four-direction C3/C6 keyline; `2` = optimized S3 bold-underlay keyline. |

`display_color_depth`, `display_buffer_size`, and `battery_outline_quality`
are supplied by the selected hardware profile. The C3/C6 profiles use 8-bit
color with a 50% framebuffer; the S3 quad-PSRAM profile uses 16-bit color with
a 100% framebuffer.

For the C6 profile, the public reference pin map is GPIO18 clock, GPIO19 MOSI,
GPIO20 CS, GPIO21 DC, GPIO22 reset, and GPIO23 backlight. This is deliberately
separate from the older shared C3/S3 wiring because ESP32-C6 GPIO4/5/8/9/15 are
strapping pins and GPIO12/13 are native USB Serial/JTAG. Override the C6 pins in
the private device YAML if the actual PCB uses another map.

Do not copy the S3/full-buffer choice onto a C3 or C6 to silence warnings. Actual free contiguous memory matters for camera allocations.
Backlight is a manual/HA output switch. Its default restore behavior is
`ALWAYS_ON`, controlled by the `backlight_restore_mode` substitution. Devices
with strict schedules can override it locally, for example
`backlight_restore_mode: ALWAYS_OFF`, without changing the shared default.
The `LCD Backlight` switch is also the shared display-enabled gate. When it is
OFF, normal page rotation stops, no display redraws are requested, camera alert
requests are ignored, active alert refresh/download state is released, and an
optional normal-rotation camera page cleans up its image. Home Assistant entity
subscriptions, Wi-Fi, time, and other non-display services remain active.

Turning `LCD Backlight` ON starts a clean normal rotation from the first
configured content page. The shared code does not decide *why* the switch is
turned on or off: schedules and Home Assistant automations can both control the
same switch. Quiet-hours automation is not added automatically; existing
per-device schedules can remain local.

The shared display clock uses ESPHome's **Home Assistant time** platform with
the internal ID `ha_time`; it is not SNTP. Device-specific schedules that must
continue before or without a Home Assistant connection may add a separate SNTP
time source in the private device YAML.

## Optional camera feature

A `*-camera.yaml` profile adds the shared camera engine: HTTP/JPEG download,
full-screen rendering, timeout/RAM guards, and the alert queue. The engine uses
two decoded-image slots when optional periodic refresh is enabled so the current
good frame can remain visible while the next frame downloads. Only one JPEG is
downloaded/decoded at a time. Camera sources are separate instances of
`packages/camera-source.yaml`.

There is **no hard-coded camera count**. ESPHome remote packages allow the same
file to be listed repeatedly with different `vars`; each instance contributes
one HA camera attribute subscription, one manual button, one per-source cooldown,
one per-camera **Camera Alert · <SOURCE>** switch, and whichever detector subscriptions are enabled. Practical flash/RAM/API entity
limits still apply, but adding a fifth, sixth, or later camera does not require
editing this repository.

A source works with any HA `camera.*` entity. A one-lens camera needs no special
handling. For a multi-lens camera, choose the particular lens entity you want
shown.

Shared engine substitutions:

| Setting | Default | Meaning |
| --- | --- | --- |
| `ha_base_url` | `http://homeassistant.local:8123` | HA origin reachable by the device; same HA that supplies camera attributes. |
| `camera_image_width` | `'200'` | Maximum decoded source width. |
| `camera_image_height` | `'112'` | Maximum decoded source height; the renderer center-crops to fill 240×240. |
| `camera_hold_time_ms` | `'15000'` | Fixed display time in strict integer milliseconds for a successful **manual** snapshot request; `0` releases immediately. |
| `camera_min_hold_ms` | `'7000'` | Minimum display time for a successful automatic person/vehicle alert. |
| `camera_clear_delay_ms` | `'2000'` | After the minimum, all enabled detectors for that camera must remain continuously OFF for this many strict integer milliseconds before rotation resumes; `0` clears immediately. |
| `camera_max_hold_ms` | `'30000'` | Hard maximum for a successful automatic alert's hold/follow phase, measured from the first successful image. `0` disables the hard cap. A camera-source file entry can override this value for that source. |
| `camera_refresh_interval_ms` | `'0'` | Optional alert-image refresh interval in strict integer milliseconds; `0` keeps the established single-snapshot behavior. A value such as `'1000'` requests a new still about once per second, never overlapping downloads or running past the hard maximum. |
| `camera_download_timeout_ms` | `'20000'` | Whole-download cooperative backstop in strict integer milliseconds; must be at least 1. |
| `camera_error_hold_time_ms` | `'4000'` | Failure-screen duration in strict integer milliseconds; `0` releases immediately. |
| `camera_queue_expire_ms` | `'60000'` | Drop stale automatic requests that waited this long. |
| `camera_queue_max_runs` | `'20'` | Maximum active+queued alert operations; this limits backlog, **not camera count**. |
| `camera_min_free_heap` | `'100000'` | Preflight free-heap threshold. |
| `camera_min_largest_block` | `'60000'` | Preflight largest-contiguous-block threshold. |

Every guarded `*_ms` substitution above, including per-source
`camera_cooldown_ms`, is a strict integer literal in `0..2147483647`.
`camera_min_hold_ms`, `camera_queue_expire_ms`, `camera_download_timeout_ms`,
and `ha_heartbeat_timeout_ms` must be at least 1; `0` is valid only where the
table above documents an immediate release or disabled behavior. Values that
would wrap ESPHome's 32-bit scheduler time fail at compile time. The five
migrated native delays/timeouts emit bounded `uint32_t` values through
`!lambda`, so they can never become the scheduler's no-run sentinel.

When `camera_refresh_interval_ms` is greater than zero, the alert renderer uses
a ping-pong pair of image slots. The last successfully decoded frame remains on
screen while the inactive slot downloads the next JPEG. A failed or timed-out
refresh keeps the last good frame visible. When a hard maximum is configured,
the cap is rechecked before every refresh delay, the final delay is shortened
to the remaining time, and a frame that finishes after the cap is discarded
instead of promoted.

Known follow-up: periodic refresh still reuses the snapshot URL captured when
the alert began. If Home Assistant rotates that URL's token mid-alert, refresh
can keep failing until the next alert. A safe fix needs a keyed snapshot-URL
getter with origin/path/token checks and token-free logs; it is deliberately out
of scope for 0.10.0 and is not fixed here.

Automatic person/vehicle alerts are detector-driven. They remain visible for at
least `camera_min_hold_ms`, continue while any enabled detector for that
camera is ON, then require every enabled detector to remain continuously OFF for
`camera_clear_delay_ms`. If a detector turns back ON during the clear delay, that
delay is cancelled and restarts after the next clear transition. Detector state
is read again when a queued request starts: a completely clear request is
dropped, while a detector that cleared and retriggered supplies a fresh mask.
A detector already ON at boot is included in that live mask but does not itself
open an alert. The raw HA text state is authoritative for new triggers, so an ON
after an `unknown`/`unavailable` gap is not lost when the binary-sensor boolean
edge arrives first. `unknown`/`unavailable` does not count as OFF for a capped
active alert: its hold follows the last valid ON/OFF state. With no hard cap,
an unhealthy detector on the active camera is treated as clear so the alert
still ends after `camera_clear_delay_ms`. The minimum hold and the detector-clear
delay overlap: with no positive hard cap both must be satisfied, while a
positive cap wins as soon as it expires. An HA source loss starts the clear
path for an uncapped alert; a capped alert keeps its last valid detector state.
After a reconnect, a detector that stays ON without a replayed valid state is
treated as unhealthy; a fresh valid state is required before a new automatic
request is admitted.

A successful automatic alert is also bounded by `camera_max_hold_ms`, measured
from the first successfully decoded image. The default is 30 seconds. The hard
maximum wins even if a detector is still ON or the clear-delay tail has not
completed, and its elapsed-time arithmetic is safe across `millis()` rollover.
Set it to `0` to disable the cap, in which case an unavailable detector clears
the hold instead of keeping it open. A camera can override the shared value by
supplying `camera_max_hold_ms` in that camera-source entry's `vars`.

Manual snapshot requests do not follow detector state and retain the fixed
`camera_hold_time_ms`. The display-off gate still cancels either kind of alert
immediately.

Each `packages/camera-source.yaml` instance requires these variables:

| Variable | Example | Meaning |
| --- | --- | --- |
| `camera_id` | `driveway` | Unique ESPHome-ID-safe source key; use lower-case letters/numbers/underscores. |
| `camera_entity` | `camera.driveway` | Exact HA camera whose `entity_picture` is requested. |
| `camera_source_label` | `DRIVEWAY` | Loading/error footer; keep to supported uppercase glyphs. |
| `camera_status_label` | `driveway` | Human-readable status/log label. |
| `camera_button_name` | `Show Driveway Snapshot` | HA manual/automation override button. |
| `camera_trigger_person` | `'true'` | Include a person detector subscription. |
| `camera_person_entity` | `binary_sensor.driveway_person` | Person entity; supply a valid placeholder even if the trigger is false. |
| `camera_trigger_vehicle` | `'true'` | Include a vehicle detector subscription. |
| `camera_vehicle_entity` | `binary_sensor.driveway_vehicle` | Vehicle entity; supply a valid placeholder even if the trigger is false. |
| `camera_cooldown_ms` | `'60000'` | Automatic cooldown for only this source. |
| `camera_max_hold_ms` | omitted | Optional per-source override of the shared `camera_max_hold_ms`. Example: `'45000'` for 45 seconds, or `'0'` for no hard cap. |

When person and vehicle are both enabled on one source, they are **OR** triggers
both for starting the alert and for keeping it visible: the alert remains active
until both detectors are OFF and the configured clear delay has elapsed.
A vehicle-only source does not subscribe to its person entity. A manual-only
source sets both trigger flags false but still gets its snapshot button.

Every source exposes its own **Camera Alert · <SOURCE>** switch, so automatic alerts are
enabled or disabled independently per camera. Turning that switch OFF also drops
automatic requests still waiting in the queue: the switch is re-checked when a
queued request's execution starts, not only when it was submitted. That
execution also rechecks the originating source's cooldown, so one source's
recent alert cannot suppress a different source waiting in the queue. Manual
snapshot buttons bypass that source's automatic-alert switch and cooldown, but
retain the readiness/RAM safeguards.

The user-facing diagnostic is **Last Camera Alert**. It remains short, for
example `FRONT: Person` or `DRIVEWAY: Vehicle`. Manual snapshots do not
replace it. Internal download/progress status is no longer exposed as a separate
Home Assistant diagnostic entity.

Example remote package with two cameras:

```yaml
packages:
  round_minion:
    url: https://github.com/PhiKapJames/ESPHome-1.28-Round-LCD-Display
    ref: <tested-commit-sha>
    files:
      - profiles/esp32-c3-camera.yaml

      - path: packages/camera-source.yaml
        vars:
          camera_id: driveway
          camera_entity: camera.driveway
          camera_source_label: DRIVEWAY
          camera_status_label: driveway
          camera_button_name: Show Driveway Snapshot
          camera_trigger_person: 'true'
          camera_person_entity: binary_sensor.driveway_person
          camera_trigger_vehicle: 'true'
          camera_vehicle_entity: binary_sensor.driveway_vehicle
          camera_cooldown_ms: '60000'
          # Optional: override the shared 30-second maximum for this camera.
          camera_max_hold_ms: '45000'

      - path: packages/camera-source.yaml
        vars:
          camera_id: parking
          camera_entity: camera.parking
          camera_source_label: PARKING
          camera_status_label: parking
          camera_button_name: Show Parking Snapshot
          camera_trigger_person: 'false'
          camera_person_entity: binary_sensor.parking_person
          camera_trigger_vehicle: 'true'
          camera_vehicle_entity: binary_sensor.parking_vehicle
          camera_cooldown_ms: '60000'
    refresh: 1d
```

Only **one alert JPEG is decoded at a time**, regardless of how many camera
sources are configured. Source requests enter a bounded shared queue containing
strings and small parameters, not images. Per-source cooldowns suppress duplicate
automatic detections before queueing; stale automatic requests expire so a burst
cannot monopolize the display indefinitely. Manual requests bypass the source
Alerts switch and cooldown but use the same alert engine.

The original RAM thresholds are conservative checks, not guarantees of decoder
success. Camera access tokens come from each source's current `entity_picture`,
are accepted only for the configured HA origin and exact camera proxy path, and
are removed from the downloader URL after each request.

The image request is HTTP/HTTPS separate from the native encrypted ESPHome API.
An HTTP origin is unencrypted on the LAN. HTTPS requires a trusted certificate;
`verify_ssl: true` remains enabled.

## Multiple Home Assistant instances

The ESPHome builder's location does not select the source HA. Pair the device
with the intended HA instance and use that instance's entity mappings and
camera origin. Site configuration can be a local `packages` include reused by
many devices; root/device values take precedence over inherited packages.
Credentials stay in the local ESPHome `secrets.yaml`. Avoid connecting a minion
to both Home and another HA that publish colliding entity IDs unless you have a
separate deliberate routing design.


## Renderer performance notes

Version 0.4.0 precomputes the static metric and clock arc coordinates and the
60 minute-marker positions. This removes runtime sine/cosine calculations from
normal metric/clock drawing without changing those coordinates.

Version 0.6.8 reduces repeated framebuffer writes on page transitions without
lowering the configured display color depth, buffer size, or SPI rate:

- rounded metric/battery panels use one horizontal span per scanline instead of
  overlapping two filled rectangles and four filled circles;
- repeated radius-2/radius-3 arc markers use non-overlapping scanline shapes
  instead of `filled_circle()`'s duplicate border/span writes;
- the S3/high-quality battery percentage keyline uses one bold black underlay
  plus the regular white value instead of eight offset renders of the 84 px font;
- the original clock face clears only the ring pixels that cross behind its
  large hour/minute text instead of repainting large black rectangles.

The display still refreshes on each normal page transition. The previous extra
full redraw at every minute boundary was removed because normal pages already
rotate every few seconds; Home Assistant time synchronization can still request
a refresh when time first becomes valid.

C3 and the 4 MB/no-PSRAM C6 profile keep the 50% framebuffer to preserve
camera RAM headroom and use the established four-direction battery percentage
keyline. S3 quad-PSRAM keeps its 100% framebuffer and uses the optimized bold
underlay keyline. This is an intentional hardware-performance difference, not a
layout/theme change.

Version 0.6.9 adds page-aware display profiling for normal rotation. The physical
`main_display.update()` is deferred onto the MIPI display component, so ESPHome's
own blocking warning is attributed to the display rather than to
`display_rotation`. The shared profiler measures the complete render + LCD flush
duration and emits a warning such as:

```text
[W][round_minion.display]: page=Battery render+flush=90 ms (threshold=50 ms)
```

The default profiler threshold is `display_profile_warn_ms: '50'`. Faster
updates are logged at DEBUG only. Numeric, battery, and optional rotation-camera
templates register their `page_label`; the shared clock reports as `clock`.
The profiler covers normal rotation updates and measures the whole display
update; it does not currently split framebuffer render time from SPI transfer
time. Camera-alert pages use the camera engine's own update/status path rather
than the normal-rotation profiler.
