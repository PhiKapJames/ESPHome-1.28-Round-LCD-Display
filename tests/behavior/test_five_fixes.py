"""Executable regressions for the five reliability fixes.

Every lambda under test is extracted verbatim from an expanded real project
config by cpp_harness.py. Host stubs model only the values the lambda reads.
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import cpp_harness as h  # noqa: E402

INCLUDES = ('cstdio', 'cstdint', 'cmath', 'string', 'vector', 'functional')
REGISTRATION_FIXTURE = HERE / 'fixtures' / 'page-registration.yaml'
PUBLIC_TEXT_FIXTURE = HERE / 'fixtures' / 'public-text.yaml'

REGISTRATION_STUBS = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static std::vector<int> harness_stub_rotation_pages;
static std::vector<uint32_t> harness_stub_rotation_durations;
static std::vector<int> harness_stub_rotation_orders;
static std::vector<std::string> harness_stub_rotation_labels;
static std::vector<std::function<bool()>> harness_stub_rotation_enabled_callbacks;
static std::vector<std::function<void()>> harness_stub_rotation_enter_callbacks;
static std::vector<std::function<void()>> harness_stub_rotation_exit_callbacks;
static bool harness_stub_rotation_registry_sorted = true;
static int harness_stub_rotation_page_example_numeric = 0;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_rotation_page_enabled_example_numeric{true};
"""


class CameraDetectorStateTest(unittest.TestCase):
    """Fix 1: queued alerts must use live detector state."""

    def test_live_mask_combines_detectors_and_ignores_other_sources(self):
        config = h.expand_fixture(ROOT / 'tests' / 'esp32-c3-multi-camera.yaml')
        expression = h.find_lambda(
            config, marker='[] (const std::string &entity) -> int')
        prelude = h.DEFAULT_PRELUDE + """\
static std::vector<std::string> harness_stub_camera_detector_source_entities;
static std::vector<std::function<int()>> harness_stub_camera_detector_state_callbacks;
"""
        body = f'auto mask = {expression};\nreturn mask(entity);'
        main = """\
harness_stub_camera_detector_source_entities = {
    "camera.example_driveway", "camera.example_driveway",
    "camera.example_parking"};
harness_stub_camera_detector_state_callbacks = {
    []() { return 1; }, []() { return 2; }, []() { return 2; }};
std::printf("%d %d %d\\n",
            harness_body("camera.example_driveway"),
            harness_body("camera.example_parking"),
            harness_body("camera.example_unknown"));
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                              signature='int harness_body(const std::string &entity)',
                              main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '3 2 0')

    def test_boot_registration_reads_live_person_and_vehicle_states(self):
        config = h.expand_fixture(ROOT / 'tests' / 'esp32-c3-multi-camera.yaml')
        bodies = [
            value for value in h.check_project.all_strings(config)
            if 'Register a live state reader' in value
            and 'camera_detector_state_driveway_' in value
        ]
        self.assertEqual(len(bodies), 2)
        prelude = h.DEFAULT_PRELUDE + """\
static std::vector<std::string> harness_stub_camera_detector_source_entities;
static std::vector<std::function<int()>> harness_stub_camera_detector_state_callbacks;
static bool harness_stub_camera_detector_state_driveway_1 = true;
static bool harness_stub_camera_detector_state_driveway_2 = true;
static bool harness_stub_camera_detector_healthy_driveway_1 = true;
static bool harness_stub_camera_detector_healthy_driveway_2 = true;
static int harness_stub_camera_detector_generation_driveway_1 = 0;
static int harness_stub_camera_detector_generation_driveway_2 = 0;
static int harness_stub_ha_source_generation = 0;
static bool harness_stub_ha_source_connected = true;
static std::vector<std::function<bool()>> harness_stub_camera_detector_health_callbacks;
"""
        main = """\
harness_body();
std::printf("%zu %d %d ",
            harness_stub_camera_detector_source_entities.size(),
            harness_stub_camera_detector_state_callbacks[0](),
            harness_stub_camera_detector_state_callbacks[1]());
