# Host-side C++ behavior harness

Compiles and runs **real** C++ lambda bodies taken from this project's expanded
ESPHome YAML, on the host, without reimplementing any behavior in Python.

## Files

- `cpp_harness.py` — reusable harness.
- `fixtures/trivial-lambda.yaml` — synthetic fixture (not a device config).
- `test_cpp_harness.py` — stdlib `unittest` self-test.
- `test_five_fixes.py` — executable regressions for the five reliability fixes.
- `test_review_fixes.py` — executable regressions for reviewer follow-ups.
- `test_second_review.py` — executable regressions for the second review pass.

## Run

```bash
python3 -m unittest discover -s tests/behavior -p 'test_*.py' -v
```

Requires `python3`, PyYAML, Jinja2 (already project dependencies) and `g++`
with C++17 support. Generated `.cpp` files and binaries live in `/tmp/opencode`
(or the platform temp dir); nothing is left in the repository. The
duration-wrap test briefly creates and removes a synthetic fixture under
`tests/`.

## How it works

1. `expand_fixture(path, overrides=None)` expands a YAML fixture with the
   project's own `scripts/check_project.py::expand_file` resolver — the same
   one used by the offline structural checks. The resolver is imported and
   reused, not copied.
2. `find_lambda(config, script_id=..., step_index=...)` walks
   `script -> then[step] -> lambda` and returns the exact string. A `marker=...`
   form finds the first matching string anywhere in the tree via
   `check_project.all_strings`.
3. `build_source(body, ...)` inserts that string **verbatim** as the body of a
   C++ function, with minimal host stubs for `millis()`, `ESP_LOGI/W/D`, and
   `id(name)` (`id(x)` -> a stub global `harness_stub_x`). Includes, prelude,
   function signature and `main` are all per-test arguments.
4. `compile_and_run(source)` compiles with `g++ -std=c++17` in a temp dir and
   returns `RunResult(stdout, stderr, returncode)`. A missing `g++` or a
   compile error raises `HarnessError` with a clear message.

`run_lambda(body, **build_kwargs)` is the one-call convenience wrapper.

## Writing a test for a real lambda

```python
config = h.expand_fixture('tests/some-fixture.yaml')
body = h.find_lambda(config, script_id='display_rotation', step_index=0)
result = h.run_lambda(
    body,
    prelude=h.DEFAULT_PRELUDE + '\nint harness_stub_some_id = 7;',
    signature='void harness_body()',
    main_body='harness_body(); return 0;',
)
```

Add whatever globals/types the specific lambda needs to `prelude`; the defaults
are intentionally small. All fixtures here are **synthetic** with placeholder
values only.

## Limitations

- Host stubs are **not** the ESPHome runtime. `millis()` is a plain counter,
  `id()` is a plain global, and logging macros do nothing. They prove C++
  control flow and arithmetic, not display/HAL behavior, timing, or memory.
- Only the lambda body is compiled — ESPHome-generated wrappers and types are
  absent, so a lambda that compiles here is not proof it compiles in ESPHome.
- Marker-based lookup returns the first matching string; prefer the
  `script_id`/`step_index` path when the config has several similar lambdas.
- This harness does not replace `esphome config`, `esphome compile`, the
  offline structural checks, or physical-device validation.
