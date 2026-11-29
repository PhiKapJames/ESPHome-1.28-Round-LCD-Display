"""Regressions for the review findings on PR #36.

Lambdas are extracted verbatim from expanded project YAML and compiled on the
host with minimal stubs, exactly like test_five_fixes.py.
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
import test_five_fixes as five  # noqa: E402
import test_junior_review as junior  # noqa: E402

INCLUDES = ('cstdio', 'cstdint', 'cmath', 'string', 'vector', 'functional')
HA_CONFIG = HERE.parent / 'esp32-c3-one-metric.yaml'
NO_HEARTBEAT_CONFIG = HERE.parent / 'esp32-c3-camera.yaml'
MULTI_CAMERA_CONFIG = HERE.parent / 'esp32-c3-multi-camera.yaml'

def ha_prelude():
    probe = junior.HaSessionTest()
    hooks = junior.HaSessionTest._shared(probe)
    return junior.HaSessionTest._prelude(probe, hooks)


CAMERA_SUBMISSION_STUBS = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static uint32_t harness_millis = 0;
uint32_t millis() { return harness_millis; }
struct TextStub {
  bool has_state() const { return true; }
  std::string state = "http://example.invalid/snapshot";
};
static TextStub harness_stub_camera_picture_path_test;
struct AlertStub {
  int calls = 0;
  int32_t max_hold_ms = -1;
  bool is_running() const { return false; }
  void execute(const std::string &, const std::string &, const std::string &,
               const std::string &, bool, bool, int32_t max_hold, int32_t) {
    calls++;
    max_hold_ms = max_hold;
  }
};
static AlertStub harness_stub_camera_alert;
"""


def run_snippets(*snippets, prelude='', main_body, signature='void harness_body()'):
    """Compile extracted bodies placed in the prelude, not inside a function."""
    return h.run_lambda(
        '// extracted snippets live in the prelude',
        includes=INCLUDES,
        prelude=prelude + '\n' + '\n'.join(snippets),
        signature=signature,
        main_body=main_body,
    )


class HeartbeatGapTest(unittest.TestCase):
    """A heartbeat lapse hides values without changing the HA session."""

    def test_recovery_does_not_advance_generation_again(self):
        prelude = ha_prelude()
        main = """\
const std::string ha = "Home Assistant 2026.11.0";
const std::string address = "127.0.0.1";
auto report = []() {
  std::printf("%d%d%d ", harness_stub_ha_source_connected ? 1 : 0,
              harness_stub_ha_source_generation,
              harness_stub_ha_availability_changed ? 1 : 0);
};
on_connect(ha, address);
harness_stub_ha_source_connected = false;
harness_stub_ha_heartbeat_lapsed = true;
confirm(); recover(); report();
recover(); report();
on_disconnect(ha, address);
on_connect(ha, address);  // the connect hook performs recovery
report();
std::printf("\\n");
return 0;
"""
        result = h.run_lambda(
            '// hooks live in the prelude', includes=INCLUDES, prelude=prelude,
            signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '141 140 151')

    def test_unchanged_sensor_replay_is_current_after_the_gap(self):
        prelude = ha_prelude()
        main = """\
on_connect("Home Assistant 2026.11.0", "127.0.0.1");
heartbeat_timeout();
std::printf("%d ", harness_stub_ha_value_current(4, 21.5f) ? 1 : 0);
confirm();
recover();
std::printf("%d%d%d\\n",
            harness_stub_ha_value_current(4, 21.5f) ? 1 : 0,
            harness_stub_ha_source_generation,
            harness_stub_ha_source_connected ? 1 : 0);
return 0;
"""
        result = h.run_lambda(
            '// hooks live in the prelude', includes=INCLUDES, prelude=prelude,
            signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '0 141')


