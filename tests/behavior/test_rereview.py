"""Executable regressions for the PR #36 re-review blockers R1-R4.

Every checked body is extracted verbatim from expanded project YAML. Wrappers
preserve the runtime boundaries that matter: each YAML action/lambda keeps its
own return, and the queue stub mirrors ESPHome 2026.11.0 QueueingScript admission.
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
HEARTBEAT = HERE.parent / 'esp32-c3-one-metric.yaml'


def run_snippets(*snippets, prelude='', main_body):
    return h.run_lambda(
        '// extracted snippets live in the prelude',
        includes=INCLUDES, prelude=prelude + '\n' + '\n'.join(snippets),
        signature='void harness_body()', main_body=main_body)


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
    return matches[0]['initial_value']


def nested_lambda(node, marker):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == 'lambda' and isinstance(value, str) and marker in value:
                return value
            found = nested_lambda(value, marker)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = nested_lambda(value, marker)
            if found is not None:
                return found
    return None


def callback_body(text, marker):
    """Return the body of the [](){} callback following a distinctive comment."""
    at = text.index(marker)
    open_at = text.index('[](){', at)
    start = text.index('{', open_at)
    depth = 0
    for index in range(start, len(text)):
        if text[index] == '{':
            depth += 1
        elif text[index] == '}':
            depth -= 1
            if depth == 0:
                return text[start + 1:index]
    raise AssertionError(f'unbalanced callback after {marker!r}')


class QueueAdmissionTest(unittest.TestCase):
    """R1: a running queued alert must accept other cameras and manual requests."""

    def _hooks(self):
        config = h.expand_fixture(MULTI_CAMERA)
        guards, submits = {}, {}
        for item in config['script']:
            sid = item.get('id', '')
            if sid.startswith('camera_source_request_'):
                guards[sid] = item['then'][0]['if']['condition']['lambda']
                submits[sid] = item['then'][0]['if']['then'][1]['lambda']
        return guards, submits

    def test_busy_queue_retains_other_cameras_and_manual_requests(self):
        guards, submits = self._hooks()
        prelude = """\
#define id(name) harness_stub_##name
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
static uint32_t harness_millis = 20000;
static uint32_t millis() { return harness_millis; }
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = true;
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
 struct QueueStub {
  int max_runs = 20;
  int num_queued = 0;
  bool running = false;
  int accepted = 0;
  int rejected = 0;
  std::vector<int> entries;  // negative = running, positive = waiting code
  bool is_running() { return running; }
  void execute(std::string, std::string, std::string, std::string,
               int code, bool, int, int) {
    if (running || num_queued > 0) {
      if (num_queued + 1 >= max_runs) { rejected++; return; }
      num_queued++;
      entries.push_back(code);
      accepted++;
      return;
    }
    entries.push_back(-code);
    running = true;
    accepted++;
  }
  void finish() { running = false; }
  void loop() {
    if (num_queued > 0 && !running) { num_queued--; running = true; }
  }
  void stop() { num_queued = 0; running = false; entries.clear(); }
};
static QueueStub harness_stub_camera_alert;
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
static int harness_stub_camera_last_auto_value = 0;
"""
        snippets = []
        for suffix in ('parking', 'street'):
            snippets.append(
                f'bool {suffix}_guard(bool override_request) {{\n'
                f"{guards[f'camera_source_request_{suffix}']}\n}}")
            snippets.append(
                f'void {suffix}_submit(bool override_request, int trigger_code) {{\n'
                f"{submits[f'camera_source_request_{suffix}']}\n}}")
        main = """\
harness_stub_camera_alert.execute("a", "a", "a", "a", 1, false, 0, 20000);
std::printf("%d ", harness_stub_camera_alert.running ? 1 : 0);
for (int i = 0; i < 5; i++)
  if (parking_guard(false)) parking_submit(false, 1);
for (int i = 0; i < 5; i++)
  if (street_guard(false)) street_submit(false, 2);
if (parking_guard(true)) parking_submit(true, 0);
std::printf("%d%d%zu%d ", harness_stub_camera_alert.accepted,
            harness_stub_camera_alert.rejected,
            harness_stub_camera_pending_auto_sources.size(),
            harness_stub_camera_alert_outstanding);
std::printf("%d%d ", harness_stub_camera_alert_entries_ok(),
            harness_stub_camera_alert_outstanding_ok());
return 0;
"""
        # The two bookkeeping helpers below are defined in the prelude by the
        # snippet builder; keep the main small and explicit.
        prelude += """\
