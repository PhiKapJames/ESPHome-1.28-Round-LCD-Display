"""Executable regressions for the second independent PR #36 review.

Lambdas are extracted verbatim from expanded project YAML and compiled on the
host, matching the existing behavior suites.
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import cpp_harness as h  # noqa: E402
import test_junior_review as junior  # noqa: E402

INCLUDES = ('cstdio', 'cstdint', 'cmath', 'string', 'vector', 'functional')
MULTI_CAMERA = HERE.parent / 'esp32-c3-multi-camera.yaml'
HEARTBEAT = HERE.parent / 'esp32-c3-one-metric.yaml'
NO_HEARTBEAT = HERE.parent / 'esp32-c3-camera.yaml'
WEATHER = HERE.parent / 'esp32-c3-weather-clock.yaml'
TEMPLATE_PAGES = HERE.parent / 'esp32-s3-template-pages.yaml'


def run_snippets(*snippets, prelude='', main_body,
                 signature='void harness_body()'):
    return h.run_lambda(
        '// extracted snippets live in the prelude',
        includes=INCLUDES,
        prelude=prelude + '\n' + '\n'.join(snippets),
        signature=signature,
        main_body=main_body,
    )


def ha_prelude():
    probe = junior.HaSessionTest()
    hooks = junior.HaSessionTest._shared(probe)
    return junior.HaSessionTest._prelude(probe, hooks)


class DetectorHealthTest(unittest.TestCase):
    """A cached ON is not enough when its detector source stopped reporting."""

    def setUp(self):
        self.config = h.expand_fixture(MULTI_CAMERA)
        self.admission = h.find_lambda(
            self.config, marker='Reconcile detector state at execution time.')

    def test_unhealthy_cached_on_is_not_admitted(self):
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
#define ESP_LOGI(...) ((void)0)
static uint32_t harness_millis = 20000;
static uint32_t millis() { return harness_millis; }
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = false;
static std::vector<std::string> harness_stub_camera_alert_source_entities{
    "camera.example_driveway"};
static std::vector<std::function<bool()>>
    harness_stub_camera_alert_enabled_callbacks{[]() { return true; }};
static std::vector<std::function<uint32_t()>>
    harness_stub_camera_source_last_auto_callbacks{[]() { return 0U; }};
static std::vector<std::function<int32_t()>>
    harness_stub_camera_source_cooldown_ms_callbacks{
        []() { return 60000; }};
static std::function<int(const std::string &)>
    harness_stub_camera_current_detector_mask =
        [](const std::string &) { return 1; };
static bool healthy = false;
static std::function<int(const std::string &)>
    harness_stub_camera_healthy_detector_mask =
        [](const std::string &) { return healthy ? 1 : 0; };
"""
        signature = ('bool harness_body(std::string source_entity, '
                     'std::string status_label, bool override_request, '
                     'int requested_ms)')
        main = """\
const int first =
    harness_body("camera.example_driveway", "driveway", false, 19000) ? 1 : 0;
healthy = true;
const int second =
    harness_body("camera.example_driveway", "driveway", false, 19000) ? 1 : 0;
std::printf("%d%d\\n", first, second);
return 0;
"""
        result = h.run_lambda(self.admission, includes=INCLUDES, prelude=prelude,
                              signature=signature, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '01')

    def test_source_loss_ends_only_uncapped_active_alerts(self):
        boot = h.find_lambda(
            self.config, marker='Register HA source-loss cleanup')
        prefix = 'id(ha_source_lost_callbacks).push_back([](){'
        start = boot.index(prefix) + len(prefix)
        body = boot[start:boot.index('});', start)]
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_alert_is_override = false;
static int32_t harness_stub_camera_active_max_hold_ms = 45000;
static int harness_stub_camera_active_detection_mask = 1;
static bool harness_stub_camera_detection_clear_ready = false;
static int clear_starts = 0;
struct TimerStub { void execute() { clear_starts++; } };
static TimerStub harness_stub_camera_clear_timer;
"""
        snippets = (f"void loss_step() {{\n{body}\n}}",)
        main = """\