class ApiGapTest(unittest.TestCase):
    """Only the qualified HA session may invalidate cached HA readings."""

    def test_api_disconnect_and_reconnect_use_one_generation_step(self):
        prelude = ha_prelude()
        main = """\
const std::string ha = "Home Assistant 2026.11.0";
const std::string logger = "ESPHome Device Builder";
const std::string address = "127.0.0.1";
on_connect(ha, address);
on_disconnect(ha, address);
std::printf("%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_value_current(5, 21.5f) ? 1 : 0);
on_connect(logger, address);
std::printf("%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_value_current(5, 21.5f) ? 1 : 0);
on_connect(ha, address);
std::printf("%d%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_value_current(5, 21.5f) ? 1 : 0,
            harness_stub_ha_source_generation);
return 0;
"""
        result = h.run_lambda(
            '// hooks live in the prelude', includes=INCLUDES, prelude=prelude,
            signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '00 00 115')

    def test_another_qualified_session_keeps_data_current(self):
        prelude = ha_prelude()
        main = """\
const std::string ha = "Home Assistant 2026.11.0";
on_connect(ha, "127.0.0.1");
on_connect(ha, "127.0.0.2");
on_disconnect(ha, "127.0.0.1");
std::printf("%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
on_disconnect(ha, "127.0.0.2");
std::printf("%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
return 0;
"""
        result = h.run_lambda(
            '// hooks live in the prelude', includes=INCLUDES, prelude=prelude,
            signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '14 05')


class DetectorRawStateTest(unittest.TestCase):
    """Raw HA detector state drives triggers; last valid state drives holds."""

    def setUp(self):
        self.config = h.expand_fixture(MULTI_CAMERA_CONFIG)
        self.raw = h.find_lambda(
            self.config, marker='Raw HA state is authoritative')
        self.boot = h.find_lambda(
            self.config, marker='Register a live state reader')
        self.mask = h.find_lambda(self.config, marker='int mask = 0;')

    def detector_snippets(self):
        return (
            f"bool raw_step(const std::string &x) {{\n{self.raw}\n}}",
            f"void boot_step() {{\n{self.boot}\n}}",
            f"auto detector_mask = {self.mask};",
        )

    def test_unavailable_raw_state_keeps_last_valid_detector_for_hold(self):
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static std::string harness_stub_camera_detector_raw_prev_driveway_1;
static bool harness_stub_camera_detector_state_driveway_1 = false;
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_alert_is_override = false;
static std::string harness_stub_camera_active_entity = "camera.example_driveway";
static int32_t harness_stub_camera_active_max_hold_ms = 30000;
static std::vector<std::string> harness_stub_camera_detector_source_entities{
    "camera.example_driveway"};
static std::vector<std::function<int()>>
    harness_stub_camera_detector_state_callbacks;
static bool harness_stub_camera_detector_healthy_driveway_1 = false;
static int harness_stub_camera_detector_generation_driveway_1 = -1;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_source_connected = true;
static std::vector<std::function<bool()>>
    harness_stub_camera_detector_health_callbacks;
"""
        main = """\