harness_stub_camera_detector_state_driveway_1 = false;
std::printf("%d\\n", harness_stub_camera_detector_state_callbacks[0]());
return 0;
"""
        result = h.run_lambda(
            '\n'.join(bodies), includes=INCLUDES, prelude=prelude,
            signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '2 1 2 0')

    def test_queued_alert_reconciles_live_state_and_preserves_manual(self):
        config = h.expand_fixture(ROOT / 'tests' / 'esp32-c3-camera.yaml')
        body = h.find_lambda(config, marker='Reconcile detector state at execution time.')
        prelude = h.DEFAULT_PRELUDE + """\
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_display_initialized = true;
static bool harness_stub_camera_alert_active = false;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static std::vector<std::string> harness_stub_camera_alert_source_entities;
static std::vector<std::function<bool()>> harness_stub_camera_alert_enabled_callbacks;
static std::vector<std::function<uint32_t()>> harness_stub_camera_source_last_auto_callbacks;
static std::vector<std::function<int32_t()>> harness_stub_camera_source_cooldown_ms_callbacks;
static std::function<int(const std::string &)> harness_stub_camera_current_detector_mask;
static std::function<int(const std::string &)> harness_stub_camera_healthy_detector_mask;
"""
        main = """\
auto check = [&](bool enabled, int live_mask, bool override, int age) {
  harness_stub_camera_alert_source_entities = {"camera.example_camera"};
  harness_stub_camera_alert_enabled_callbacks = {
      [enabled]() { return enabled; }};
  harness_stub_camera_current_detector_mask =
      [live_mask](const std::string &) { return live_mask; };
  harness_stub_camera_healthy_detector_mask =
      [live_mask](const std::string &) { return live_mask; };
  harness_millis = 5000;
  return harness_body("camera.example_camera", "test", override,
                      5000 - age) ? '1' : '0';
};
const char checks[] = {
    check(true, 0, false, 0),
    check(true, 2, false, 0),
    check(false, 2, false, 0),
    check(false, 0, true, 0),
    check(true, 2, false, 61000),
};
for (char value : checks) std::printf("%c", value);
std::printf("\\n");
return 0;
"""
        result = h.run_lambda(
            body, includes=INCLUDES, prelude=prelude,
            signature=('bool harness_body(const std::string &source_entity, '
                       'const std::string &status_label, bool override_request, '
                       'int requested_ms)'),
            main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        # stale clear request; live detector; disabled source; manual override;
        # expired queue entry.
        self.assertEqual(result.stdout.strip(), '01010')

    def test_only_accepted_automatic_alerts_stamp_source_cooldown(self):
        config = h.expand_fixture(ROOT / 'tests' / 'esp32-c3-multi-camera.yaml')
        condition = h.find_lambda(
            config, marker='Dropping queued camera request; detector already clear')
        stamp = h.find_lambda(
            config, marker='i < id(camera_source_cooldown_callbacks).size()')
        body = f"""\
auto accepted = [&]() -> bool {{
{condition}
}};
auto stamp_cooldown = [&]() {{
{stamp}
}};
if (accepted()) stamp_cooldown();
"""
        prelude = h.DEFAULT_PRELUDE + """\
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_display_initialized = true;
static bool harness_stub_camera_alert_active = false;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static std::vector<std::string> harness_stub_camera_alert_source_entities;
static std::vector<std::function<bool()>> harness_stub_camera_alert_enabled_callbacks;
static std::vector<std::function<void()>> harness_stub_camera_source_cooldown_callbacks;
static std::vector<std::function<uint32_t()>> harness_stub_camera_source_last_auto_callbacks;
static std::vector<std::function<int32_t()>> harness_stub_camera_source_cooldown_ms_callbacks;
static std::function<int(const std::string &)> harness_stub_camera_current_detector_mask;
static std::function<int(const std::string &)> harness_stub_camera_healthy_detector_mask;
static uint32_t harness_stub_camera_last_auto_driveway = 0;
static uint32_t harness_stub_camera_last_auto_parking = 0;
"""
        main = """\
