"""Executable regressions for the PR #36 junior-developer review.

Lambdas are extracted verbatim from expanded project YAML and compiled on the
host, matching the existing behavior suites. No test reimplements the logic it
checks.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import cpp_harness as h  # noqa: E402

INCLUDES = ('cstdio', 'cstdint', 'cmath', 'string', 'vector', 'functional')
MULTI_CAMERA = HERE.parent / 'esp32-c3-multi-camera.yaml'
NO_HEARTBEAT = HERE.parent / 'esp32-c3-camera.yaml'
HEARTBEAT = HERE.parent / 'esp32-c3-one-metric.yaml'
WEATHER = HERE.parent / 'esp32-c3-weather-clock.yaml'


def run_snippets(*snippets, prelude='', main_body,
                 signature='void harness_body()'):
    return h.run_lambda(
        '// extracted snippets live in the prelude',
        includes=INCLUDES,
        prelude=prelude + '\n' + '\n'.join(snippets),
        signature=signature,
        main_body=main_body,
    )


def script(config, script_id):
    matches = [item for item in config.get('script', [])
               if item.get('id') == script_id]
    if len(matches) != 1:
        raise AssertionError(f'expected one script {script_id}, got {len(matches)}')
    return matches[0]


def global_value(config, global_id):
    matches = [item for item in config.get('globals', [])
               if item.get('id') == global_id]
    if len(matches) != 1:
        raise AssertionError(f'expected one global {global_id}, got {len(matches)}')
    value = matches[0].get('initial_value')
    if not isinstance(value, str):
        raise AssertionError(f'global {global_id} has no string initializer')
    return value


class DetectorMaskTest(unittest.TestCase):
    """Finding 1: one effective mask drives both readiness and the clear timer."""

    def test_effective_mask_controls_clear_timer(self):
        config = h.expand_fixture(MULTI_CAMERA)
        detection = script(config, 'camera_detection_state')['then'][0]['if']
        mask_lambda = detection['then'][0]['lambda']
        timer_condition = detection['then'][1]['if']['condition']['lambda']
        completion = script(config, 'camera_clear_timer')['then'][1]['lambda']

        prelude = """\
#define id(name) harness_stub_##name
static uint32_t harness_millis = 1000;
static uint32_t millis() { return harness_millis; }
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_alert_is_override = false;
static int harness_stub_camera_active_max_hold_ms = 0;
static std::string harness_stub_camera_active_entity = "camera.example_driveway";
static int harness_stub_camera_active_detection_mask = -1;
static bool harness_stub_camera_detection_clear_ready = false;
static int harness_stub_healthy_mask = 0;
static std::function<int(const std::string &)>
    harness_stub_camera_healthy_detector_mask =
        [](const std::string &) { return harness_stub_healthy_mask; };
struct TimerStub {
  int started = 0;
  int stopped = 0;
  void execute() { started++; }
  void stop() { stopped++; }
};
static TimerStub harness_stub_camera_clear_timer;
"""
        timer_expression = timer_condition.strip()
        if timer_expression.startswith('return '):
            timer_expression = timer_expression[len('return '):]
        if timer_expression.endswith(';'):
            timer_expression = timer_expression[:-1]
        snippets = (
            'void apply_detection(std::string source_entity, int detection_mask) {\n'
            f'{mask_lambda}\n'
            f'if ({timer_expression})\n'
            '  id(camera_clear_timer).execute();\n'
            'else\n'
            '  id(camera_clear_timer).stop();\n'
            '}',
            f'void complete() {{\n{completion}\n}}',
        )
        main = """\
apply_detection("camera.example_driveway", 2);
std::printf("%d%d%d ", harness_stub_camera_active_detection_mask,
            harness_stub_camera_clear_timer.started,
            harness_stub_camera_clear_timer.stopped);
complete();
std::printf("%d ", harness_stub_camera_detection_clear_ready ? 1 : 0);
harness_stub_healthy_mask = 2;
apply_detection("camera.example_driveway", 2);
std::printf("%d%d ", harness_stub_camera_active_detection_mask,
            harness_stub_camera_clear_timer.stopped);