boot_step();
raw_step("on");
std::printf("%d ", detector_mask("camera.example_driveway"));
raw_step("unavailable");
std::printf("%d ", detector_mask("camera.example_driveway"));
raw_step("off");
std::printf("%d\\n", detector_mask("camera.example_driveway"));
return 0;
"""
        result = run_snippets(*self.detector_snippets(), prelude=prelude,
                              main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1 1 0')

    def test_unavailable_clears_uncapped_active_alert_detector(self):
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static std::string harness_stub_camera_detector_raw_prev_driveway_1;
static bool harness_stub_camera_detector_state_driveway_1 = false;
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_alert_is_override = false;
static std::string harness_stub_camera_active_entity = "camera.example_driveway";
static int32_t harness_stub_camera_active_max_hold_ms = 0;
static std::vector<std::string> harness_stub_camera_detector_source_entities{
    "camera.example_driveway"};
static std::vector<std::function<int()>>
    harness_stub_camera_detector_state_callbacks;
static bool harness_stub_camera_detector_healthy_driveway_1 = false;
static int harness_stub_camera_detector_generation_driveway_1 = -1;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_source_connected = true;
static std::vector<std::function<bool()>>
    harness_stub_camera_detector_health_callbacks;
"""
        main = """\
boot_step();
raw_step("on");
std::printf("%d ", detector_mask("camera.example_driveway"));
raw_step("unavailable");
std::printf("%d\\n", detector_mask("camera.example_driveway"));
return 0;
"""
        result = run_snippets(*self.detector_snippets(), prelude=prelude,
                              main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1 0')

    def test_unavailable_does_not_clear_another_camera_detector(self):
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static std::string harness_stub_camera_detector_raw_prev_driveway_1;
static bool harness_stub_camera_detector_state_driveway_1 = false;
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_alert_is_override = false;
static std::string harness_stub_camera_active_entity = "camera.example_other";
static int32_t harness_stub_camera_active_max_hold_ms = 0;
static std::vector<std::string> harness_stub_camera_detector_source_entities{
    "camera.example_driveway"};
static std::vector<std::function<int()>>
    harness_stub_camera_detector_state_callbacks;
static bool harness_stub_camera_detector_healthy_driveway_1 = false;
static int harness_stub_camera_detector_generation_driveway_1 = -1;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_source_connected = true;
static std::vector<std::function<bool()>>
    harness_stub_camera_detector_health_callbacks;
"""
        main = """\
boot_step();
raw_step("on");
std::printf("%d ", detector_mask("camera.example_driveway"));
raw_step("unavailable");
std::printf("%d\\n", detector_mask("camera.example_driveway"));
return 0;
"""
        result = run_snippets(*self.detector_snippets(), prelude=prelude,
                              main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1 1')

    def test_rising_raw_state_reissues_request_after_binary_edge(self):
        reconcile = h.find_lambda(
            self.config, marker='Reconcile detector state at execution time.')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
#define ESP_LOGI(...) do {} while (false)
static uint32_t harness_now_ms = 20000;
static uint32_t millis() { return harness_now_ms; }
struct SwitchStub { bool state; };
static bool harness_stub_display_initialized = true;
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = false;
static bool harness_stub_camera_alert_is_override = false;
static std::string harness_stub_camera_active_entity = "camera.example_driveway";
static int32_t harness_stub_camera_active_max_hold_ms = 30000;
static std::string harness_stub_camera_detector_raw_prev_driveway_1;
static bool harness_stub_camera_detector_state_driveway_1 = false;
static std::vector<std::string> harness_stub_camera_detector_source_entities{
    "camera.example_driveway"};
static std::vector<std::function<int()>>
    harness_stub_camera_detector_state_callbacks;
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
    harness_stub_camera_current_detector_mask;
static std::function<int(const std::string &)>
    harness_stub_camera_healthy_detector_mask;
static bool harness_stub_camera_detector_healthy_driveway_1 = false;
static int harness_stub_camera_detector_generation_driveway_1 = -1;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_source_connected = true;
static std::vector<std::function<bool()>>
    harness_stub_camera_detector_health_callbacks;
"""
        snippets = self.detector_snippets() + (
            f"bool request(std::string source_entity, "
            f"std::string status_label, bool override_request, "
            f"int requested_ms) {{\n{reconcile}\n}}",
        )
        main = """\
boot_step();
harness_stub_camera_current_detector_mask = detector_mask;
harness_stub_camera_healthy_detector_mask = detector_mask;
raw_step("off");
raw_step("unavailable");
std::printf("%d", request("camera.example_driveway", "driveway", false,
                          19000) ? 1 : 0);
std::printf("%d\\n", raw_step("on") &&
             request("camera.example_driveway", "driveway", false, 20000)
                 ? 1 : 0);
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '01')


class QueuedCooldownTest(unittest.TestCase):
    """Queued alerts recheck the originating source's own cooldown."""

    def test_second_source_is_not_blocked_by_first_source_cooldown(self):
        config = h.expand_fixture(MULTI_CAMERA_CONFIG)
        condition = h.find_lambda(
            config, marker='Dropping stale queued camera request')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
#define ESP_LOGI(...) do {} while (false)
static uint32_t harness_now_ms = 20000;
static uint32_t millis() { return harness_now_ms; }
struct SwitchStub { bool state; };
static bool harness_stub_display_initialized = true;
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = false;
static std::vector<std::string> harness_stub_camera_alert_source_entities{
    "camera.example_driveway", "camera.example_parking"};
static std::vector<std::function<bool()>>
    harness_stub_camera_alert_enabled_callbacks{
        []() { return true; }, []() { return true; }};
static std::vector<std::function<uint32_t()>>
    harness_stub_camera_source_last_auto_callbacks{
        []() { return 1000U; }, []() { return 9000U; }};
static std::vector<std::function<int32_t()>>
    harness_stub_camera_source_cooldown_ms_callbacks{
        []() { return 60000; }, []() { return 10000; }};
static std::function<int(const std::string &)>
    harness_stub_camera_current_detector_mask =
        [](const std::string &) { return 1; };
static std::function<int(const std::string &)>
    harness_stub_camera_healthy_detector_mask =
        [](const std::string &) { return 1; };
"""
        main = """\
std::printf("%d%d\\n",
            harness_body("camera.example_driveway", "driveway", false, 19000)
                ? 1 : 0,
            harness_body("camera.example_parking", "parking", false, 19000)
                ? 1 : 0);
return 0;
"""
        result = h.run_lambda(
            condition, includes=INCLUDES, prelude=prelude,
            signature=('bool harness_body(std::string source_entity, '
                       'std::string status_label, bool override_request, '
                       'int requested_ms)'),
            main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '01')


class HardHoldRefreshTest(unittest.TestCase):
    """Periodic refresh stops and shortens its delay at the hard-hold cap."""

    def test_refresh_budgets_remaining_hard_hold(self):
        config = h.expand_fixture(MULTI_CAMERA_CONFIG,
                                  {'camera_refresh_interval_ms': '5000'})
        condition = h.find_lambda(
            config, marker='camera_refresh_interval_ms must be')
        delay = h.find_lambda(config, marker='return remaining < refresh_interval_ms')
        prelude = """\
static uint32_t harness_now_ms = 0;
uint32_t millis() { return harness_now_ms; }
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = true;
static uint32_t harness_stub_camera_hold_started_ms = 1000;
static int32_t harness_stub_camera_active_max_hold_ms = 30000;
static int32_t harness_stub_camera_snapshot_active_slot = 1;
static int32_t harness_stub_camera_snapshot_pending_slot = 0;
static std::function<bool()> harness_stub_camera_hold_cap_reached = []() {
  const int32_t limit_ms = harness_stub_camera_active_max_hold_ms;
  return limit_ms > 0 && harness_stub_camera_hold_start_valid &&
         (uint32_t) (millis() - harness_stub_camera_hold_started_ms) >=
             static_cast<uint32_t>(limit_ms);
};
"""
        start = h.find_lambda(
            config, marker='id(camera_snapshot_pending_slot) == 0')
        snippets = (
            f"bool keep_refreshing() {{\n{condition}\n}}",
            f"uint32_t refresh_delay() {{\n{delay}\n}}",
            f"bool start_refresh() {{\n{start}\n}}",
        )
        main = """\
harness_now_ms = 20000;
std::printf("%d%u%d ", keep_refreshing() ? 1 : 0, refresh_delay(),
            start_refresh() ? 1 : 0);
harness_now_ms = 28000;
std::printf("%d%u%d ", keep_refreshing() ? 1 : 0, refresh_delay(),
            start_refresh() ? 1 : 0);
harness_now_ms = 31000;
std::printf("%d%u%d ", keep_refreshing() ? 1 : 0, refresh_delay(),
            start_refresh() ? 1 : 0);
harness_now_ms = 31001;
std::printf("%d%u%d\\n", keep_refreshing() ? 1 : 0, refresh_delay(),
            start_refresh() ? 1 : 0);
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '150001 130001 000 000')


