#!/usr/bin/env python3
"""Offline structural tests. NOT a substitute for `esphome config/compile`.

Requires PyYAML and Jinja2, already dependencies of the ESPHome build image.
The small resolver models only the package/include/substitution features used
by this project. It neither contacts Home Assistant nor downloads anything.
"""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import re
import subprocess
from typing import Any
import yaml
from jinja2 import Environment, StrictUndefined

ROOT=Path(__file__).resolve().parents[1]
class Tagged:
    def __init__(self, tag: str, value: Any): self.tag,self.value=tag,value
    def __deepcopy__(self,memo): return Tagged(self.tag,deepcopy(self.value,memo))
class Loader(yaml.SafeLoader): pass

def construct_mapping(loader,node,deep=False):
    result={}
    for kn,vn in node.value:
        key=loader.construct_object(kn,deep=deep)
        if key in result: raise ValueError(f'Duplicate YAML key: {key}')
        result[key]=loader.construct_object(vn,deep=deep)
    return result
Loader.add_constructor('tag:yaml.org,2002:map',construct_mapping)
for tag in ('!lambda','!secret','!include','!extend'):
    def tagged(loader,node,tag=tag):
        value=(loader.construct_mapping(node,deep=True) if isinstance(node,yaml.MappingNode)
               else loader.construct_scalar(node))
        return Tagged(tag,value)
    Loader.add_constructor(tag,tagged)

def load(path): return yaml.load(Path(path).read_text(encoding='utf-8'),Loader=Loader)

def include_parts(item,here):
    assert isinstance(item,Tagged) and item.tag=='!include'
    spec=item.value
    if isinstance(spec,str): spec={'file':spec}
    target=(here/str(spec['file'])).resolve()
    if not target.is_file(): raise AssertionError(f'Missing include: {target}')
    return target,spec.get('vars',{})

EXPR=re.compile(r'\$\{([^{}]+)\}')
FULL_EXPR=re.compile(r'^\$\{(.*)\}$', re.S)
JINJA=Environment(undefined=StrictUndefined)

def merge(a,b):
    if isinstance(a,dict) and isinstance(b,dict):
        out=deepcopy(a)
        for k,v in b.items(): out[k]=merge(out[k],v) if k in out else deepcopy(v)
        return out
    if isinstance(a,list) and isinstance(b,list):
        out=deepcopy(a)
        for item in b:
            if isinstance(item,dict) and 'id' in item:
                for i,old in enumerate(out):
                    if isinstance(old,dict) and old.get('id')==item['id']:
                        out[i]=merge(old,item); break
                else: out.append(deepcopy(item))
            else: out.append(deepcopy(item))
        return out
    return deepcopy(b)

def scalar_defaults(path):
    raw=load(path); env={}
    for p in raw.get('packages',{}).values():
        if isinstance(p,Tagged) and p.tag=='!include':
            spec=p.value
            include_file=spec if isinstance(spec,str) else spec.get('file','')
            # Dynamic include filenames depend on the package instance's vars,
            # which are not available during this preliminary defaults walk.
            # They are resolved later by expand() with the correct context.
            if isinstance(include_file,str) and '${' in include_file:
                continue
            dest,_=include_parts(p,Path(path).parent)
            env.update(scalar_defaults(dest))
    env.update({k:v for k,v in raw.get('substitutions',{}).items() if not isinstance(v,Tagged)})
    return env

def render(value,env,here):
    if isinstance(value,Tagged):
        if value.tag=='!include':
            dest,params=include_parts(value,here)
            args=render(params,env,here)
            return render(load(dest),{**env,**args},dest.parent)
        # This project only extends the existing main_display dictionary.
        if value.tag=='!extend': return render(value.value,env,here)
        if value.tag=='!lambda': return render(value.value,env,here)
        if value.tag=='!secret': return f'!secret {value.value}'
    if isinstance(value,dict): return {k:render(v,env,here) for k,v in value.items()}
    if isinstance(value,list): return [render(v,env,here) for v in value]
    if not isinstance(value,str): return value
    def evaluate(expr): return JINJA.compile_expression(expr.strip(),undefined_to_none=False)(**env)
    full=EXPR.fullmatch(value)
    if full:
        result=evaluate(full.group(1))
        return deepcopy(result)
    def repl(m):
        result=evaluate(m.group(1))
        if isinstance(result,bool): return 'true' if result else 'false'
        return str(result)
    return EXPR.sub(repl,value)