auto check = [&](const std::string &entity, int live_mask,
                 bool override_request, uint32_t now) {
  harness_millis = now;
  harness_stub_camera_alert_source_entities = {
      "camera.example_driveway", "camera.example_parking"};
  harness_stub_camera_alert_enabled_callbacks = {
      []() { return true; }, []() { return true; }};
  harness_stub_camera_source_cooldown_callbacks = {
      []() { harness_stub_camera_last_auto_driveway = millis(); },
      []() { harness_stub_camera_last_auto_parking = millis(); }};
  harness_stub_camera_current_detector_mask =
      [live_mask](const std::string &) { return live_mask; };
  harness_stub_camera_healthy_detector_mask =
      [live_mask](const std::string &) { return live_mask; };
  harness_body(entity, "test", override_request, static_cast<int>(now));
  std::printf("%u/%u ", harness_stub_camera_last_auto_driveway,
              harness_stub_camera_last_auto_parking);
};
check("camera.example_driveway", 0, false, 1000);
check("camera.example_driveway", 1, false, 2000);
check("camera.example_parking", 2, false, 3000);
check("camera.example_driveway", 0, true, 4000);
std::printf("\\n");
return 0;
"""
        result = h.run_lambda(
            body, includes=INCLUDES, prelude=prelude,
            signature=('void harness_body(const std::string &source_entity, '
                       'const std::string &status_label, bool override_request, '
                       'int requested_ms)'),
            main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        # dropped clear request, accepted driveway, accepted parking, manual.
        self.assertEqual(result.stdout.strip(),
                         '0/0 2000/0 2000/3000 2000/3000')


class AutomaticHoldTest(unittest.TestCase):
    """Fix 2: the hard maximum overrides minimum hold and clear delay."""

    @classmethod
    def setUpClass(cls):
        cls.config = h.expand_fixture(
            ROOT / 'tests' / 'esp32-c3-multi-camera.yaml')
        cls.condition = h.find_lambda(cls.config, marker='constexpr uint32_t minimum')
        cls.prelude = """\
static uint32_t harness_millis = 0;
uint32_t millis() { return harness_millis; }
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_detection_clear_ready = false;
static uint32_t harness_stub_camera_hold_started_ms = 0;
static int32_t max_hold_ms = 0;
static constexpr uint32_t SCHEDULER_DONT_RUN = 4294967295UL;
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGD(...) ((void)0)
"""

    def test_condition_honours_maximum_before_minimum_and_clear(self):
        main = """\
auto check = [](bool active, bool clear, uint32_t start, uint32_t now,
                int32_t limit) {
  harness_stub_camera_alert_active = active;
  harness_stub_camera_detection_clear_ready = clear;
  harness_stub_camera_hold_started_ms = start;
  harness_millis = now;
  max_hold_ms = limit;
  return harness_body() ? '1' : '0';
};
const char checks[] = {
    check(true, true, 1000, 5000, 30000),
    check(true, false, 1000, 9000, 0),
    check(true, false, 1000, 5000, 3000),
    check(false, false, 1000, 2000, 0),
    check(true, true, 1000, 9000, 0),
    check(true, false, 4294967000UL, 1000UL, 3000),
    check(true, false, 4294967000UL, 4000UL, 3000),
};
for (char value : checks) std::printf("%c", value);
std::printf("\\n");
return 0;
"""
        result = h.run_lambda(self.condition, includes=INCLUDES,
                              prelude=self.prelude, signature='bool harness_body()',
                              main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        # minimum unmet; clear not ready; maximum overrides both; inactive;
        # minimum + clear satisfied; rollover before/after the maximum.
        self.assertEqual(result.stdout.strip(), '0011101')

    def test_uncapped_wait_has_no_timeout(self):
        def flatten(items):
            for step in items:
                yield step
                for block in (step, step.get('if') or {}):
                    for key in ('then', 'else'):
                        if isinstance(block.get(key), list):
                            yield from flatten(block[key])

        alert = next(script for script in self.config['script']
                     if script.get('id') == 'camera_alert')
        waits = [step for step in flatten(alert['then'])
                 if 'wait_until' in step
                 and 'min_hold_ms_raw' in str(step['wait_until'])]
        self.assertEqual(len(waits), 1)
        self.assertNotIn('timeout', waits[0]['wait_until'])


class DurationGuardTest(unittest.TestCase):
    """Fix 3: duration substitutions are checked before narrowing."""

    def registration_body(self, overrides=None):
        config = h.expand_fixture(REGISTRATION_FIXTURE, overrides)
        marker = 'static constexpr long long duration_ms'
        body = h.find_lambda(config, marker=marker)
        main = """\
harness_body();
std::printf("%u %s\\n", harness_stub_rotation_durations.at(0),
            harness_stub_rotation_labels.at(0).c_str());