class DurationValidationTest(unittest.TestCase):
    """Durations must be integer milliseconds; intentional zero stays valid."""

    def camera_body(self, key, value, marker):
        source = (ROOT / 'tests' / 'esp32-c3-camera.yaml').read_text()
        source, count = re.subn(
            rf"({key}: ')[^']*(')", rf"\g<1>{value}\g<2>", source, count=1)
        if count == 0:
            anchor = "  friendly_name: CI Only\n"
            assert anchor in source
            source = source.replace(
                anchor, anchor + f"  {key}: '{value}'\n", 1)
        # Keep the fixture beside the original so package includes resolve.
        descriptor, name = tempfile.mkstemp(
            prefix='.review-duration-', suffix='.yaml', dir=ROOT / 'tests')
        os.close(descriptor)
        path = Path(name)
        try:
            path.write_text(source)
            return h.find_lambda(h.expand_fixture(path), marker=marker)
        finally:
            path.unlink()

    def test_page_and_clock_durations_reject_non_integer_text(self):
        guard = five.DurationGuardTest()
        for value in ('1.9', '1e3', ' 1000', 'not-a-number', '4294967295'):
            with self.subTest(page_duration_ms=value):
                with self.assertRaises(h.HarnessError) as raised:
                    guard.registration_body({'page_duration_ms': value})
                self.assertIn('page_duration_ms', str(raised.exception))
        for value in ('1.9', '1e3', '4294967295'):
            with self.subTest(clock_page_duration_ms=value):
                with self.assertRaises(h.HarnessError) as raised:
                    guard.clock_interstitial_body(
                        {'clock_page_duration_ms': value})
                self.assertIn('clock_page_duration_ms', str(raised.exception))

    def test_oversized_integer_durations_fail_at_compile_time(self):
        guard = five.DurationGuardTest()
        for value in ('2147483648', '4294967296', '9223372036854775808',
                      '18446744073709551617', '-9223372036854775809'):
            with self.subTest(page_duration_ms=value):
                with self.assertRaises(h.HarnessError) as raised:
                    guard.registration_body({'page_duration_ms': value})
                self.assertIn('page_duration_ms', str(raised.exception))
        for value in ('2147483648', '18446744073709551617'):
            with self.subTest(clock_page_duration_ms=value):
                with self.assertRaises(h.HarnessError) as raised:
                    guard.clock_interstitial_body(
                        {'clock_page_duration_ms': value})
                self.assertIn('clock_page_duration_ms', str(raised.exception))

        max_hold = self.camera_body(
            'camera_max_hold_ms', '18446744073709551617',
            'camera_max_hold_ms must be')
        with self.assertRaises(h.HarnessError) as raised:
            h.run_lambda(
                max_hold, includes=INCLUDES, prelude=CAMERA_SUBMISSION_STUBS,
                signature='void harness_body(bool trigger_code, '
                          'bool override_request)',
                main_body='harness_body(true, false);')
        self.assertIn('camera_max_hold_ms', str(raised.exception))

    def test_camera_durations_reject_fractional_values(self):
        cooldown = self.camera_body(
            'camera_cooldown_ms', '1.9', 'camera_cooldown_ms must be')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