def expand_file(path,overrides=None):
    path=Path(path).resolve()
    env=scalar_defaults(path)
    env.update(overrides or {})
    # Resolve ordinary substitution references before evaluating package templates.
    for _ in range(8):
        changed=False
        for k,v in list(env.items()):
            if isinstance(v,str) and '${' in v:
                result=render(v,env,path.parent)
                if result!=v: changed=True; env[k]=result
        if not changed: break
    def expand(path,env):
        raw=load(path); env=dict(env)
        for k,v in raw.get('substitutions',{}).items():
            if isinstance(v,Tagged): env[k]=render(v,env,path.parent)
        assembled={}
        for package in raw.get('packages',{}).values():
            if isinstance(package,Tagged):
                # ESPHome supports substitution expressions in !include
                # filenames. Resolve that filename in the package instance's
                # current vars before locating the selected file.
                resolved_package=package
                if package.tag=='!include':
                    spec=deepcopy(package.value)
                    if isinstance(spec,str):
                        spec=render(spec,env,path.parent)
                    else:
                        spec['file']=render(spec['file'],env,path.parent)
                    resolved_package=Tagged('!include',spec)
                dest,params=include_parts(resolved_package,path.parent)
                incoming=expand(dest,{**env,**render(params,env,path.parent)})
            else:
                resolved=render(package,env,path.parent)
                # Conditional package expressions may evaluate to an !include
                # template. Model ESPHome by expanding that returned include.
                if isinstance(resolved,Tagged) and resolved.tag=='!include':
                    dest,params=include_parts(resolved,path.parent)
                    incoming=expand(dest,{**env,**render(params,env,path.parent)})
                else:
                    incoming=resolved
            if not isinstance(incoming,dict): raise AssertionError(f'Package is not a mapping in {path}')
            assembled=merge(assembled,incoming)
        local={k:v for k,v in raw.items() if k not in ('packages','substitutions')}
        return merge(assembled,render(local,env,path.parent))
    return expand(path,env),env

def definition_ids(config):
    ids=[]
    for key in ('globals','script','display','font','color','output','switch','sensor',
                'text_sensor','binary_sensor','button','time','image','graph'):
        for item in config.get(key,[]):
            if isinstance(item,dict) and 'id' in item: ids.append(item['id'])
            if key=='display':
                ids.extend(p['id'] for p in item.get('pages',[]))
    for key in ('http_request',):
        if 'id' in config.get(key,{}): ids.append(config[key]['id'])
    return ids

def all_strings(obj):
    if isinstance(obj,str): yield obj
    elif isinstance(obj,dict):
        for v in obj.values(): yield from all_strings(v)
    elif isinstance(obj,list):
        for v in obj: yield from all_strings(v)