loss_step();
std::printf("%d%d ", harness_stub_camera_active_detection_mask, clear_starts);
harness_stub_camera_active_max_hold_ms = 0;
harness_stub_camera_active_detection_mask = 1;
loss_step();
std::printf("%d%d\\n", harness_stub_camera_active_detection_mask, clear_starts);
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '10 01')


class AvailabilityGapTest(unittest.TestCase):
    """Every detected HA gap runs camera cleanup exactly once."""

    def _run(self, main):
        result = h.run_lambda(
            '// hooks live in the prelude', includes=INCLUDES,
            prelude=ha_prelude(), signature='void harness_body()',
            main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_heartbeat_timeout_notifies_camera_cleanup(self):
        main = """\
on_connect("Home Assistant 2026.11.0", "127.0.0.1");
heartbeat_timeout();
std::printf("%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_lost_count);
return 0;
"""
        self.assertEqual(self._run(main), '01')

    def test_api_disconnect_notifies_camera_cleanup(self):
        main = """\
on_connect("Home Assistant 2026.11.0", "127.0.0.1");
on_disconnect("Home Assistant 2026.11.0", "127.0.0.1");
std::printf("%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_lost_count);
return 0;
"""
        self.assertEqual(self._run(main), '01')

    def test_log_only_client_churn_does_not_split_one_gap(self):
        main = """\
const std::string ha = "Home Assistant 2026.11.0";
const std::string logger = "ESPHome Device Builder";
const std::string address = "127.0.0.1";
on_connect(ha, address);
on_disconnect(ha, address);
on_connect(logger, address);
on_disconnect(logger, address);
std::printf("%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
on_connect(ha, address);
std::printf("%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
return 0;
"""
        self.assertEqual(self._run(main), '05 15')

    def test_same_value_heartbeat_replay_restores_liveness(self):
        text = h.find_lambda(
            h.expand_fixture(HEARTBEAT),
            marker='Heartbeat text state is authoritative')
        prelude = ha_prelude() + f"""
bool text_step(const std::string &x) {{
{text}
}}
"""
        main = """\
on_connect("Home Assistant 2026.11.0", "127.0.0.1");
heartbeat_timeout();
std::printf("%d ", harness_stub_ha_value_current(4, 21.5f) ? 1 : 0);
if (text_step("off")) { confirm(); recover(); }
std::printf("%d%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation,
            harness_stub_ha_value_current(4, 21.5f) ? 1 : 0);
return 0;
"""
        result = h.run_lambda(
            '// hooks live in the prelude', includes=INCLUDES,
            prelude=prelude, signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '0 141')


class DurationWrapTest(unittest.TestCase):
    """Wide values that narrow into a valid range must fail before casting."""

    def lambda_for(self, key, marker, overrides=None):
        source = (ROOT / 'tests' / 'esp32-c3-camera.yaml').read_text()
        source, count = re.subn(
            rf"({key}: ')[^']*(')", rf"\g<1>4294968296\g<2>", source, 1)
        if count == 0:
            anchor = "  friendly_name: CI Only\n"
            self.assertIn(anchor, source)
            source = source.replace(
                anchor, f"  {key}: '4294968296'\n", 1)
        descriptor, name = tempfile.mkstemp(
            prefix='.wrap-duration-', suffix='.yaml', dir=ROOT / 'tests')
        os.close(descriptor)
        path = Path(name)
        try:
            path.write_text(source, encoding='utf-8')
            return h.find_lambda(h.expand_fixture(path, overrides), marker=marker)
        finally:
            path.unlink()

    def test_wrapped_values_fail_compile(self):
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static uint32_t harness_millis = 0;
static uint32_t millis() { return harness_millis; }
#define ESP_LOGI(...) ((void)0)
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_detection_clear_ready = false;
static uint32_t harness_stub_camera_hold_started_ms = 0;
static int32_t harness_stub_camera_active_max_hold_ms = 30000;
static int32_t harness_stub_camera_snapshot_active_slot = 1;
static int32_t harness_stub_camera_snapshot_pending_slot = 0;
static std::vector<std::string> harness_stub_camera_alert_source_entities;
static std::vector<std::function<bool()>>
    harness_stub_camera_alert_enabled_callbacks;
static std::vector<std::function<uint32_t()>>
    harness_stub_camera_source_last_auto_callbacks;
static std::vector<std::function<int32_t()>>
    harness_stub_camera_source_cooldown_ms_callbacks;
static std::function<int(const std::string &)>
    harness_stub_camera_current_detector_mask =
        [](const std::string &) { return 1; };
"""
        signature = ('bool harness_body(std::string source_entity, '
                     'std::string status_label, bool override_request, '
                     'int requested_ms, int max_hold_ms)')
        main = """\
return harness_body("camera.example_camera", "test", false, 0, 0) ? 0 : 0;
"""
        cases = (
            ('camera_refresh_interval_ms',
             'camera_refresh_interval_ms must be', None),
            ('camera_queue_expire_ms', 'camera_queue_expire_ms must be', None),
            ('camera_min_hold_ms', 'camera_min_hold_ms must be', None),
        )
        for key, marker, overrides in cases:
            with self.subTest(key=key):
                body = self.lambda_for(key, marker, overrides)
                with self.assertRaises(h.HarnessError) as raised:
                    h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                                 signature=signature, main_body=main)
                self.assertIn(key, str(raised.exception))

    def test_camera_source_wide_values_fail_compile(self):
        source_prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static uint32_t harness_millis = 5000;
static uint32_t millis() { return harness_millis; }
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static SwitchStub harness_stub_camera_alerts_enabled_test{true};
static bool harness_stub_camera_alert_active = false;
static const char *harness_stub_camera_active_entity = "";
static uint32_t harness_stub_camera_last_auto_test = 0;
"""
        with self.subTest(key='camera_cooldown_ms'):
            body = self.lambda_for(
                'camera_cooldown_ms', 'camera_cooldown_ms must be')
            with self.assertRaises(h.HarnessError) as raised:
                h.run_lambda(
                    body, includes=INCLUDES, prelude=source_prelude,
                    signature='bool harness_body(bool override_request)',
                    main_body='return harness_body(false) ? 0 : 1;')
            self.assertIn('camera_cooldown_ms', str(raised.exception))
        with self.subTest(key='camera_max_hold_ms'):
            body = self.lambda_for(
                'camera_max_hold_ms', 'camera_max_hold_ms must be')
            with self.assertRaises(h.HarnessError) as raised:
                h.run_lambda(
                    body, includes=INCLUDES, signature='int harness_body()',
                    main_body='return harness_body();')
            self.assertIn('camera_max_hold_ms', str(raised.exception))


class HostPreviewTest(unittest.TestCase):
    """The weather preview boot body seeds the HA helpers the renderer reads."""

    def test_weather_preview_seeds_availability_generations(self):
        cfg = h.expand_fixture(
            HERE.parent / 'preview' / 'weather_station.yaml')
        global_ids = {item.get('id') for item in cfg.get('globals', [])}
        self.assertTrue({
            'ha_source_connected',
            'ha_source_generation',
            'ha_value_current',
            'ha_text_current',
        } <= global_ids)
        body = h.find_lambda(
            cfg, marker='Render the shared clock page exactly like firmware does.')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static int harness_stub_ha_source_generation = 4;
static std::string harness_stub_clock_weather_condition_value;
static std::string harness_stub_clock_weather_temperature_unit_value;
static float harness_stub_clock_weather_temperature_value = 0.0f;
static float harness_stub_clock_weather_humidity_value = 0.0f;
static int harness_stub_clock_weather_condition_generation = -1;
static int harness_stub_clock_weather_unit_generation = -1;
static int harness_stub_clock_weather_temperature_generation = -1;
static int harness_stub_clock_weather_humidity_generation = -1;
struct DisplayStub { int updates = 0; void update() { updates++; } };
static DisplayStub harness_stub_main_display;
"""
        main = """\
harness_body();
std::printf("%d%d%d%d%d\\n",
            harness_stub_clock_weather_condition_generation,
            harness_stub_clock_weather_unit_generation,
            harness_stub_clock_weather_temperature_generation,
            harness_stub_clock_weather_humidity_generation,
            harness_stub_main_display.updates);
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                              signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '44441')