static int harness_stub_camera_alert_entries_ok() {
  return (harness_stub_camera_alert.entries.size() == 4) ? 1 : 0;
}
static int harness_stub_camera_alert_outstanding_ok() {
  return (harness_stub_camera_alert_outstanding == 3) ? 1 : 0;
}
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1 4023 11')

    def test_capacity_and_between_runs_agree_with_native_admission(self):
        guards, submits = self._hooks()
        prelude = """\
#define id(name) harness_stub_##name
#define ESP_LOGI(...) ((void)0)
static uint32_t harness_millis = 20000;
static uint32_t millis() { return harness_millis; }
static bool harness_stub_display_initialized = true;
struct SwitchStub { bool state; };
static SwitchStub harness_stub_lcd_backlight_switch{true};
static bool harness_stub_camera_alert_active = false;
static std::string harness_stub_camera_active_entity;
static std::vector<std::string> harness_stub_camera_pending_auto_sources;
static int harness_stub_camera_alert_outstanding = 0;
struct EnabledStub { bool state = true; };
static EnabledStub harness_stub_camera_alerts_enabled_parking;
static uint32_t harness_stub_camera_last_auto_parking = 0;
struct PathStub {
  bool has_state() const { return true; }
  std::string state = "/api/camera_proxy/camera.example_placeholder?token=synthetic";
};
static PathStub harness_stub_camera_picture_path_parking;
struct QueueStub {
  int max_runs = 20;
  int num_queued = 0;
  bool running = false;
  int rejects = 0;
  bool is_running() { return running; }
  void execute(std::string, std::string, std::string, std::string,
               int, bool, int, int) {
    if (running || num_queued > 0) {
      if (num_queued + 1 >= max_runs) { rejects++; return; }
      num_queued++;
      return;
    }
    running = true;
  }
};
static QueueStub harness_stub_camera_alert;
static std::vector<std::string> harness_stub_camera_alert_source_entities{
    "camera.example_parking"};
static std::vector<std::function<bool()>>
    harness_stub_camera_alert_enabled_callbacks{[]() { return true; }};
static std::vector<std::function<uint32_t()>>
    harness_stub_camera_source_last_auto_callbacks{
        []() { return (uint32_t) 0; }};
static std::vector<std::function<void()>>
    harness_stub_camera_source_cooldown_callbacks;
static std::vector<std::function<int32_t()>>
    harness_stub_camera_source_cooldown_ms_callbacks{
        []() { return 60000; }};
"""
        guard = guards['camera_source_request_parking']
        submit = submits['camera_source_request_parking']
        snippets = (
            f'bool guard(bool override_request) {{\n{guard}\n}}',
            f'void submit(bool override_request, int trigger_code) {{\n{submit}\n}}',
        )
        main = """\
// Full queue: wrapper must reject and leave no pending marker behind.
harness_stub_camera_alert.running = true;
harness_stub_camera_alert.num_queued = 19;
harness_stub_camera_alert_outstanding = 19;
guard(false);
submit(false, 1);
harness_stub_camera_alert.execute("x", "x", "x", "x", 1, false, 0, 20000);
std::printf("%d%zu%d ", harness_stub_camera_alert.rejects,
            harness_stub_camera_pending_auto_sources.size(),
            harness_stub_camera_alert_outstanding);
// Between-runs gap: action finished while native queued entries remain.
harness_stub_camera_alert.running = false;
submit(false, 2);
harness_stub_camera_alert.execute("x", "x", "x", "x", 2, false, 0, 20000);
std::printf("%d%d%zu\\n", harness_stub_camera_alert.rejects,
            harness_stub_camera_alert_outstanding,
            harness_stub_camera_pending_auto_sources.size());
return 0;
"""
        result = run_snippets(*snippets, prelude=prelude, main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '1019 2190')