def test_configs():
    # Real ESPHome resolves package definitions in reverse declaration order
    # and requires explicit !extend for the contributed display fragments.
    # These assertions catch the two integration errors found by initial CI.
    for profile in ('esp32-c3', 'esp32-c6', 'esp32-s3-quad-psram'):
        packages = load(ROOT/'profiles'/f'{profile}.yaml')['packages']
        assert list(packages)[-1] == 'defaults', 'Shared defaults must resolve first'
    for fragment in ('clock-page', 'camera-alerts', 'page-numeric', 'page-battery', 'page-camera'):
        display_id = load(ROOT/'packages'/f'{fragment}.yaml')['display'][0]['id']
        assert isinstance(display_id, Tagged) and display_id.tag == '!extend'
        assert display_id.value == 'main_display'
    print('PASS package order and explicit display extensions')

    # Renderer-performance invariants: no runtime trig on normal metric/clock
    # pages, no forced once-per-minute redraw, and hardware-specific outline cost.
    metric_raw=(ROOT/'packages'/'page-numeric.yaml').read_text(encoding='utf-8')
    battery_raw=(ROOT/'packages'/'page-battery.yaml').read_text(encoding='utf-8')
    clock_raw=(ROOT/'packages'/'clock-page.yaml').read_text(encoding='utf-8')
    core_raw=load(ROOT/'packages'/'core.yaml')
    assert 'cosf(' not in metric_raw and 'sinf(' not in metric_raw
    assert 'cosf(' not in battery_raw and 'sinf(' not in battery_raw
    assert 'cosf(' not in clock_raw and 'sinf(' not in clock_raw
    assert r'\\${' not in clock_raw, 'Escaped ESPHome substitution found in clock renderer'
    assert "clock_face_style.encode('utf-8')" in clock_raw
    for page_raw in (metric_raw, battery_raw):
        assert 'MAX_VISIBLE_DOTS = 9' in page_raw
        assert 'more_before' in page_raw and 'more_after' in page_raw
        assert 'it.line(' in page_raw
        assert 'duplicate PSRAM framebuffer writes' in page_raw
        assert 'draw_arc_dot' in page_raw
        assert 'it.horizontal_line(x + inset, y + row, span, color)' in page_raw
        # The optimized rounded box must not regress to overlapping full
        # rectangles plus four filled-circle corners.
        assert 'it.filled_rectangle(x + radius, y, width - 2 * radius, height, color)' not in page_raw
    time_cfg=core_raw['time'][0]
    assert time_cfg['platform'] == 'homeassistant'
    assert time_cfg['id'] == 'ha_time'
    assert 'on_time' not in time_cfg
    assert 'sntp_time' not in (ROOT/'packages'/'core.yaml').read_text(encoding='utf-8')
    assert 'sntp_time' not in metric_raw
    assert 'sntp_time' not in battery_raw
    assert 'sntp_time' not in clock_raw
    c3_hw=load(ROOT/'hardware'/'esp32-c3-gc9a01.yaml')['substitutions']
    c6_raw=load(ROOT/'hardware'/'esp32-c6-4mb-gc9a01.yaml')
    c6_hw=c6_raw['substitutions']
    s3_hw=load(ROOT/'hardware'/'esp32-s3-quad-psram-gc9a01.yaml')['substitutions']
    assert str(c3_hw['battery_outline_quality']) == '1'
    assert str(c6_hw['battery_outline_quality']) == '1'
    assert str(s3_hw['battery_outline_quality']) == '2'
    assert c3_hw['display_buffer_size'] == '50%'
    assert c6_hw['display_buffer_size'] == '50%'
    assert s3_hw['display_buffer_size'] == '100%'
    assert c6_raw['esp32']['variant'] == 'esp32c6'
    assert c6_raw['esp32']['flash_size'] == '4MB'
    assert 'psram' not in c6_raw
    theme_raw=(ROOT/'packages'/'theme.yaml').read_text(encoding='utf-8')
    assert 'id: battery_outline_font' in theme_raw
    assert 'weight: bold' in theme_raw
    assert 'glyphs: "0123456789%-"' in theme_raw
    assert 'battery_outline_font' in battery_raw
    assert 'id(number_font)' in battery_raw
    assert 'temp_font' not in battery_raw
    assert 'DIAGONAL_OFFSETS' not in battery_raw
    assert 'eight separate' in battery_raw
    assert 'start_clipping(display::Rect(field_x, field_y, field_w, field_h))' in clock_raw
    assert 'Only erase the ring pixels crossing the text field' in clock_raw
    print('PASS scanline renderer optimizations and S3 two-render battery keyline')
    print('PASS original clock clears only ring crossings behind large digits')
    print('PASS renderer performance invariants and hardware quality split')

    # Clock-style regression coverage. The package must default to the original
    # face, and every documented private override must resolve into the rendered
    # lambda rather than remaining escaped or being replaced by the package default.
    supported_clock_styles = (
        'original',
        'classic_analog',
        'modern_dashboard',
        'fitness_ring',
        'clean_arc',
        'minimalist',
        'weather_station',
    )
    defaults = load(ROOT/'packages'/'defaults.yaml')['substitutions']
    assert defaults['clock_face_style'] == 'original'
    assert defaults['backlight_restore_mode'] == 'ALWAYS_ON'
    assert str(defaults['display_profile_warn_ms']) == '50'

    clock_source = (ROOT/'packages'/'clock-page.yaml').read_text(encoding='utf-8')
    def utf8_bytes_literal(value):
        return ('const unsigned char bytes[] = {' +
                ', '.join(str(byte) for byte in (*value.encode('utf-8'), 0)) + '}')
    for style in supported_clock_styles:
        if style != 'original':
            assert f'if (clock_style == "{style}")' in clock_source

        cfg, env = expand_file(
            ROOT/'tests'/'esp32-c3-one-metric.yaml',
            {'clock_face_style': style},
        )
        assert env['clock_face_style'] == style
        rendered_strings = list(all_strings(cfg))
        assert any(
            utf8_bytes_literal(style) in value
            for value in rendered_strings
        ), f'Clock style override did not render: {style}'
        assert not any('\\${clock_face_style}' in value for value in rendered_strings)
        assert not any('${clock_face_style}' in value for value in rendered_strings)

    default_cfg, default_env = expand_file(ROOT/'tests'/'esp32-c3-one-metric.yaml')
    assert default_env['clock_face_style'] == 'original'
    assert any(
        utf8_bytes_literal('original') in value
        for value in all_strings(default_cfg)
    )
    print('PASS all selectable clock styles, private overrides, and original default')
    weather_cfg, weather_env = expand_file(ROOT/'tests'/'esp32-c3-weather-clock.yaml')
    weather_ids = set(definition_ids(weather_cfg))
    assert weather_env['clock_face_style'] == 'weather_station'
    assert weather_env['clock_weather_entity'] == 'weather.example_home'
    for weather_id in (
        'clock_weather_condition_source',
        'clock_weather_temperature_unit_source',
        'clock_weather_temperature_source',
        'clock_weather_humidity_source',
        'clock_weather_condition_value',
        'clock_weather_temperature_unit_value',
        'clock_weather_temperature_value',
        'clock_weather_humidity_value',
    ):
        assert weather_id in weather_ids
    weather_numeric = [
        item for item in weather_cfg.get('sensor', [])
        if item.get('platform') == 'homeassistant'
    ]
    weather_text = [
        item for item in weather_cfg.get('text_sensor', [])
        if item.get('platform') == 'homeassistant'
    ]
    assert any(item.get('attribute') == 'temperature' for item in weather_numeric)
    assert any(item.get('attribute') == 'humidity' for item in weather_numeric)
    assert any(item.get('attribute') == 'temperature_unit' for item in weather_text)
    assert any(item.get('entity_id') == 'weather.example_home' and 'attribute' not in item
               for item in weather_text)
    print('PASS weather clock condition/temperature/humidity source wiring')
    heartbeat_source_raw=(ROOT/'packages'/'ha-heartbeat-source.yaml').read_text(encoding='utf-8')
    assert 'Arm the heartbeat timeout at boot' in heartbeat_source_raw
    assert 'id(ha_heartbeat_timeout).execute();' in heartbeat_source_raw
    assert 'trigger_on_initial_state: true' in heartbeat_source_raw
    # modern_dashboard's live complication subscribes too; faces without
    # weather must keep zero weather subscriptions.
    md_cfg, md_env = expand_file(ROOT/'tests'/'esp32-c3.yaml')
    assert md_env['clock_face_style'] == 'modern_dashboard'
    assert 'clock_weather_temperature_source' in set(definition_ids(md_cfg)), (
        'modern_dashboard must subscribe to the weather entity'
    )
    plain_cfg, _ = expand_file(ROOT/'tests'/'esp32-c3-one-metric.yaml')
    assert 'clock_weather_temperature_source' not in set(definition_ids(plain_cfg)), (
        'non-weather faces must not create weather subscriptions'
    )
    print('PASS modern_dashboard weather subscription; plain faces stay entity-free')
    # Committed preview renders must cover exactly the supported faces, so a
    # face can be added/renamed/retired only together with its preview image.
    # Git-tracked status is checked when available: a render present on disk
    # but ignored by .gitignore passes locally yet fails a fresh CI checkout.
    preview_dir = ROOT/'docs'/'media'/'clock-previews'
    tracked = None
    try:
        tracked = set(subprocess.run(
            ['git', 'ls-files', '--', 'docs/media/clock-previews'],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.splitlines())
    except Exception:
        pass  # not a git checkout; fall back to on-disk presence
    def preview_available(name):
        return (f'docs/media/clock-previews/{name}' in tracked
                if tracked is not None else (preview_dir/name).is_file())
    for style in supported_clock_styles:
        assert preview_available(f'{style}.png'), (
            f'docs/media/clock-previews/{style}.png missing (or untracked) for '
            'supported clock style; regenerate the host snapshot renders and '
            'ensure .gitignore does not exclude it'
        )
    print('PASS clock preview renders cover exactly the supported faces')
    # Host preview harnesses must keep expanding (catches substitution drift;
    # the files are fragments, so CI never compiles them).
    for style in supported_clock_styles:
        preview_cfg, preview_env = expand_file(
            ROOT/'tests'/'preview'/f'{style}.yaml')
        assert preview_env['clock_face_style'] == style
        preview_display = next(
            item for item in preview_cfg['display']
            if item.get('id') == 'main_display'
        )
        assert preview_display.get('platform') == 'snapshot'
        assert preview_display.get('dimensions', {}).get('width') == 240
        assert any(p.get('id') == 'page_clock'
                   for p in preview_display.get('pages', []))
    print('PASS host clock-preview fragments expand with snapshot display + page_clock')
    backlight_cfg, backlight_env = expand_file(
        ROOT/'tests'/'esp32-c3-one-metric.yaml',
        {'backlight_restore_mode': 'ALWAYS_OFF'},
    )
    assert backlight_env['backlight_restore_mode'] == 'ALWAYS_OFF'
    backlight_switch = next(
        item for item in backlight_cfg['switch']
        if item.get('id') == 'lcd_backlight_switch'
    )
    assert backlight_switch['restore_mode'] == 'ALWAYS_OFF'
    print('PASS configurable backlight restore mode with ALWAYS_ON default')

    profiles=('esp32-c3','esp32-c3-camera','esp32-c3-multi-camera',
              'esp32-c6','esp32-c6-camera',
              'esp32-s3-quad-psram','esp32-s3-quad-psram-camera',
              'esp32-c3-one-metric')
    for name in profiles:
        config,env=expand_file(ROOT/'tests'/f'{name}.yaml')
        if name == 'esp32-c3':
            assert env['clock_face_style'] == 'modern_dashboard'
            assert any(utf8_bytes_literal('modern_dashboard') in text
                       for text in all_strings(config))
        ids=definition_ids(config)
        assert len(ids)==len(set(ids)),f'Duplicate component IDs: {name}'
        strings=list(all_strings(config))
        assert not any('${' in s for s in strings),f'Unresolved substitution in {name}'
        references=set(re.findall(r'\bid\(([A-Za-z_][A-Za-z0-9_]*)\)','\n'.join(strings)))
        assert references<=set(ids),f'Missing IDs {references-set(ids)} in {name}'
        assert len(config['display'])==1
        imported=[s for s in config['sensor'] if s['platform']=='homeassistant']
        # Every profile imports its one page sensor; the modern_dashboard
        # profile additionally imports the weather temperature/humidity pair.
        weather_faces=('modern_dashboard','weather_station')
        expected_imported=3 if env['clock_face_style'] in weather_faces else 1
        assert len(imported)==expected_imported, (
            f'{name}: expected {expected_imported} imported HA sensors, got {len(imported)}'
        )
        assert len(config.get('graph',[]))==0
        camera=('camera' in name)
        assert ('image' in config)==camera
        assert ('http_request' in config)==camera
        assert ('camera_alert' in ids)==camera
        if camera:
            image_ids=[x.get('id') for x in config.get('image',[]) if isinstance(x,dict)]
            assert image_ids.count('camera_snapshot')==1
            assert image_ids.count('camera_snapshot_next')==1
            assert 'camera_refresh_loop' in ids
        assert ('psram' in config)==('s3' in name)
        assert [f['size'] for f in config['font'][:6]]==[44,84,64,36,92,92]
        assert 'rotation_pages' in ids and 'rotation_orders' in ids
        assert 'rotation_labels' in ids
        assert 'profiled_display_update' in ids
        print(f'PASS {name}: includes/substitutions/IDs/features')

    # Public examples are the documented install path and must always match
    # current template interfaces. Each example has a local synthetic mirror
    # fixture that CI compiles, and this check fails if the example's
    # files/vars ever drift from its mirror.
    example_mirrors = (
        ('examples/device.example.yaml',
         'tests/esp32-c3-example.yaml'),
        ('examples/multi-camera.example.yaml',
         'tests/esp32-c3-example-multi-camera.yaml'),
        ('examples/template-pages.example.yaml',
         'tests/esp32-s3-example-template-pages.yaml'),
    )

    def example_entries(path):
        raw = load(ROOT/path)
        entries = []
        for item in raw['packages']['round_minion']['files']:
            if isinstance(item, str):
                entries.append((item, {}))
            else:
                entries.append((item['path'],
                                {k: str(v) for k, v in item.get('vars', {}).items()}))
        return raw, entries

    def mirror_entries(path):
        raw = load(ROOT/path)
        entries = []
        for package in raw['packages'].values():
            assert isinstance(package, Tagged) and package.tag == '!include'
            spec = package.value
            if isinstance(spec, str):
                spec = {'file': spec}
            target = spec['file']
            if target.startswith('../profiles/'):
                entries.insert(0, (target[len('../'):], {}))
                continue
            assert target.startswith('../packages/'), \
                f'Unexpected mirror package path in {path}: {target}'
            entries.append((target[len('../'):],
                            {k: str(v) for k, v in spec.get('vars', {}).items()}))
        return raw, entries

    for example_path, mirror_path in example_mirrors:
        example_raw, example_files = example_entries(example_path)
        mirror_raw, mirror_files = mirror_entries(mirror_path)
        assert example_files == mirror_files, (
            f'{example_path} files/vars no longer match mirror {mirror_path}. '
            'Update the mirror fixture so CI keeps validating the public example.'
        )
        example_subs = {k: str(v) for k, v in example_raw.get('substitutions', {}).items()}
        mirror_subs = {k: str(v) for k, v in mirror_raw.get('substitutions', {}).items()}
        assert set(mirror_subs) == set(example_subs), (
            f'{mirror_path} substitutions {sorted(mirror_subs)} diverged from '
            f'{example_path} {sorted(example_subs)}'
        )
        for key, value in example_subs.items():
            if key in ('device_name', 'friendly_name'):
                continue
            assert mirror_subs[key] == value, (
                f'{mirror_path} substitution {key} no longer matches '
                f'{example_path}: {mirror_subs[key]!r} != {value!r}'
            )
        # Expand each mirror so interface drift (renamed/retired vars,
        # dangling id() references) fails here as well as in esphome config.
        config, _ = expand_file(ROOT/mirror_path)
        mirror_ids = definition_ids(config)
        assert len(mirror_ids) == len(set(mirror_ids)), \
            f'Duplicate component IDs mirroring {example_path}'
        mirror_strings = list(all_strings(config))
        assert not any('${' in s for s in mirror_strings), \
            f'Unresolved substitution mirroring {example_path}'
        mirror_refs = set(re.findall(
            r'\bid\(([A-Za-z_][A-Za-z0-9_]*)\)', '\n'.join(mirror_strings)))
        assert mirror_refs <= set(mirror_ids), (
            f'Missing IDs {sorted(mirror_refs - set(mirror_ids))} '
            f'mirroring {example_path}'
        )
    print('PASS public examples mirror fixtures track current template interfaces')

    # Reusable-camera regression: six instances exceed the former four-source design.
    # Driveway = person OR vehicle; parking = vehicle only; garage = manual only.
    multi,_=expand_file(ROOT/'tests/esp32-c3-multi-camera.yaml')
    multi_ids=set(definition_ids(multi))
    for source in ('driveway','parking','backyard','garage','side','street'):
        assert f'camera_picture_path_{source}' in multi_ids
        assert f'show_camera_snapshot_{source}' in multi_ids
        assert f'camera_source_request_{source}' in multi_ids
        assert f'camera_last_auto_{source}' in multi_ids
        assert f'camera_alerts_enabled_{source}' in multi_ids
    assert 'camera_detector_driveway_1' in multi_ids
    assert 'camera_detector_driveway_2' in multi_ids
    assert 'camera_detector_parking_2' in multi_ids
    assert 'camera_detector_parking_1' not in multi_ids
    assert 'camera_detector_backyard_1' in multi_ids
    assert 'camera_detector_backyard_2' not in multi_ids
    assert 'camera_detector_garage_1' not in multi_ids
    assert 'camera_detector_garage_2' not in multi_ids
    assert 'camera_detector_state_callbacks' in multi_ids
    assert len([x for x in multi_ids if x.startswith('camera_picture_path_')]) == 6

    multi_strings=list(all_strings(multi))
    multi_switches={s.get('id'): s for s in multi.get('switch',[]) if isinstance(s,dict)}
    assert multi_switches['camera_alerts_enabled_driveway']['name']=='Camera Alert · DRIVEWAY'
    assert any('static_cast<int32_t>(45000)' in text for text in multi_strings)
    assert any('static_cast<int32_t>(30000)' in text for text in multi_strings)
    assert any('static_cast<int32_t>(0)' in text for text in multi_strings)
    print('PASS six reusable camera instances and independent detector routing')
    print('PASS global camera max hold plus per-source override and unlimited override')

    camera_alert_raw=(ROOT/'packages'/'camera-alerts.yaml').read_text(encoding='utf-8')
    assert "camera_refresh_interval_ms: '0'" in camera_alert_raw
    assert 'camera_snapshot_next' in camera_alert_raw
    assert 'Camera refresh timed out; keeping last good frame' in camera_alert_raw
    assert 'id(display_suspend_callbacks).push_back' in camera_alert_raw
    assert 'Suspended: display off' in camera_alert_raw
    assert '!id(lcd_backlight_switch).state' in camera_alert_raw
    assert "camera_min_hold_ms: '7000'" in camera_alert_raw
    assert "camera_clear_delay_ms: '2000'" in camera_alert_raw
    assert "camera_max_hold_ms: '30000'" in camera_alert_raw
    assert 'max_hold_ms: int' in camera_alert_raw
    assert 'Maximum alert hold reached' in camera_alert_raw
    assert 'id: camera_clear_timer' in camera_alert_raw
    assert 'id: camera_detection_state' in camera_alert_raw
    assert 'camera_detection_clear_ready' in camera_alert_raw
    assert 'id(camera_active_detection_mask)' in camera_alert_raw
    print('PASS optional ping-pong camera refresh defaults off and preserves last good frame')
    print('PASS automatic camera alerts follow detector state with minimum hold and clear delay')
    print('PASS camera alerts stop and release resources when the display switch is off')

    assert 'last_camera_alert' in multi_ids
    last_alert=next(x for x in multi['text_sensor'] if x.get('id')=='last_camera_alert')
    assert last_alert['name']=='Last Camera Alert'
    assert next(x for x in multi['text_sensor'] if x.get('id')=='camera_alert_status')['internal'] is True
    print('PASS Last Camera Alert diagnostic and internal engine status')

    template_cfg,_=expand_file(ROOT/'tests/esp32-s3-template-pages.yaml')
    template_ids=set(definition_ids(template_cfg))
    imported=[s for s in template_cfg['sensor'] if s['platform']=='homeassistant']
    assert len(imported)==11
    assert len(template_cfg.get('graph',[]))==0
    for i in range(1,11):
        assert f'rotation_page_numeric_{i}' in template_ids
        assert f'rotation_sensor_numeric_{i}' in template_ids
        assert f'rotation_page_enabled_numeric_{i}' in template_ids
    assert 'rotation_page_battery_main' in template_ids
    assert 'rotation_page_enabled_battery_main' in template_ids
    assert 'rotation_battery_sensor_battery_main' in template_ids
    assert 'rotation_page_camera_front' in template_ids
    assert 'rotation_page_enabled_camera_front' in template_ids
    assert 'rotation_camera_picture_camera_front' in template_ids
    assert 'rotation_camera_image_camera_front' in template_ids
    template_switches={s.get('id'): s for s in template_cfg.get('switch',[]) if isinstance(s,dict)}
    assert template_switches['rotation_page_enabled_numeric_10']['restore_mode']=='RESTORE_DEFAULT_OFF'
    assert template_switches['rotation_page_enabled_numeric_10']['name']=='Screen · Metric 10'
    assert template_switches['rotation_page_enabled_battery_main']['name']=='Screen · Battery'
    assert template_switches['rotation_page_enabled_camera_front']['name']=='Screen · FRONT'
    template_strings='\n'.join(all_strings(template_cfg))
    assert 'id(number_font_compact)->measure' in template_strings
    assert 'id(number_font_compact)->get_capheight()' in template_strings
    camera_page_raw=(ROOT/'packages'/'page-camera.yaml').read_text(encoding='utf-8')
    assert 'MAX_VISIBLE_DOTS' not in camera_page_raw
    assert camera_page_raw.count('id(lcd_backlight_switch).state') >= 3
    print('PASS 10 numeric + battery + camera rotation template stress fixture')
    print('PASS sliding nine-dot indicator with overflow chevrons; camera page stays clean')

    home_fixture_raw=(ROOT/'tests'/'esp32-s3-home-migration.yaml').read_text(encoding='utf-8')
    assert 'sntp_time' not in home_fixture_raw
    assert '!extend ha_time' in home_fixture_raw
    assert 'id(ha_time).now()' in home_fixture_raw

    home_cfg,_=expand_file(ROOT/'tests/esp32-s3-home-migration.yaml')
    home_ids=set(definition_ids(home_cfg))
    home_imported=[s for s in home_cfg['sensor'] if s['platform']=='homeassistant']
    assert len(home_imported)==5
    for page in ('gazebo','shed','kitchen','master','bunk'):
        assert f'rotation_page_{page}' in home_ids
    for source in ('front','garage','driveway','camper'):
        assert f'camera_alerts_enabled_{source}' in home_ids
    print('PASS Home S3 shape uses five explicit pages and four per-camera alert controls')

    # The fixed slot implementation is intentionally gone.
    for retired in ('metrics.yaml','metric-page.yaml','metric-source.yaml',
                    'metric-unused.yaml','legacy-pages.yaml','page-unused.yaml'):
        assert not (ROOT/'packages'/retired).exists(), f'Retired compatibility file still present: {retired}'
    defaults=load(ROOT/'packages'/'defaults.yaml')['substitutions']
    assert not any(re.match(r'metric_\\d+_', key) for key in defaults)
    print('PASS no fixed-slot compatibility layer remains')

    core_text=(ROOT/'packages'/'core.yaml').read_text(encoding='utf-8')
    assert 'rotation_pages' in core_text
    assert 'rotation_orders' in core_text
    assert 'rotation_labels' in core_text
    assert 'rotation_enabled_callbacks' in core_text
    assert 'rotation_enabled_count' in core_text
    assert 'active_rotation_position' in core_text
    assert 'rotation_enter_callbacks' in core_text
    assert 'rotation_exit_callbacks' in core_text
    assert 'if (count == 0 || enabled_count == 0)' in core_text
    assert 'id: suspend_display' in core_text
    assert 'id: resume_display' in core_text
    assert 'display_suspend_callbacks' in core_text
    assert 'lambda: return id(lcd_backlight_switch).state;' in core_text
    assert 'on_turn_off:' in core_text and 'script.execute: suspend_display' in core_text
    assert 'on_turn_on:' in core_text and 'script.execute: resume_display' in core_text
    assert 'restore_mode: ${backlight_restore_mode}' in core_text
    assert 'id: profiled_display_update' in core_text
    assert 'defer("round_minion_profile_update"' in core_text
    # Component::cancel_defer() is protected since ESPHome 2026.11; pending work
    # invalidates itself through the done flag instead of being cancelled.
    assert '.cancel_defer(' not in core_text
    assert 'if (id(display_profile_update_done)) {' in core_text
    assert '"round_minion.display"' in core_text
    assert 'render+flush=%u ms' in core_text
    assert '${display_profile_warn_ms}' in core_text
    assert 'component.update: main_display' not in core_text
    assert '<esp_heap_caps.h>' in core_text
    assert 'Public ESP-IDF heap-capability API' in core_text

    numeric_source_raw=(ROOT/'packages'/'page-numeric.yaml').read_text(encoding='utf-8')
    assert 'page_value_font: number_font' in numeric_source_raw
    assert 'id(${page_value_font})->measure' in numeric_source_raw
    assert 'id(${page_value_font})->get_capheight()' in numeric_source_raw
    assert 'id(${page_value_font}), Color::WHITE' in numeric_source_raw
    assert 'id: number_font' in theme_raw
    assert 'id: number_font_compact' in theme_raw
    assert 'temp_font' not in theme_raw
    assert 'size: 64' in theme_raw
    battery_source_raw=(ROOT/'packages'/'page-battery.yaml').read_text(encoding='utf-8')
    page_camera_source_raw=(ROOT/'packages'/'page-camera.yaml').read_text(encoding='utf-8')
    for page_source_raw in (numeric_source_raw, battery_source_raw, page_camera_source_raw):
        assert 'id(rotation_labels).push_back(' in page_source_raw
        assert "page_label.encode('utf-8')" in page_source_raw
        assert 'id(rotation_enabled_callbacks).push_back' in page_source_raw
        assert 'id: rotation_page_enabled_${page_id}' in page_source_raw
        assert 'name: "Screen · ${page_label}"' in page_source_raw
        assert 'restore_mode: ${page_enabled_restore_mode}' in page_source_raw
    for indicator_source_raw in (numeric_source_raw, battery_source_raw):
        assert 'id(rotation_enabled_count)' in indicator_source_raw
        assert 'id(active_rotation_position)' in indicator_source_raw
    assert 'std::swap(id(rotation_labels)[i], id(rotation_labels)[best])' in core_text
    assert 'std::swap(id(rotation_enabled_callbacks)[i], id(rotation_enabled_callbacks)[best])' in core_text
    assert 'enabled_count == 0' in core_text
    assert '!page_enabled(static_cast<size_t>(index))' in core_text
    print('PASS page-aware profiler, per-page controls, enabled-only indicators, and alert-resume filtering')

    camera_source_raw=(ROOT/'packages'/'camera-source.yaml').read_text(encoding='utf-8')
    assert 'name: "Camera Alert · ${camera_source_label}"' in camera_source_raw
    assert '!id(lcd_backlight_switch).state' in camera_source_raw
    assert 'id: camera_alert' in camera_source_raw
    assert 'id(camera_alert).execute(' in camera_source_raw
    assert 'id(camera_alert_outstanding) + 1 >= ${camera_queue_max_runs}' in camera_source_raw
    assert 'id(camera_pending_auto_sources)' in camera_source_raw
    assert 'source_entity:' not in camera_source_raw
    assert 'detection_mask: !lambda' not in camera_source_raw
    assert 'id(camera_source_cooldown_callbacks).push_back' in camera_source_raw
    assert camera_source_raw.count('id(camera_last_auto_${camera_id}) = millis();') == 1
    assert 'camera_max_hold_ms must be' in camera_source_raw
    assert 'camera_max_hold_ms' in camera_source_raw
    assert 'do not queue a duplicate alert' in camera_source_raw
    assert '_person_trigger' not in camera_source_raw
    assert '_vehicle_trigger' not in camera_source_raw
    assert 'file: ${ "camera-trigger.yaml" if camera_trigger_person' in camera_source_raw
    assert 'file: ${ "camera-trigger.yaml" if camera_trigger_vehicle' in camera_source_raw

    camera_alert_raw=(ROOT/'packages'/'camera-alerts.yaml').read_text(encoding='utf-8')
    assert 'script.stop: profiled_display_update' in camera_alert_raw
    assert '.cancel_defer(' not in camera_alert_raw
    assert 'display_profile_update_done' in camera_alert_raw
    # Queued alerts re-read the originating source's enable switch when the
    # queued execution starts; enqueue-time bools would freeze the old state.
    assert 'id: camera_alert_source_entities' in camera_alert_raw
    assert 'id: camera_alert_enabled_callbacks' in camera_alert_raw
    assert 'Dropping queued camera request; alerts disabled for %s' in camera_alert_raw
    assert 'source_enabled:' not in camera_source_raw, (
        'camera-source must not pass an enqueue-time enable bool to camera_alert'
    )
    assert 'id(camera_alert_source_entities).push_back' in camera_source_raw
    assert 'id(camera_alert_enabled_callbacks).push_back' in camera_source_raw
    assert 'id: camera_source_cooldown_callbacks' in camera_alert_raw
    assert 'id(camera_source_cooldown_callbacks)[i]();' in camera_alert_raw
    assert '    detection_mask: int\n    max_hold_ms: int' not in camera_alert_raw

    camera_trigger_raw=(ROOT/'packages'/'camera-trigger.yaml').read_text(encoding='utf-8')
    assert 'on_press:' in camera_trigger_raw
    assert 'on_release:' in camera_trigger_raw
    assert 'camera_detection_state' in camera_trigger_raw
    assert 'id(camera_current_detector_mask)' in camera_trigger_raw
    assert 'id: camera_source_request_${camera_id}' in camera_trigger_raw
    assert 'id: camera_source_request_${camera_id}' not in camera_trigger_raw.split(
        'text_sensor:', 1)[0], (
        'binary detector edge must not enqueue a duplicate alert request'
    )
    assert 'trigger_on_initial_state: false' in camera_trigger_raw
    assert 'source_entity: ${camera_entity}' in camera_trigger_raw
    assert 'source_entity: ${ camera_entity | tojson }' not in camera_trigger_raw
    print('PASS dynamic rotation registry and empty-registry clock fallback')
    print('PASS LCD Backlight is the shared gate for rotation and camera requests')
    print('PASS camera detector press/release events read live per-source active masks')
    print('PASS active-camera detector changes do not queue duplicate alerts')

    # Documentation consistency. Keep current-state docs tied to the actual
    # project version and CI matrix, while allowing historical changelog text.
    project_version=str(core_raw['esphome']['project']['version'])
    readme=(ROOT/'README.md').read_text(encoding='utf-8')
    agents=(ROOT/'AGENTS.md').read_text(encoding='utf-8')
    configuration=(ROOT/'docs'/'CONFIGURATION.md').read_text(encoding='utf-8')
    validation=(ROOT/'docs'/'VALIDATION.md').read_text(encoding='utf-8')
    release_notes=(ROOT/'docs'/'RELEASE_NOTES.md').read_text(encoding='utf-8')

    assert f'**Version: {project_version} —' in readme
    assert f'current source version is **{project_version}**' in release_notes
    assert 'display_profile_warn_ms' in readme
    assert 'display_profile_warn_ms' in configuration
    assert 'optimized S3 bold-underlay keyline' in configuration
    assert 'profiled_display_update' in agents
    assert 'three complementary validation layers' in validation

    workflow=load(ROOT/'.github'/'workflows'/'validate.yaml')
    ci_profiles=workflow['jobs']['build']['strategy']['matrix']['profile']
    # tests/ holds one file per matrix profile plus shared fragments that are
    # included by those profiles. Derive the fragments from the actual
    # !include references instead of hard-coding a second list.
    fragments = set()
    tests_dir = (ROOT/'tests').resolve()
    for fixture_path in (ROOT/'tests').rglob('*.yaml'):
        # A local `esphome compile` writes build output under tests/.esphome/;
        # it is not a fixture and its generated YAML is not ours to parse.
        if '.esphome' in fixture_path.parts:
            continue
        for include in load(fixture_path).get('packages', {}).values():
            if not (isinstance(include, Tagged) and include.tag == '!include'):
                continue
            spec = include.value
            target = spec if isinstance(spec, str) else spec.get('file', '')
            if not isinstance(target, str) or '${' in target:
                continue
            resolved = (fixture_path.parent / target).resolve()
            # Only local helpers living in tests/ are fragments; includes that
            # point at profiles/ or packages/ are real component sources.
            if resolved.parent == tests_dir:
                fragments.add(resolved.stem)
    # Only top-level tests/*.yaml are matrix fixtures. Files in tests/
    # subdirectories are harnesses/fragments and are never CI profiles.
    fixture_profiles = sorted(
        p.stem for p in (ROOT/'tests').glob('*.yaml') if p.stem not in fragments
    )
    assert sorted(ci_profiles) == fixture_profiles, (
        f'CI matrix {sorted(ci_profiles)} no longer matches tests/ fixtures '
        f'{fixture_profiles}: add/remove matrix entries and update VALIDATION.md'
    )
    assert f'covers these {len(ci_profiles)} synthetic configurations' in validation, (
        f'VALIDATION.md profile count text does not match the {len(ci_profiles)}-profile CI matrix'
    )
    for profile in ci_profiles:
        assert f'`{profile}`' in validation, (
            f'Validation docs missing CI profile {profile}'
        )

    markdown_paths=(
        ROOT/'README.md',
        ROOT/'AGENTS.md',
        ROOT/'CHANGELOG.md',
        ROOT/'docs'/'CONFIGURATION.md',
        ROOT/'docs'/'VALIDATION.md',
        ROOT/'docs'/'RELEASE_NOTES.md',
    )
    link_pattern=re.compile(r'\[[^\]]+\]\(([^)]+)\)')
    for markdown_path in markdown_paths:
        markdown=markdown_path.read_text(encoding='utf-8')
        for link in link_pattern.findall(markdown):
            if link.startswith(('http://','https://','#','mailto:')):
                continue
            relative=link.split('#',1)[0]
            if not relative:
                continue
            target=(markdown_path.parent/relative).resolve()
            assert target.is_file(), (
                f'Broken Markdown link in {markdown_path.relative_to(ROOT)}: {link}'
            )
    print('PASS Markdown current-version, CI-matrix, and relative-link consistency')

if __name__=='__main__':
    test_configs()
    print('These are offline structural checks, not ESPHome validation or a firmware compile.')