class AlertRefreshDeadlineTest(unittest.TestCase):
    """A late frame is not promoted and hold timing starts before refresh."""

    def config(self):
        return h.expand_fixture(
            MULTI_CAMERA, {'camera_refresh_interval_ms': '5000'})

    def test_frame_acceptance_starts_hold_clock(self):
        bodies = [
            value for value in h.check_project.all_strings(self.config())
            if 'const bool first_frame = id(camera_snapshot_active_slot) == 0;'
            in value and 'get_width()' in value
        ]
        self.assertEqual(len(bodies), 2)
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGD(...) ((void)0)
#define MALLOC_CAP_8BIT 0
extern "C" unsigned heap_caps_get_free_size(unsigned) { return 200000; }
extern "C" unsigned heap_caps_get_largest_free_block(unsigned) {
  return 100000;
}
static uint32_t harness_millis = 0;
static uint32_t millis() { return harness_millis; }
static bool cached = false;
static bool harness_stub_camera_alert_active = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static int harness_stub_camera_snapshot_pending_slot = 1;
static int harness_stub_camera_snapshot_active_slot = 0;
static int harness_stub_camera_alert_phase = 0;
struct TextStub { void publish_state(const std::string &) {} };
static TextStub harness_stub_camera_alert_status;
static std::string harness_stub_camera_active_status_label = "test";
static uint32_t harness_stub_camera_hold_started_ms = 0;
static bool harness_stub_camera_hold_start_valid = false;
static std::function<bool()> harness_stub_camera_hold_cap_reached =
    []() { return false; };