harness_stub_healthy_mask = 0;
apply_detection("camera.example_driveway", 0);
std::printf("%d%d\\n", harness_stub_camera_active_detection_mask,
            harness_stub_camera_clear_timer.started);
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '010 1 21 02')


class HaSessionTest(unittest.TestCase):
    """Findings 2, 3 and 5: qualified HA identity, session and heartbeat gap."""

    def _shared(self):
        config = h.expand_fixture(NO_HEARTBEAT)
        api = config['api']
        connect_step = api['on_client_connected']['then'][0]['if']
        return (
            connect_step['condition']['lambda'],
            next(step['lambda'] for step in connect_step['then']
                 if 'lambda' in step),
            api['on_client_disconnected']['then'][0]['lambda'],
            global_value(config, 'ha_client_qualified'),
            global_value(config, 'ha_value_current'),
            script(config, 'ha_source_recovered')['then'][0]['lambda'],
            h.find_lambda(config, marker='A heartbeat gap affects freshness'),
            h.find_lambda(config, marker='heartbeat is the only confirmation'),
        )

    def _prelude(self, hooks):
        (condition, connected, disconnected, qualified, value_current,
         recovered, timeout, confirm) = hooks
        return f"""\
#define id(name) harness_stub_##name
static bool harness_stub_ha_source_connected = true;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_heartbeat_lapsed = false;
static bool harness_stub_ha_heartbeat_enabled = false;
static std::vector<std::string> harness_stub_ha_qualified_clients;
static bool harness_stub_ha_availability_changed = false;
static int harness_stub_lost_count = 0;
static int harness_stub_recovered_count = 0;
static int harness_stub_refresh_count = 0;
void recover();
static std::function<bool(int, float)> harness_stub_ha_value_current =
    {value_current};
static std::function<bool(const std::string &, const std::string &)>
    harness_stub_ha_client_qualified = {qualified};
static std::vector<std::function<void()>> harness_stub_ha_source_lost_callbacks{{
    []() {{ harness_stub_lost_count++; }}}};
static std::vector<std::function<void()>>
    harness_stub_ha_source_recovered_callbacks{{
        []() {{ harness_stub_recovered_count++; }}}};
struct PlainScript {{ void execute() {{ recover(); }} }};
struct ParamScript {{ void execute(bool) {{ harness_stub_refresh_count++; }} }};
static PlainScript harness_stub_ha_source_recovered;
static ParamScript harness_stub_ha_availability_refresh;
bool qualified_client(std::string client_info, std::string client_address) {{
{condition}
}}
void register_client(std::string client_info, std::string client_address) {{
{connected}
}}
void on_connect(std::string client_info, std::string client_address) {{
  if (!qualified_client(client_info, client_address))
    return;
  register_client(client_info, client_address);
  recover();
}}
void on_disconnect(std::string client_info, std::string client_address) {{
{disconnected}
}}
void recover() {{
{recovered}
}}
void confirm() {{
{confirm}
}}
void heartbeat_timeout() {{
{timeout}
}}
"""

    def _run(self, prelude, main):
        result = h.run_lambda(
            '// hooks live in the prelude', includes=INCLUDES, prelude=prelude,
            signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_nul_in_ha_client_prefix_is_rejected_at_expansion(self):
        config = h.expand_fixture(
            NO_HEARTBEAT, {'ha_client_info_prefix': 'Home\x00Assistant'})
        qualified = global_value(config, 'ha_client_qualified')
        prelude = f"""\
static std::function<bool(const std::string &, const std::string &)>
    qualified = {qualified};
"""
        with self.assertRaises(h.HarnessError) as raised:
            h.run_lambda(
                '// guard lives in the prelude', includes=INCLUDES,
                prelude=prelude, signature='int harness_body()',
                main_body='return qualified("Home Assistant", "127.0.0.1") ? 0 : 1;')
        self.assertIn('ha_client_info_prefix', str(raised.exception))

    def test_log_client_cannot_mask_ha_disconnect_or_recover(self):
        prelude = self._prelude(self._shared())
        main = """\
const std::string ha = "Home Assistant 2026.11.0";
const std::string logger = "ESPHome Device Builder";
const std::string address = "127.0.0.1";
on_connect(ha, address);
on_connect(logger, address);
std::printf("%zu%d ", harness_stub_ha_qualified_clients.size(),
            harness_stub_ha_source_generation);
on_disconnect(logger, address);
std::printf("%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
on_disconnect(ha, address);
std::printf("%d%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation,
            harness_stub_ha_value_current(4, 21.5f) ? 1 : 0);
on_connect(logger, address);
std::printf("%d ", harness_stub_ha_source_connected ? 1 : 0);
on_connect(ha, address);
std::printf("%d%d%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation,
            harness_stub_ha_value_current(5, 21.5f) ? 1 : 0,
            harness_stub_lost_count);
return 0;
"""
        self.assertEqual(self._run(prelude, main), '14 14 050 0 1511')

    def test_heartbeat_lapse_preserves_session_generation(self):
        prelude = self._prelude(self._shared())
        main = """\
on_connect("Home Assistant 2026.11.0", "127.0.0.1");
heartbeat_timeout();
std::printf("%d%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation,
            harness_stub_ha_value_current(4, 21.5f) ? 1 : 0);
confirm();
recover();
std::printf("%d%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation,
            harness_stub_ha_value_current(4, 21.5f) ? 1 : 0);
on_disconnect("Home Assistant 2026.11.0", "127.0.0.1");
recover();
std::printf("%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
on_connect("Home Assistant 2026.11.0", "127.0.0.1");
std::printf("%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_value_current(5, 21.5f) ? 1 : 0);
return 0;
"""
        self.assertEqual(self._run(prelude, main), '040 141 05 11')


class WeatherParentTest(unittest.TestCase):
    """Finding 4: parent availability gates cached attribute generations."""

    def test_parent_gate_hides_without_forgetting_attributes(self):
        config = h.expand_fixture(WEATHER)
        condition = h.find_lambda(
            config, marker='id(clock_weather_condition_value) = x;')
        unit = h.find_lambda(
            config, marker='id(clock_weather_temperature_unit_value) = x;')
        temperature = h.find_lambda(
            config, marker='id(clock_weather_temperature_value) = x;')
        humidity = h.find_lambda(
            config, marker='id(clock_weather_humidity_value) = x;')
        parent_current = global_value(config, 'clock_weather_parent_current')
        metric_current = global_value(config, 'clock_weather_metric_current')
        unit_current = global_value(config, 'clock_weather_unit_current')

        prelude = f"""\
#define id(name) harness_stub_##name
static bool harness_stub_ha_source_connected = true;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_availability_changed = false;
static std::string harness_stub_clock_weather_condition_value = "sunny";
static int harness_stub_clock_weather_condition_generation = 4;
static std::string harness_stub_clock_weather_temperature_unit_value = "°F";
static int harness_stub_clock_weather_unit_generation = 4;
static float harness_stub_clock_weather_temperature_value = 21.5f;
static int harness_stub_clock_weather_temperature_generation = 4;
static float harness_stub_clock_weather_humidity_value = 40.0f;
static int harness_stub_clock_weather_humidity_generation = 4;
static std::function<bool(int, float)> harness_stub_ha_value_current =
    [](int generation, float value) {{ return std::isfinite(value) &&
        id(ha_source_connected) && generation == id(ha_source_generation); }};
static std::function<bool(int, const std::string &)>
    harness_stub_ha_text_current = [](int generation, const std::string &value) {{
      return id(ha_source_connected) &&
             generation == id(ha_source_generation) && !value.empty() &&
             value != "unknown" && value != "unavailable";
    }};
struct RefreshStub {{ void execute(bool) {{}} }};
static RefreshStub harness_stub_ha_availability_refresh;
static std::function<bool()> harness_stub_clock_weather_parent_current =
    {parent_current};
static std::function<bool(int, float)> harness_stub_clock_weather_metric_current =
    {metric_current};
static std::function<bool(int, const std::string &)>
    harness_stub_clock_weather_unit_current = {unit_current};
void condition(std::string x) {{
{condition}
}}
void unit(std::string x) {{
{unit}
}}
void temperature(float x) {{
{temperature}
}}
void humidity(float x) {{
{humidity}
}}
"""
        main = """\
std::printf("%d ", harness_stub_clock_weather_metric_current(
    harness_stub_clock_weather_temperature_generation,
    harness_stub_clock_weather_temperature_value) ? 1 : 0);
condition("unavailable");
std::printf("%d%d ", harness_stub_clock_weather_temperature_generation,
            harness_stub_clock_weather_metric_current(
                harness_stub_clock_weather_temperature_generation,
                harness_stub_clock_weather_temperature_value) ? 1 : 0);
temperature(22.5f);
std::printf("%d ", harness_stub_clock_weather_metric_current(
    harness_stub_clock_weather_temperature_generation,
    harness_stub_clock_weather_temperature_value) ? 1 : 0);
condition("sunny");
std::printf("%d%d ", harness_stub_clock_weather_metric_current(
    harness_stub_clock_weather_temperature_generation,
    harness_stub_clock_weather_temperature_value) ? 1 : 0,
    harness_stub_clock_weather_unit_current(
        harness_stub_clock_weather_unit_generation,
        harness_stub_clock_weather_temperature_unit_value) ? 1 : 0);
temperature(NAN);
std::printf("%d\\n", harness_stub_clock_weather_metric_current(
    harness_stub_clock_weather_temperature_generation,
    harness_stub_clock_weather_temperature_value) ? 1 : 0);
return 0;
"""
        result = h.run_lambda(
            '// callbacks live in the prelude', includes=INCLUDES,
            prelude=prelude, signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1 40 0 11 0')


class QueueCoalescingTest(unittest.TestCase):
    """Finding 6: one waiting automatic request per source, bounded capacity."""

    def test_pending_requests_are_coalesced_and_released(self):
        config = h.expand_fixture(MULTI_CAMERA)
        guards = {}
        submits = {}
        for item in config['script']:
            script_id = item.get('id', '')
            if script_id.startswith('camera_source_request_'):
                guards[script_id] = item['then'][0]['if']['condition']['lambda']
                submits[script_id] = item['then'][0]['if']['then'][1]['lambda']
        self.assertEqual(set(guards), {
            'camera_source_request_driveway',
            'camera_source_request_parking',
            'camera_source_request_backyard',
            'camera_source_request_garage',
            'camera_source_request_side',
            'camera_source_request_street',
        })
        start = script(config, 'camera_alert')['then'][0]['if']['condition']['lambda']
        prelude = """\
#define id(name) harness_stub_##name
#define ESP_LOGI(...) ((void)0)
static uint32_t harness_millis = 20000;
static uint32_t millis() { return harness_millis; }
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = false;
static std::string harness_stub_camera_active_entity = "camera.example_driveway";
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
struct EnabledStub { bool state = true; };
static EnabledStub harness_stub_camera_alerts_enabled_parking;
static EnabledStub harness_stub_camera_alerts_enabled_street;
static uint32_t harness_stub_camera_last_auto_parking = 0;
static uint32_t harness_stub_camera_last_auto_street = 0;
struct PathStub {
  bool has_state() const { return true; }
  std::string state = "/api/camera_proxy/camera.example_placeholder?token=synthetic";
};
static PathStub harness_stub_camera_picture_path_parking;
static PathStub harness_stub_camera_picture_path_street;
struct AlertStub {
  bool running = false;
  int calls = 0;
  bool is_running() { return running; }
  void execute(std::string, std::string, std::string, std::string,
               int, bool, int, int) { calls++; }
};
static AlertStub harness_stub_camera_alert;
static std::vector<std::string> harness_stub_camera_alert_source_entities{
    "camera.example_parking", "camera.example_street"};
static std::vector<std::function<bool()>>
    harness_stub_camera_alert_enabled_callbacks{
        []() { return true; }, []() { return true; }};
static std::vector<std::function<uint32_t()>>
    harness_stub_camera_source_last_auto_callbacks{
        []() { return (uint32_t) 0; }, []() { return (uint32_t) 0; }};
static std::vector<std::function<void()>>
    harness_stub_camera_source_cooldown_callbacks;
static std::vector<std::function<int32_t()>>
    harness_stub_camera_source_cooldown_ms_callbacks{
        []() { return 60000; }, []() { return 30000; }};
static std::function<int(const std::string &)>
    harness_stub_camera_healthy_detector_mask =
        [](const std::string &) { return 1; };
static uint32_t harness_stub_normal_started_ms = 20000;
static uint32_t harness_stub_normal_remaining_ms = 8000;
static bool harness_stub_rotation_resume_pending = false;
static int harness_stub_active_rotation_index = -1;
static std::vector<std::function<void()>> harness_stub_rotation_exit_callbacks;
static int harness_stub_camera_alert_trigger_code = 0;
static int harness_stub_camera_active_max_hold_ms = 0;
static bool harness_stub_camera_alert_is_override = false;
static int harness_stub_camera_active_detection_mask = 0;
static bool harness_stub_camera_detection_clear_ready = false;
static uint32_t harness_stub_camera_hold_started_ms = 0;
static bool harness_stub_camera_hold_start_valid = false;
static std::string harness_stub_camera_snapshot_base_url;
static std::string harness_stub_camera_active_source_label;
static std::string harness_stub_camera_active_status_label;
struct TextStub { void publish_state(const std::string &) {} };
static TextStub harness_stub_last_camera_alert;
static TextStub harness_stub_camera_alert_status;
"""
        snippets = []
        for suffix in ('parking', 'street'):
            guard = guards[f'camera_source_request_{suffix}']
            submit = submits[f'camera_source_request_{suffix}']
            snippets.append(
                f'bool {suffix}_guard(bool override_request) {{\n{guard}\n}}')
            snippets.append(
                f'void {suffix}_submit(bool override_request, '
                'int trigger_code) {\n'
                f'{submit}\n}}')
        snippets.append(
            'bool start(std::string source_entity, std::string source_label, '
            'std::string status_label, int trigger_code, '
            'bool override_request, int max_hold_ms, int requested_ms) {\n'
            f'{start}\n}}')
        main = """\
int parking_allowed = 0;
for (int i = 0; i < 19; i++)
  if (parking_guard(false)) parking_allowed++;
std::printf("%d%d ", parking_allowed, street_guard(false) ? 1 : 0);
std::printf("%zu%d ", harness_stub_camera_pending_auto_sources.size(),
            harness_stub_camera_alert_outstanding);
parking_submit(false, 2);
street_submit(false, 2);
std::printf("%d%zu%d ", harness_stub_camera_alert.calls,
            harness_stub_camera_pending_auto_sources.size(),
            harness_stub_camera_alert_outstanding);
start("camera.example_parking", "PARKING", "parking", 2, false, 30000, 20000);
start("camera.example_street", "STREET", "street", 2, false, 0, 20000);
std::printf("%zu%d ", harness_stub_camera_pending_auto_sources.size(),
            harness_stub_camera_alert_outstanding);
std::printf("%d ", parking_guard(false) ? 1 : 0);
harness_stub_camera_alert_outstanding = 20;
parking_guard(false);
parking_submit(false, 2);
std::printf("%zu%d ", harness_stub_camera_pending_auto_sources.size(),
            harness_stub_camera_alert_outstanding);
parking_guard(true);
std::printf("%d ", parking_guard(true) ? 1 : 0);
harness_stub_camera_alert_active = false;
std::printf("%d ", parking_guard(true) ? 1 : 0);
harness_stub_camera_alert_outstanding = 0;
parking_submit(true, 0);
start("camera.example_parking", "PARKING", "parking", 0, true, 0, 20000);
std::printf("%d%zu%d\\n", harness_stub_camera_alert.calls,
            harness_stub_camera_pending_auto_sources.size(),
            harness_stub_camera_alert_outstanding);
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '11 20 222 00 1 020 1 1 300')


if __name__ == '__main__':
    unittest.main()