class AvailabilityLifecycleTest(unittest.TestCase):
    """R2/R3: transport counting is independent of heartbeat confirmation."""

    def _hooks(self):
        config = h.expand_fixture(HEARTBEAT)
        api = config['api']
        steps = api['on_client_connected']['then']
        disconnected = api['on_client_disconnected']['then'][0]['lambda']
        recovered = next(
            step['lambda'] for step in script(config, 'ha_source_recovered')['then']
            if 'lambda' in step)
        timeout = nested_lambda(
            script(config, 'ha_heartbeat_timeout'),
            'id(ha_heartbeat_lapsed) = true;')
        if timeout is None:
            raise AssertionError('heartbeat timeout action not found')
        try:
            confirm = h.find_lambda(
                config, marker='heartbeat is the only confirmation')
        except h.HarnessError:
            confirm = ''
        if len(steps) == 1 and isinstance(steps[0], dict) and 'if' in steps[0]:
            condition = steps[0]['if']['condition']['lambda']
            registration = next(
                step['lambda'] for step in steps[0]['if']['then']
                if 'lambda' in step)
            connect_actions = f"""\
bool qualified(std::string client_info, std::string client_address) {{
{condition}
}}
void register_client(std::string client_info, std::string client_address) {{
{registration}
}}
void on_connect(std::string client_info, std::string client_address) {{
  if (!qualified(client_info, client_address)) return;
  register_client(client_info, client_address);
  recover();
}}
"""
        else:
            # Keep the previous layout's registration return inside its own
            # function: in ESPHome it returns from the lambda, not the YAML action.
            connected = next(step['lambda'] for step in steps
                             if 'lambda' in step)
            connect_actions = f"""\
void register_client(std::string client_info, std::string client_address) {{
{connected}
}}
void on_connect(std::string client_info, std::string client_address) {{
  register_client(client_info, client_address);
  recover();
}}
"""
        return (connect_actions, disconnected, recovered, timeout, confirm,
                global_value(config, 'ha_value_current'))

    def test_logger_login_cannot_restore_a_heartbeat_lapse(self):
        (connect_actions, disconnected, recovered, timeout, confirm,
         value_current) = self._hooks()
        prelude = f"""\
#define id(name) harness_stub_##name
static bool harness_stub_ha_source_connected = true;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_heartbeat_lapsed = false;
static bool harness_stub_ha_source_gap_pending = false;
static bool harness_stub_ha_heartbeat_enabled = true;
static bool harness_stub_ha_availability_changed = false;
static std::vector<std::string> harness_stub_ha_qualified_clients;
static int harness_stub_lost = 0;
static int harness_stub_recovered = 0;
static int harness_stub_refreshes = 0;
void recover();
static std::function<bool(int, float)> harness_stub_ha_value_current =
    {value_current};
static std::function<bool(const std::string &, const std::string &)>
    harness_stub_ha_client_qualified =
        [](const std::string &info, const std::string &) {{
          return info.compare(0, 14, "Home Assistant") == 0; }};
static std::vector<std::function<void()>>
    harness_stub_ha_source_lost_callbacks{{[]() {{ harness_stub_lost++; }}}};
static std::vector<std::function<void()>>
    harness_stub_ha_source_recovered_callbacks{{
        []() {{ harness_stub_recovered++; }}}};
struct RefreshStub {{ void execute(bool) {{ harness_stub_refreshes++; }} }};
static RefreshStub harness_stub_ha_availability_refresh;
void recover() {{
{recovered}
}}
void confirm() {{
{confirm}
}}
void timeout(std::string client_info, std::string client_address) {{
{timeout}
}}
{connect_actions}
void on_disconnect(std::string client_info, std::string client_address) {{
{disconnected}
}}
"""
        main = """\
const std::string ha = "Home Assistant 2026.11.0";
const std::string logger = "ESPHome Device Builder";
const std::string address = "127.0.0.1";
on_connect(ha, address);
timeout(ha, address);
std::printf("%d%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_heartbeat_lapsed ? 1 : 0, harness_stub_lost);
on_connect(logger, address);
on_disconnect(logger, address);
on_connect(logger, address);
std::printf("%d%zu ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_qualified_clients.size());
confirm();
recover();
std::printf("%d%d%d ", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_heartbeat_lapsed ? 1 : 0, harness_stub_recovered);
timeout(ha, address);
std::printf("%d%d%d\\n", harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_heartbeat_lapsed ? 1 : 0, harness_stub_lost);
return 0;
"""
        result = h.run_lambda(
            '// actions live in the prelude', includes=INCLUDES,
            prelude=prelude, signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        observed = result.stdout.strip().split()
        self.assertEqual(observed[1], '01',
                         'logger login must not restore HA availability')
        self.assertEqual(result.stdout.strip(), '011 01 101 012')

    def test_overlapping_qualified_connections_are_counted(self):
        hooks = self._hooks()
        connect_actions, disconnected, recovered = hooks[:3]
        prelude = f"""\
#define id(name) harness_stub_##name
static bool harness_stub_ha_source_connected = true;
static int harness_stub_ha_source_generation = 4;
static bool harness_stub_ha_heartbeat_lapsed = false;
static bool harness_stub_ha_source_gap_pending = false;
static bool harness_stub_ha_heartbeat_enabled = false;
static bool harness_stub_ha_availability_changed = false;
static std::vector<std::string> harness_stub_ha_qualified_clients;
static int harness_stub_lost = 0;
static std::function<bool(int, float)> harness_stub_ha_value_current =
    {hooks[-1]};
static std::function<bool(const std::string &, const std::string &)>
    harness_stub_ha_client_qualified =
        [](const std::string &info, const std::string &) {{
          return info.compare(0, 14, "Home Assistant") == 0; }};
static std::vector<std::function<void()>>
    harness_stub_ha_source_lost_callbacks{{[]() {{ harness_stub_lost++; }}}};
static std::vector<std::function<void()>>
    harness_stub_ha_source_recovered_callbacks;
struct RefreshStub {{ void execute(bool) {{}} }};
static RefreshStub harness_stub_ha_availability_refresh;
void recover();
void recover() {{
{recovered}
}}
{connect_actions}
void on_disconnect(std::string client_info, std::string client_address) {{
{disconnected}
}}
"""
        main = """\
const std::string ha = "Home Assistant 2026.11.0";
const std::string address = "127.0.0.1";
on_connect(ha, address);
on_connect(ha, address);
std::printf("%zu ", harness_stub_ha_qualified_clients.size());
on_disconnect(ha, address);
std::printf("%zu%d%d ", harness_stub_ha_qualified_clients.size(),
            harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
on_disconnect(ha, address);
std::printf("%zu%d%d ", harness_stub_ha_qualified_clients.size(),
            harness_stub_ha_source_connected ? 1 : 0,
            harness_stub_ha_source_generation);
on_disconnect("ESPHome Device Builder", address);
std::printf("%d ", harness_stub_ha_source_generation);
on_connect(ha, address);
std::printf("%d\\n", harness_stub_ha_source_connected ? 1 : 0);
return 0;
"""
        result = h.run_lambda(
            '// actions live in the prelude', includes=INCLUDES,
            prelude=prelude, signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '2 114 005 5 1')


class CameraRecoveryTest(unittest.TestCase):
    """R4: genuine availability recovery reconciles an already-active alert."""

    def test_active_uncapped_alert_survives_heartbeat_recovery(self):
        config = h.expand_fixture(MULTI_CAMERA)
        boot = h.find_lambda(
            config, marker='id(camera_alert_status).publish_state("Idle")')
        lost = callback_body(boot, 'Register HA source-loss cleanup')
        try:
            recovered = callback_body(boot, 'Source recovery can only reconcile')
        except ValueError:
            recovered = ''  # baseline had no recovery callback at all
        prelude = f"""\
#define id(name) harness_stub_##name
static uint32_t harness_millis = 1000;
static uint32_t millis() {{ return harness_millis; }}
static bool harness_stub_camera_alert_active = true;
static bool harness_stub_camera_alert_is_override = false;
static int harness_stub_camera_active_max_hold_ms = 0;
static std::string harness_stub_camera_active_entity = "camera.example_driveway";
static int harness_stub_camera_active_detection_mask = 1;
static bool harness_stub_camera_detection_clear_ready = false;
static int harness_stub_healthy_mask = 1;
static std::function<int(const std::string &)>
    harness_stub_camera_healthy_detector_mask =
        [](const std::string &) {{ return harness_stub_healthy_mask; }};
struct TimerStub {{
  int started = 0;
  int stopped = 0;
  void execute() {{ started++; }}
  void stop() {{ stopped++; }}
}};
static TimerStub harness_stub_camera_clear_timer;
void source_lost() {{
{lost}
}}
void source_recovered() {{
{recovered}
}}
"""
        main = """\
source_lost();
std::printf("%d%d ", harness_stub_camera_active_detection_mask,
            harness_stub_camera_clear_timer.started);
source_recovered();
std::printf("%d%d%d ", harness_stub_camera_active_detection_mask,
            harness_stub_camera_clear_timer.stopped,
            harness_stub_camera_detection_clear_ready ? 1 : 0);
harness_stub_healthy_mask = 0;
source_lost();
source_recovered();
std::printf("%d%d ", harness_stub_camera_active_detection_mask,
            harness_stub_camera_clear_timer.started);
harness_stub_camera_alert_active = false;
harness_stub_healthy_mask = 1;
harness_stub_camera_active_detection_mask = 0;
source_recovered();
std::printf("%d\\n", harness_stub_camera_active_detection_mask);
return 0;
"""
        result = h.run_lambda(
            '// callbacks live in the prelude', includes=INCLUDES,
            prelude=prelude, signature='void harness_body()', main_body=main)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), '01 110 02 0')


if __name__ == '__main__':
    unittest.main()