struct ImageStub {
  int get_width() { return 200; }
  int get_height() { return 112; }
};
static ImageStub harness_stub_camera_snapshot;
static ImageStub harness_stub_camera_snapshot_next;
"""
        snippets = (
            f"void slot1() {{\n{bodies[0]}\n}}",
            f"void slot2() {{\n{bodies[1]}\n}}",
        )
        main = """\
harness_millis = 1000;
slot1();
std::printf("%u%d%d ", harness_stub_camera_hold_started_ms,
            harness_stub_camera_hold_start_valid ? 1 : 0,
            harness_stub_camera_snapshot_active_slot);
harness_millis = 6000;
harness_stub_camera_snapshot_pending_slot = 2;
slot2();
std::printf("%u%d%d ", harness_stub_camera_hold_started_ms,
            harness_stub_camera_hold_start_valid ? 1 : 0,
            harness_stub_camera_snapshot_active_slot);
harness_millis = 9000;
harness_stub_camera_snapshot_pending_slot = 1;
harness_stub_camera_snapshot_active_slot = 0;
cached = true;
slot1();
std::printf("%u%d%d ", harness_stub_camera_hold_started_ms,
            harness_stub_camera_hold_start_valid ? 1 : 0,
            harness_stub_camera_alert_phase);
harness_millis = 0;
cached = false;
harness_stub_camera_snapshot_pending_slot = 1;
slot1();
std::printf("%u%d%d\\n", harness_stub_camera_hold_started_ms,
            harness_stub_camera_hold_start_valid ? 1 : 0,
            harness_stub_camera_alert_phase);
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '100011 100012 100014 013')

    def test_late_frame_is_not_promoted(self):
        body = h.find_lambda(
            self.config(), marker='Camera refresh returned no fresh image')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGD(...) ((void)0)