return 0;
"""
        return h.run_lambda(body, includes=INCLUDES,
                            prelude=h.DEFAULT_PRELUDE + REGISTRATION_STUBS,
                            signature='void harness_body()', main_body=main)

    def test_valid_duration_registers_without_narrowing(self):
        result = self.registration_body({'page_duration_ms': '2147483647'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '2147483647 Metric')

    def test_invalid_durations_fail_at_compile_time(self):
        invalid = ('0', '-1', '4294967295', '4294967296', 'not-a-number')
        for value in invalid:
            with self.subTest(page_duration_ms=value):
                with self.assertRaises(h.HarnessError) as raised:
                    self.registration_body({'page_duration_ms': value})
                if value != 'not-a-number':
                    self.assertIn('page_duration_ms', str(raised.exception))

    def clock_interstitial_body(self, overrides=None):
        config = h.expand_fixture(
            ROOT / 'tests' / 'esp32-c3-one-metric.yaml', overrides)
        body = h.find_lambda(
            config,
            marker=('const int index = id(active_rotation_index);\n'
                    'if (index >= 0 &&\n'
                    '    static_cast<size_t>(index) < id(rotation_exit_callbacks).size() &&'))
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_normal_is_clock = false;
static int harness_stub_normal_page = 0;
static uint32_t harness_stub_normal_remaining_ms = 0;
static int harness_stub_page_clock = 1;
static int harness_stub_active_rotation_index = -1;
static std::vector<std::function<void()>> harness_stub_rotation_exit_callbacks;
struct DisplayStub { void show_page(int page) { shown = page; } int shown; };
static DisplayStub harness_stub_main_display{0};
"""
        main = """\
harness_body();
std::printf("%u %d\\n", harness_stub_normal_remaining_ms,
            harness_stub_main_display.shown);
return 0;
"""
        return h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                            signature='void harness_body()', main_body=main)

    def test_clock_interstitial_duration_is_guarded_too(self):
        result = self.clock_interstitial_body(
            {'clock_page_duration_ms': '2147483647'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '2147483647 1')
        for value in ('0', '-1', '4294967295'):
            with self.subTest(clock_page_duration_ms=value):
                with self.assertRaises(h.HarnessError) as raised:
                    self.clock_interstitial_body(
                        {'clock_page_duration_ms': value})
                self.assertIn('clock_page_duration_ms', str(raised.exception))


class HaAvailabilityTest(unittest.TestCase):
    """Fix 4: stale/unavailable HA data is never treated as current."""

    @classmethod
    def setUpClass(cls):
        cls.config = h.expand_fixture(
            ROOT / 'tests' / 'esp32-c3-one-metric.yaml')
        cls.prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_ha_source_connected = true;
static int harness_stub_ha_source_generation = 4;
""" + h.DEFAULT_PRELUDE

    def run_current(self, marker, signature, calls):
        expression = h.find_lambda(self.config, marker=marker)
        body = f'auto current = {expression};\nreturn current(generation, value);'
        main = calls + 'return 0;\n'
        return h.run_lambda(body, includes=INCLUDES, prelude=self.prelude,
                            signature=signature, main_body=main)

    def test_numeric_reading_requires_connection_generation_and_finite_value(self):
        main = """\
auto check = [&](int generation, float value) {
  return harness_body(generation, value) ? '1' : '0';
};
const char checks[] = {
    check(4, 21.5f), check(3, 21.5f), check(4, NAN),
};
harness_stub_ha_source_connected = false;
for (char value : checks) std::printf("%c", value);
std::printf("%c\\n", check(4, 21.5f));
return 0;
"""
        result = self.run_current(
            '[](int generation, float value) -> bool',
            'bool harness_body(int generation, float value)', main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1000')

    def test_text_reading_rejects_unavailable_empty_and_stale_values(self):
        main = """\
auto check = [](int generation, const std::string &value) {
  return harness_body(generation, value) ? '1' : '0';
};
std::printf("%c%c%c%c\\n", check(4, "sunny"), check(4, "unavailable"),
            check(4, ""), check(3, "sunny"));
return 0;
"""
        result = self.run_current(
            '[](int generation, const std::string &value) -> bool',
            'bool harness_body(int generation, const std::string &value)', main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1000')

    def test_weather_source_marks_unavailable_values_not_current(self):
        config = h.expand_fixture(
            ROOT / 'tests' / 'esp32-c3-weather-clock.yaml')
        body = h.find_lambda(
            config, marker='id(clock_weather_condition_value) = x;')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static std::string harness_stub_clock_weather_condition_value = "old";
static int harness_stub_clock_weather_condition_generation = -1;
static std::string harness_stub_clock_weather_temperature_unit_value = "°F";
static int harness_stub_clock_weather_unit_generation = 4;
static float harness_stub_clock_weather_temperature_value = 21.5f;
static int harness_stub_clock_weather_temperature_generation = 4;
static float harness_stub_clock_weather_humidity_value = 40.0f;
static int harness_stub_clock_weather_humidity_generation = 4;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_availability_changed = false;
"""
        main = """\
harness_body("sunny");
std::printf("%s %d %d ", harness_stub_clock_weather_condition_value.c_str(),
            harness_stub_clock_weather_condition_generation,
            harness_stub_ha_availability_changed);
harness_body("unavailable");
std::printf("%s %d %d %d%d%d\\n",
            harness_stub_clock_weather_condition_value.c_str(),
            harness_stub_clock_weather_condition_generation,
            harness_stub_ha_availability_changed,
            harness_stub_clock_weather_unit_generation,
            harness_stub_clock_weather_temperature_generation,
            harness_stub_clock_weather_humidity_generation);
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                              signature='void harness_body(const std::string &x)',
                              main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        # The condition no longer erases same-session attribute generations;
        # the parent gate hides the metrics until the condition returns.
        self.assertEqual(result.stdout.strip(), 'sunny 4 1 unavailable -1 1 444')

    def test_heartbeat_timeout_is_armed_at_boot(self):
        config = h.expand_fixture(ROOT / 'tests' / 'esp32-c3-one-metric.yaml')
        body = h.find_lambda(config, marker='Arm the heartbeat timeout at boot')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
struct ScriptStub { void execute() { executed++; } int executed = 0; };
static ScriptStub harness_stub_ha_heartbeat_timeout;
"""
        result = h.run_lambda(
            body, includes=INCLUDES, prelude=prelude,
            signature='void harness_body()',
            main_body=('harness_body();\nstd::printf("%d\\n", '
                       'harness_stub_ha_heartbeat_timeout.executed);\nreturn 0;\n'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1')

    def test_heartbeat_reconnect_restores_liveness_without_second_bump(self):
        connect = self.config['api']['on_client_connected']['then'][0]['if']
        condition = connect['condition']['lambda']
        registration = next(step['lambda'] for step in connect['then']
                            if 'lambda' in step)
        recovered = next(
            step['lambda']
            for item in self.config['script']
            if item.get('id') == 'ha_source_recovered'
            for step in item['then'] if 'lambda' in step)
        confirm = h.find_lambda(
            self.config, marker='heartbeat is the only confirmation')
        prelude = f"""\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_ha_source_connected = false;
static bool harness_stub_ha_heartbeat_lapsed = true;
static std::vector<std::string> harness_stub_ha_qualified_clients{{
    "Home Assistant 2026.11.0\\n127.0.0.1"}};
static std::vector<std::function<void()>>
    harness_stub_ha_source_recovered_callbacks;
static std::function<bool(const std::string &, const std::string &)>
    harness_stub_ha_client_qualified =
        [](const std::string &info, const std::string &) {{
          return info.compare(0, 14, "Home Assistant") == 0; }};
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_availability_changed = true;
struct RefreshStub {{ void execute(bool) {{}} }};
static RefreshStub harness_stub_ha_availability_refresh;
bool qualified(std::string client_info, std::string client_address) {{
{condition}
}}
void register_client(std::string client_info, std::string client_address) {{
{registration}
}}
void recover() {{
{recovered}
}}
void confirm() {{
{confirm}
}}
void on_connect(std::string client_info, std::string client_address) {{
  if (!qualified(client_info, client_address))
    return;
  register_client(client_info, client_address);
  recover();
}}
"""
        main = """\
auto report = [&]() {
  std::printf("%d%d%d ", harness_stub_ha_source_connected ? 1 : 0,
              harness_stub_ha_source_generation,
              harness_stub_ha_availability_changed ? 1 : 0);
};
const std::string ha = "Home Assistant 2026.11.0";
const std::string address = "127.0.0.1";
confirm();  // an accepted heartbeat ends the lapse before the reconnect
harness_body(ha, address); report();
harness_body(ha, address); report();
harness_stub_ha_source_connected = false;
harness_stub_ha_heartbeat_lapsed = false;
harness_stub_ha_source_generation = 5;  // disconnect already advanced it
harness_body(ha, address); report();
std::printf("\\n");
return 0;
"""
        result = h.run_lambda(
            'on_connect(client_info, client_address);', includes=INCLUDES,
            prelude=prelude,
            signature='void harness_body(std::string client_info, std::string client_address)',
            main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '141 140 151')

    def test_availability_redraw_respects_backlight_and_camera_alert(self):
        body = h.find_lambda(
            self.config, marker='return !id(camera_alert_active) &&')
        prelude = """\
#define id(name) harness_stub_##name
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
static bool harness_stub_camera_hold_start_valid = false;
static bool harness_stub_camera_alert_active = false;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
"""
        main = """\
const int normal = harness_body();
harness_stub_camera_alert_active = true;
const int alert = harness_body();
harness_stub_camera_alert_active = false;
harness_stub_lcd_backlight_switch.state = false;
const int off = harness_body();
std::printf("%d%d%d\\n", normal, alert, off);
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES, prelude=prelude,
                              signature='int harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '100')


class PublicTextEncodingTest(unittest.TestCase):
    """Fix 5: public substitutions are safe inside generated C++ strings."""

    def test_nul_in_public_text_is_rejected_at_expansion(self):
        with self.subTest(key='page_label'):
            config = h.expand_fixture(
                PUBLIC_TEXT_FIXTURE, {'page_label': 'A\x00B'})
            body = h.find_lambda(
                config, marker='static constexpr long long duration_ms')
            with self.assertRaises(h.HarnessError) as raised:
                h.run_lambda(
                    body, includes=INCLUDES,
                    prelude=h.DEFAULT_PRELUDE + REGISTRATION_STUBS,
                    signature='void harness_body()',
                    main_body='harness_body(); return 0;')
            self.assertIn('page_label', str(raised.exception))

        with self.subTest(key='page_suffix'):
            config = h.expand_fixture(
                PUBLIC_TEXT_FIXTURE, {'page_suffix': '°\x00C'})
            renderer = h.find_lambda(
                config, marker='snprintf(value_text, sizeof(value_text), "%.*f%s"')
            statement = re.search(
                r'snprintf\(value_text, sizeof\(value_text\), "%\.\*f%s",'
                r'.*?text\.c_str\(\); \}\)\(\)\);',
                renderer, re.S)
            self.assertIsNotNone(statement)
            body = ('char value_text[32];\n'
                    'const float value = 22.5f;\n'
                    f'{statement.group(0)}\n')
            with self.assertRaises(h.HarnessError) as raised:
                h.run_lambda(
                    body, includes=INCLUDES, signature='void harness_body()',
                    main_body='harness_body(); return 0;')
            self.assertIn('page_suffix', str(raised.exception))

    def test_page_label_survives_quotes_backslashes_apostrophes_unicode_and_tab(self):
        config = h.expand_fixture(PUBLIC_TEXT_FIXTURE)
        body = h.find_lambda(config, marker='static constexpr long long duration_ms')
        main = """\
harness_body();
std::printf("%s\\n", harness_stub_rotation_labels.at(0).c_str());
return 0;
"""
        result = h.run_lambda(body, includes=INCLUDES,
                              prelude=h.DEFAULT_PRELUDE + REGISTRATION_STUBS,
                              signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(),
                         'Office "A" \\ O\'Brien <&> ☃ 😀 100%\tOK')

    def test_page_suffix_is_a_valid_cpp_string_literal(self):
        config = h.expand_fixture(PUBLIC_TEXT_FIXTURE)
        renderer = h.find_lambda(
            config, marker='snprintf(value_text, sizeof(value_text), "%.*f%s"')
        statement = re.search(
            r'snprintf\(value_text, sizeof\(value_text\), "%\.\*f%s",'
            r'.*?text\.c_str\(\); \}\)\(\)\);',
            renderer, re.S)
        self.assertIsNotNone(statement, 'real suffix snprintf was not found')
        body = ('char value_text[32];\n'
                'const float value = 22.5f;\n'
                f'{statement.group(0)}\n'
                'std::printf("%s\\n", value_text);')
        result = h.run_lambda(body, includes=INCLUDES, signature='void harness_body()',
                              main_body='harness_body(); return 0;')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '22.5° "unit" \\ <&> 😀 100%')


if __name__ == '__main__':
    unittest.main()
