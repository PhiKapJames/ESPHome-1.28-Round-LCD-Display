# Validation

The repository uses three complementary validation layers:

1. `scripts/check_public.py` checks the public source for privacy/safety invariants.
2. `scripts/check_project.py` performs offline structural package, substitution,
   renderer, camera-routing, display-profiler, backlight-gating, and regression
   checks.
3. `.github/workflows/validate.yaml` runs the real ESPHome toolchain on every
   pull request and push to `main`. A `shared-checks` job runs the offline
   checks; the 14-profile `build` matrix and `preview` job both depend on it.
   Branch protection must require **`shared-checks` itself**, not only the
   downstream jobs: if only those jobs are required, a skipped `shared-checks`
   does not block the merge even when its checks never ran.

The Actions matrix currently covers these 14 synthetic configurations:

- `esp32-c3`
- `esp32-c3-camera`
- `esp32-c3-multi-camera`
- `esp32-c3-one-metric`
- `esp32-c3-example`
- `esp32-c3-example-multi-camera`
- `esp32-c3-weather-clock`
- `esp32-c6`
- `esp32-c6-camera`
- `esp32-s3-quad-psram`
- `esp32-s3-quad-psram-camera`
- `esp32-s3-home-migration`
- `esp32-s3-template-pages`
- `esp32-s3-example-template-pages`

The `*-example*` fixtures are local mirrors of the public `examples/` files;
`scripts/check_project.py` fails if an example's package files or `vars`
drift from its mirror, so the documented copy-paste configurations always keep
compiling against the current template interfaces.

The shared job runs the offline checks and behavioral suite once. Every
`build` matrix job then runs `esphome config` and `esphome compile` using
`ghcr.io/esphome/esphome:2026.11.0`; the separate `preview` job compiles the
weather-station preview. The config step additionally fails if
ESPHome emits `Could not resolve substitution variable`, because that warning can
otherwise coexist with a successful firmware build. The synthetic fixtures
contain no deployment secrets and are never installed by CI. The preview compile
catches drift in the host clock preview's shared HA helper IDs.

The offline Python checks are intentionally **not** described as a compiler and
do not replace ESPHome validation. Likewise, this document does not claim that
an arbitrary commit is green: check the GitHub Actions result for the exact
commit or pull request you plan to deploy.

ESPHome 2026.11.0 requires Python 3.12 or newer, and below 3.16, for a native
Python installation. The
official Docker image is the recommended way to reproduce CI without depending
on the host Python version.

To run the repository's offline checks locally:

```sh
python3 scripts/check_public.py
python3 scripts/check_project.py
```

The behavioral suite extracts the real C++ lambda bodies from expanded project
configs and compiles/runs them on the host with explicit stubs. It covers live
camera detector state, automatic maximum-hold precedence and rollover, numeric
duration guards, HA availability generations, per-source cooldown, hard-cap
refresh budgeting, detector health and HA-gap cleanup, same-value heartbeat
replay, host-preview helper dependencies, stale weather attributes, and safe
C++ string encoding. It is not an ESPHome runtime and does not replace config
validation or compile:

```sh
python3 -m unittest discover -s tests/behavior -p 'test_*.py' -v
```

To run the same real ESPHome toolchain used by CI, from the repository root:

```sh
docker run --rm -v "$PWD":/config ghcr.io/esphome/esphome:2026.11.0 \
  config tests/esp32-c3-camera.yaml

docker run --rm -v "$PWD":/config ghcr.io/esphome/esphome:2026.11.0 \
  compile tests/esp32-c3-camera.yaml

docker run --rm -v "$PWD":/config ghcr.io/esphome/esphome:2026.11.0 \
  config tests/esp32-s3-home-migration.yaml

docker run --rm -v "$PWD":/config ghcr.io/esphome/esphome:2026.11.0 \
  compile tests/esp32-s3-home-migration.yaml
```

Use another matrix fixture in the same commands when validating a profile-specific
change. The workflow remains the authoritative list of profiles that CI builds.

Those tests generate synthetic firmware. **Do not install the test fixture on
an existing device**: it intentionally has fake Wi-Fi/API/OTA credentials.
Validate and compile the private local device YAML separately for deployment.

A first physical migration should verify that identity and Home Assistant
controls are unchanged, configured pages retain their geometry, the
`round_minion.display` profiler reports the expected normal-page labels,
person/vehicle detection and manual snapshot overrides behave as intended,
queued alerts re-check live detector state, automatic alerts honor minimum/clear/max-hold
behavior, failure paths return to the playlist, display suspension resumes
cleanly, and RAM recovers after repeated camera alerts. If a heartbeat entity
is configured, disconnect it and confirm unavailable values show placeholders
without turning the backlight OFF or drawing over a camera alert, then confirm
the display refreshes after HA returns. Check any custom labels/suffixes with
quotes or non-ASCII text. Test an S3 separately before applying the S3 profile
to additional devices.


## Clock face preview renders

`tests/host-clock-preview.yaml` is a host-platform harness that renders any
clock face through the real ESPHome display engine (a `snapshot` display plus
the same gfonts and renderer code firmware uses) and writes a 240x240 BMP —
no hardware and no SDL required. `tests/preview/<style>.yaml` selects one face
per compile. These renders are the source of the committed
`docs/media/clock-previews/` review images.

Render one face (repeat per style; each fragment compiles a standalone host
binary that draws a single frame, writes it, and exits):

```sh
docker run --rm -v "$PWD":/config -w /config ghcr.io/esphome/esphome:2026.11.0 \
  compile tests/preview/weather_station.yaml
tests/preview/.esphome/build/clock-preview-weather_station/\
  .pioenvs/clock-preview-weather_station/program
# writes tests/preview/.esphome/snapshots/clock-preview-weather_station/
#   preview-weather_station.bmp
```

`scripts/check_project.py` fails if a supported clock style has no committed
preview image, and expands every `tests/preview/*.yaml` fragment so harness
substitution drift is caught offline. The images are documentation snapshots,
not golden-image tests; regenerate them when a face changes. The harnesses are
fragments and are intentionally excluded from the ESP32 compile matrix.

## ESP32-C6 profile

CI validates and compiles both the base and camera-enabled ESP32-C6 synthetic
fixtures. The profile targets 4 MB flash, no PSRAM, ESP-IDF, and native
USB Serial/JTAG logging. A successful synthetic compile proves configuration and
toolchain compatibility only; it does not claim a particular C6 board/display
wiring has been physically validated.