#define MALLOC_CAP_8BIT 0
static bool cached = false;
static bool harness_stub_camera_alert_active = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static int harness_stub_camera_snapshot_pending_slot = 1;
static int harness_stub_camera_snapshot_active_slot = 0;
static std::function<bool()> harness_stub_camera_hold_cap_reached =
    []() { return true; };
struct ImageStub {
  int get_width() { return 100; }
  int get_height() { return 56; }
};
static ImageStub harness_stub_camera_snapshot;
static int harness_stub_camera_alert_phase = 1;
struct TextStub { void publish_state(const std::string &) {} };
static TextStub harness_stub_camera_alert_status;
static std::string harness_stub_camera_active_status_label = "test";
static uint32_t harness_stub_camera_hold_started_ms = 0;
static bool harness_stub_camera_hold_start_valid = false;
static uint32_t harness_millis = 0;
static uint32_t millis() { return harness_millis; }
extern "C" unsigned heap_caps_get_free_size(unsigned) { return 200000; }
extern "C" unsigned heap_caps_get_largest_free_block(unsigned) { return 100000; }
"""
        main = """\
harness_body();
std::printf("%d%d\\n", harness_stub_camera_snapshot_active_slot,
            harness_stub_camera_snapshot_pending_slot);
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                              signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '00')


class CameraPageProfileTest(unittest.TestCase):
    """Normal camera page redraws use the profiled deferred path."""

    def test_completion_redraw_is_profiled(self):
        body = h.find_lambda(
            h.expand_fixture(TEMPLATE_PAGES),
            marker='id(rotation_camera_phase_camera_front) != 2')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
struct DisplayStub {
  int active_page = 7;
  int updates = 0;
  int get_active_page() { return active_page; }
  void update() { updates++; }
};
static DisplayStub harness_stub_main_display;
struct ProfileStub {
  int calls = 0;
  void execute() { calls++; }
};
static ProfileStub harness_stub_profiled_display_update;
static int harness_stub_rotation_page_camera_front = 7;
static int harness_stub_rotation_camera_phase_camera_front = 2;
struct ImageStub {
  int get_width() { return 100; }
  int get_height() { return 56; }
};
static bool cached = false;
static ImageStub harness_stub_rotation_camera_image_camera_front;
"""
        main = """\
harness_body();
std::printf("%d%d\\n", harness_stub_profiled_display_update.calls,
            harness_stub_main_display.updates);
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                              signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '10')


class WeatherUnavailableTest(unittest.TestCase):
    """An unavailable condition hides but preserves cached attributes."""

    def test_condition_only_unavailable_hides_metrics(self):
        cfg = h.expand_fixture(WEATHER)
        body = h.find_lambda(
            cfg, marker='id(clock_weather_condition_value) = x;')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_ha_source_connected = true;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_availability_changed = false;
static std::string harness_stub_clock_weather_condition_value;
static int harness_stub_clock_weather_condition_generation = -1;
static std::string harness_stub_clock_weather_temperature_unit_value = "°F";
static int harness_stub_clock_weather_unit_generation = 4;
static float harness_stub_clock_weather_temperature_value = 21.5f;
static int harness_stub_clock_weather_temperature_generation = 4;
static float harness_stub_clock_weather_humidity_value = 40.0f;
static int harness_stub_clock_weather_humidity_generation = 4;
"""
        main = """\
harness_body("sunny");
harness_body("unavailable");
std::printf("%d%d%d%d\\n",
            harness_stub_clock_weather_condition_generation,
            harness_stub_clock_weather_unit_generation,
            harness_stub_clock_weather_temperature_generation,
            harness_stub_clock_weather_humidity_generation);
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                              signature='void harness_body(const std::string &x)',
                              main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '-1444')


if __name__ == '__main__':
    unittest.main()