#define ESP_LOGI(...) ((void)0)
static uint32_t harness_millis = 0;
uint32_t millis() { return harness_millis; }
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static SwitchStub harness_stub_camera_alerts_enabled_test{true};
static bool harness_stub_camera_alert_active = false;
static std::string harness_stub_camera_active_entity;
static uint32_t harness_stub_camera_last_auto_test = 0;
"""
        with self.assertRaises(h.HarnessError) as raised:
            h.run_lambda(
                cooldown, includes=INCLUDES, prelude=prelude,
                signature='bool harness_body(bool override_request)',
                main_body='return harness_body(false) ? 0 : 0;')
        self.assertIn('camera_cooldown_ms', str(raised.exception))

        max_hold = self.camera_body(
            'camera_max_hold_ms', '1.9', 'camera_max_hold_ms must be')
        with self.assertRaises(h.HarnessError) as raised:
            h.run_lambda(
                max_hold, includes=INCLUDES, prelude=CAMERA_SUBMISSION_STUBS,
                signature='void harness_body(bool trigger_code, '
                          'bool override_request)',
                main_body='harness_body(true, false);')
        self.assertIn('camera_max_hold_ms', str(raised.exception))

    def test_zero_is_still_valid_for_optional_camera_durations(self):
        cooldown = self.camera_body(
            'camera_cooldown_ms', '0', 'camera_cooldown_ms must be')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
#define ESP_LOGI(...) ((void)0)
static uint32_t harness_millis = 0;
uint32_t millis() { return harness_millis; }
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static SwitchStub harness_stub_camera_alerts_enabled_test{true};
static bool harness_stub_camera_alert_active = false;
static std::string harness_stub_camera_active_entity;
static uint32_t harness_stub_camera_last_auto_test = 0;
"""
        result = h.run_lambda(
            cooldown, includes=INCLUDES, prelude=prelude,
            signature='bool harness_body(bool override_request)',
            main_body='std::printf("%d\\n", harness_body(false) ? 1 : 0); return 0;')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1')

        max_hold = self.camera_body(
            'camera_max_hold_ms', '0', 'camera_max_hold_ms must be')
        result = h.run_lambda(
            max_hold, includes=INCLUDES, prelude=CAMERA_SUBMISSION_STUBS,
            signature='void harness_body(bool trigger_code, '
                      'bool override_request)',
            main_body=('harness_body(true, false);\n'
                       'std::printf("%d %d\\n", '
                       'harness_stub_camera_alert.calls, '
                       'harness_stub_camera_alert.max_hold_ms);\n'
                       'return 0;'))
        self.assertEqual(result.returncode, 0, result.stderr)
        # One admitted request carries the documented zero cap.
        self.assertEqual(result.stdout.strip(), '1 0')


class NativeDurationValidationTest(unittest.TestCase):
    """Native delays/timeouts must be bounded milliseconds, not scheduler sentinels."""

    CAMERA_FIELDS = (
        ('camera_clear_delay_ms', '2000', 'camera_clear_delay_ms_raw', True),
        ('camera_hold_time_ms', '15000', 'camera_hold_time_ms_raw', True),
        ('camera_download_timeout_ms', '20000',
         'camera_download_timeout_ms_raw', False),
        ('camera_error_hold_time_ms', '4000',
         'camera_error_hold_time_ms_raw', True),
    )

    def _camera_body(self, key, value, marker):
        return DurationValidationTest().camera_body(key, value, marker)

    def _heartbeat_body(self, value):
        source = (ROOT / 'tests' / 'esp32-c3-one-metric.yaml').read_text()
        source, count = re.subn(
            r"(  ha_heartbeat_timeout_ms: ')[^']*(')",
            rf"\g<1>{value}\g<2>", source, count=1)
        if count == 0:
            anchor = "  ha_heartbeat_entity: binary_sensor.example_ha_heartbeat\n"
            assert anchor in source
            source = source.replace(
                anchor, anchor + f"  ha_heartbeat_timeout_ms: '{value}'\n", 1)
        descriptor, name = tempfile.mkstemp(
            prefix='.review-heartbeat-', suffix='.yaml', dir=ROOT / 'tests')
        os.close(descriptor)
        path = Path(name)
        try:
            path.write_text(source)
            return h.find_lambda(
                h.expand_fixture(path), marker='ha_heartbeat_timeout_ms_raw')
        finally:
            path.unlink()

    def _run(self, body):
        return h.run_lambda(
            body, includes=INCLUDES, signature='uint32_t harness_body()',
            main_body='std::printf("%u\\n", harness_body()); return 0;')

    def test_default_and_boundary_values_are_emitted(self):
        cases = [(key, default, marker) for key, default, marker, _ in
                 self.CAMERA_FIELDS]
        cases.append(('ha_heartbeat_timeout_ms', '30000', None))
        for key, default, marker in cases:
            with self.subTest(key=key, value='default'):
                body = (self._heartbeat_body(default) if marker is None else
                        self._camera_body(key, default, marker))
                result = self._run(body)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), default)

            with self.subTest(key=key, value='upper boundary'):
                body = (self._heartbeat_body('2147483647') if marker is None
                        else self._camera_body(key, '2147483647', marker))
                result = self._run(body)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), '2147483647')

        for key, _, marker, zero_allowed in self.CAMERA_FIELDS:
            if not zero_allowed:
                continue
            with self.subTest(key=key, value='0'):
                result = self._run(self._camera_body(key, '0', marker))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), '0')

    def test_invalid_native_durations_fail_before_scheduler(self):
        for key, _, marker, zero_allowed in self.CAMERA_FIELDS:
            invalid = ['-1', '4294967295', '18446744073709551617']
            if not zero_allowed:
                invalid.append('0')
            for value in invalid:
                with self.subTest(key=key, value=value):
                    with self.assertRaises(h.HarnessError) as raised:
                        self._run(self._camera_body(key, value, marker))
                    self.assertIn(key, str(raised.exception))

        for value in ('-1', '0', '4294967295', '18446744073709551617'):
            with self.subTest(key='ha_heartbeat_timeout_ms', value=value):
                with self.assertRaises(h.HarnessError) as raised:
                    self._run(self._heartbeat_body(value))
                self.assertIn('ha_heartbeat_timeout_ms', str(raised.exception))

    def test_native_unit_syntax_is_rejected_after_migration(self):
        for key, _, marker, _ in self.CAMERA_FIELDS:
            with self.subTest(key=key):
                with self.assertRaises(h.HarnessError) as raised:
                    self._run(self._camera_body(key, '2s', marker))
                self.assertIn(key, str(raised.exception))
        with self.assertRaises(h.HarnessError) as raised:
            self._run(self._heartbeat_body('30s'))
        self.assertIn('ha_heartbeat_timeout_ms', str(raised.exception))


class StaleWeatherAttributesTest(unittest.TestCase):
    """The condition hides cached attributes without erasing them."""

    def test_condition_only_unavailable_hides_metrics(self):
        config = h.expand_fixture(HERE.parent / 'esp32-c3-weather-clock.yaml')
        bodies = {
            key: h.find_lambda(config, marker=marker)
            for key, marker in (
                ('condition', 'id(clock_weather_condition_value) = x;'),
                ('unit', 'id(clock_weather_temperature_unit_value) = x;'),
                ('temperature', 'id(clock_weather_temperature_value) = x;'),
                ('humidity', 'id(clock_weather_humidity_value) = x;'),
            )
        }
        globals_ = {
            key: junior.global_value(config, key)
            for key in ('ha_value_current', 'ha_text_current',
                        'clock_weather_parent_current',
                        'clock_weather_metric_current',
                        'clock_weather_unit_current')
        }
        prelude = f"""\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_ha_source_connected = true;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_availability_changed = false;
static std::string harness_stub_clock_weather_condition_value;
static int harness_stub_clock_weather_condition_generation = -1;
static std::string harness_stub_clock_weather_temperature_unit_value;
static int harness_stub_clock_weather_unit_generation = -1;
static float harness_stub_clock_weather_temperature_value = NAN;
static int harness_stub_clock_weather_temperature_generation = -1;
static float harness_stub_clock_weather_humidity_value = NAN;
static int harness_stub_clock_weather_humidity_generation = -1;
static std::function<bool(int, float)> harness_stub_ha_value_current =
    {globals_['ha_value_current']};
static std::function<bool(int, const std::string &)>
    harness_stub_ha_text_current = {globals_['ha_text_current']};
static std::function<bool()> harness_stub_clock_weather_parent_current =
    {globals_['clock_weather_parent_current']};
static std::function<bool(int, float)>
    harness_stub_clock_weather_metric_current =
        {globals_['clock_weather_metric_current']};
static std::function<bool(int, const std::string &)>
    harness_stub_clock_weather_unit_current =
        {globals_['clock_weather_unit_current']};
"""
        snippets = (
            f'void set_condition(const std::string &x) {{\n'
            f'{bodies["condition"]}\n}}',
            f'void set_unit(const std::string &x) {{\n'
            f'{bodies["unit"]}\n}}',
            f'void set_temperature(float x) {{\n'
            f'{bodies["temperature"]}\n}}',
            f'void set_humidity(float x) {{\n'
            f'{bodies["humidity"]}\n}}',
        )
        main = """\
auto report = []() {
  std::printf("%d%d%d%d %d%d%d\\n",
              harness_stub_clock_weather_condition_generation,
              harness_stub_clock_weather_unit_generation,
              harness_stub_clock_weather_temperature_generation,
              harness_stub_clock_weather_humidity_generation,
              harness_stub_clock_weather_unit_current(
                  harness_stub_clock_weather_unit_generation, "°C") ? 1 : 0,
              harness_stub_clock_weather_metric_current(
                  harness_stub_clock_weather_temperature_generation,
                  21.5f) ? 1 : 0,
              harness_stub_clock_weather_metric_current(
                  harness_stub_clock_weather_humidity_generation,
                  40.0f) ? 1 : 0);
};
set_condition("sunny");
set_unit("°C");
set_temperature(21.5f);
set_humidity(40.0f);
report();
set_condition("unavailable");
report();
set_condition("sunny");
report();
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(),
                         '4444 111\n-1444 000\n4444 111')


if __name__ == '__main__':
    unittest.main()
