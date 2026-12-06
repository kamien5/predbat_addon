#!/usr/bin/env python3
"""
Unit tests for launch.py web UI defensive hardening.

Defensive hardening: mask secret-like and location fields in web UI/API
responses, restrict UI to ingress, disable raw apps.yaml editor/export
endpoints (apps.yaml is regenerated on every start).

Uses only the standard library. aiohttp-dependent tests skip if aiohttp is
missing. Requires Python 3.9+.
"""

from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout

try:
    import yaml  # noqa: F401

    _YAML_AVAILABLE = True
except ImportError:
    _YAML_AVAILABLE = False

try:
    import aiohttp  # noqa: F401

    _AIOHTTP_AVAILABLE = True
except ImportError:
    _AIOHTTP_AVAILABLE = False

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LAUNCH_SRC = os.path.join(
    REPO_ROOT, "predbat", "rootfs", "opt", "predbat", "launch.py"
)


class WebHardeningTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp(prefix="predbat_web_hardening_")
        self.addCleanup(shutil.rmtree, self._tmpdir, ignore_errors=True)
        self._clean_modules()

    def tearDown(self) -> None:
        self._clean_modules()

    def _clean_modules(self) -> None:
        for name in ("utils", "components", "web"):
            sys.modules.pop(name, None)
        for name in list(sys.modules):
            if name.startswith("predbat_launch_"):
                sys.modules.pop(name, None)

    def _load_launch(self, module_name: str):
        for name in list(sys.modules):
            if name.startswith("predbat_launch_"):
                sys.modules.pop(name, None)
        spec = importlib.util.spec_from_file_location(module_name, LAUNCH_SRC)
        self.assertIsNotNone(spec)
        assert spec is not None and spec.loader is not None
        launch_mod = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = launch_mod
        spec.loader.exec_module(launch_mod)
        return launch_mod

    def _install_fake_utils(self, *, with_extra_names: bool = True) -> None:
        fake_dir = os.path.join(self._tmpdir, "fake_utils")
        os.makedirs(fake_dir, exist_ok=True)
        body = (
            "SECRET_KEY_EXTRA_NAMES = ()\n"
            "\n"
            "def is_secret_key(key, registry=True):\n"
            "    key_lower = str(key).lower()\n"
            "    if key_lower in SECRET_KEY_EXTRA_NAMES:\n"
            "        return True\n"
            "    return '_key' in key_lower\n"
        )
        if not with_extra_names:
            body = (
                "def is_secret_key(key, registry=True):\n"
                "    return '_key' in str(key).lower()\n"
            )
        with open(os.path.join(fake_dir, "utils.py"), "w", encoding="utf-8") as handle:
            handle.write(body)
        if fake_dir not in sys.path:
            sys.path.insert(0, fake_dir)
            self.addCleanup(
                lambda: sys.path.remove(fake_dir) if fake_dir in sys.path else None
            )
        sys.modules.pop("utils", None)

    def _install_fake_components_and_web(self) -> None:
        fake_dir = os.path.join(self._tmpdir, "fake_web_modules")
        os.makedirs(fake_dir, exist_ok=True)

        with open(os.path.join(fake_dir, "components.py"), "w", encoding="utf-8") as handle:
            handle.write(
                "COMPONENT_LIST = {\n"
                "    'ha': {\n"
                "        'args': {\n"
                "            'ha_key': {\n"
                "                'secret': True,\n"
                "                'config': 'ha_key',\n"
                "                'default': 'tok-AAA',\n"
                "            },\n"
                "            'solcast_api_key': {\n"
                "                'config': 'solcast_api_key',\n"
                "                'default': 'tok-BBB',\n"
                "            },\n"
                "            'some_token': {\n"
                "                'config': 'some_token',\n"
                "                'default': 'tok-CCC',\n"
                "            },\n"
                "            'user_password': {\n"
                "                'config': 'user_password',\n"
                "                'default': 'tok-DDD',\n"
                "            },\n"
                "            'api_key': {\n"
                "                'config': 'api_key',\n"
                "                'default': 'tok-EEE',\n"
                "            },\n"
                "            'latitude': {\n"
                "                'config': 'latitude',\n"
                "                'default': 0.111111,\n"
                "            },\n"
                "            'longitude': {\n"
                "                'config': 'longitude',\n"
                "                'default': 0.222222,\n"
                "            },\n"
                "            'ha_url': {\n"
                "                'config': 'ha_url',\n"
                "                'default': 'http://supervisor/core',\n"
                "            },\n"
                "        },\n"
                "    },\n"
                "}\n"
            )

        with open(os.path.join(fake_dir, "web.py"), "w", encoding="utf-8") as handle:
            handle.write(
                "import json\n"
                "from types import SimpleNamespace\n"
                "\n"
                "class _Resp:\n"
                "    def __init__(self, body, status=200, content_type='application/json'):\n"
                "        self.body = body\n"
                "        self.status = status\n"
                "        self.content_type = content_type\n"
                "\n"
                "def json_response(data, status=200):\n"
                "    return _Resp(json.dumps(data).encode('utf-8'), status=status)\n"
                "\n"
                "web = SimpleNamespace(json_response=json_response)\n"
                "\n"
                "class WebInterface:\n"
                "    async def html_component_config(self, request):\n"
                "        return json_response({\n"
                "            'success': True,\n"
                "            'args': [\n"
                "                {'config_key': 'ha_key', 'default': 'tok-AAA',"
                " 'current_value': 'tok-AAA'},\n"
                "                {'config_key': 'solcast_api_key', 'default': 'tok-BBB',"
                " 'current_value': 'tok-BBB'},\n"
                "                {'config_key': 'some_token', 'default': 'tok-CCC',"
                " 'current_value': 'tok-CCC'},\n"
                "                {'config_key': 'user_password', 'default': 'tok-DDD',"
                " 'current_value': 'tok-DDD'},\n"
                "                {'config_key': 'api_key', 'default': 'tok-EEE',"
                " 'current_value': 'tok-EEE'},\n"
                "                {'config_key': 'latitude', 'default': 0.111111,"
                " 'current_value': 0.111111},\n"
                "                {'config_key': 'longitude', 'default': 0.222222,"
                " 'current_value': 0.222222},\n"
                "                {'config_key': 'temperature_latitude', 'default': 0.333333,"
                " 'current_value': 0.333333},\n"
                "                {'config_key': 'ha_url',"
                " 'default': 'http://supervisor/core', 'current_value': None},\n"
                "            ],\n"
                "        })\n"
            )

        if fake_dir not in sys.path:
            sys.path.insert(0, fake_dir)
            self.addCleanup(
                lambda: sys.path.remove(fake_dir) if fake_dir in sys.path else None
            )
        for name in ("components", "web", "utils"):
            sys.modules.pop(name, None)

    def test_mask_secret_like_and_location_fields(self) -> None:
        self._install_fake_utils(with_extra_names=True)
        self._install_fake_components_and_web()
        launch_mod = self._load_launch("predbat_launch_mask")

        launch_mod.extend_secret_names()
        launch_mod.mask_sensitive_response_fields()

        import utils as utils_mod  # type: ignore
        import web as web_mod  # type: ignore

        self.assertIn("latitude", utils_mod.SECRET_KEY_EXTRA_NAMES)
        self.assertIn("longitude", utils_mod.SECRET_KEY_EXTRA_NAMES)

        async def _call():
            return await web_mod.WebInterface.html_component_config(
                web_mod.WebInterface(), None
            )

        resp = asyncio.run(_call())
        body = resp.body.decode("utf-8") if isinstance(resp.body, bytes) else resp.body
        for needle in (
            "0.333333",
            "tok-AAA",
            "tok-BBB",
            "tok-CCC",
            "tok-DDD",
            "tok-EEE",
            "0.111111",
            "0.222222",
        ):
            self.assertNotIn(needle, body)
        self.assertIn("***configured***", body)
        data = json.loads(body)
        ha_url = next(
            entry for entry in data["args"] if entry["config_key"] == "ha_url"
        )
        self.assertEqual(ha_url["default"], "http://supervisor/core")

    def test_extend_secret_names_fails_closed_when_missing(self) -> None:
        self._install_fake_utils(with_extra_names=False)
        launch_mod = self._load_launch("predbat_launch_extend_missing")
        with self.assertRaises(SystemExit) as raised:
            launch_mod.extend_secret_names()
        self.assertEqual(raised.exception.code, 1)

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not installed")
    def test_restrict_remote_allowlist(self) -> None:
        import aiohttp.web as aiohttp_web

        launch_mod = self._load_launch("predbat_launch_restrict")
        fake_web = types.ModuleType("web")
        fake_web.web = aiohttp_web
        sys.modules["web"] = fake_web

        buf = io.StringIO()
        with redirect_stdout(buf):
            launch_mod.restrict_web_to_ingress()

        self.assertIn(
            "Predbat web UI restricted to ingress (172.30.32.2) in kamien5 fork",
            buf.getvalue(),
        )

        app = fake_web.web.Application()
        middleware = app.middlewares[0]

        async def ok_handler(_request):
            return aiohttp_web.Response(text="ok")

        async def _check():
            results = {}
            for remote in ("10.0.0.5", "192.168.1.20", "172.30.32.2", "127.0.0.1"):
                results[remote] = await middleware(
                    types.SimpleNamespace(remote=remote, path="/"),
                    ok_handler,
                )
            return results

        results = asyncio.run(_check())
        self.assertEqual(results["10.0.0.5"].status, 403)
        self.assertEqual(results["192.168.1.20"].status, 403)
        self.assertEqual(results["172.30.32.2"].status, 200)
        self.assertEqual(results["127.0.0.1"].status, 200)

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not installed")
    def test_blocked_paths_forbidden_from_ingress(self) -> None:
        import aiohttp.web as aiohttp_web

        launch_mod = self._load_launch("predbat_launch_blocked")
        fake_web = types.ModuleType("web")
        fake_web.web = aiohttp_web
        sys.modules["web"] = fake_web

        launch_mod.restrict_web_to_ingress()
        app = fake_web.web.Application()
        middleware = app.middlewares[0]

        async def ok_handler(_request):
            return aiohttp_web.Response(text="ok")

        async def _check():
            out = []
            for path in sorted(launch_mod.BLOCKED_PATHS):
                resp = await middleware(
                    types.SimpleNamespace(remote="172.30.32.2", path=path),
                    ok_handler,
                )
                body = resp.body or b""
                if isinstance(body, bytes):
                    body = body.decode("utf-8")
                out.append((path, resp.status, body))
            return out

        for path, status, body in asyncio.run(_check()):
            self.assertEqual(status, 403, msg=path)
            self.assertIn("Disabled in kamien5 fork", body)

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not installed")
    def test_admin_endpoints_forbidden(self) -> None:
        import aiohttp.web as aiohttp_web

        launch_mod = self._load_launch("predbat_launch_admin")
        fake_web = types.ModuleType("web")
        fake_web.web = aiohttp_web
        sys.modules["web"] = fake_web
        with redirect_stdout(io.StringIO()):
            launch_mod.restrict_web_to_ingress()
        middleware = fake_web.web.Application().middlewares[0]

        async def ok_handler(_request):
            return aiohttp_web.Response(text="ok")

        async def status(method, path, remote="172.30.32.2"):
            resp = await middleware(
                types.SimpleNamespace(remote=remote, path=path, method=method, query_string=""),
                ok_handler,
            )
            return resp.status

        blocked = [
            ("POST", "/component_config_save"),
            ("POST", "/component_restart"),
            ("POST", "/apps"),
            ("POST", "/apps/"),
            ("GET", "/download"),
            ("GET", "/download/"),
            ("HEAD", "/download"),
            ("GET", "/browse"),
            ("GET", "/internals"),
            ("GET", "/api/internals"),
            ("GET", "/api/internals/download"),
        ]
        blocked += [
            ("GET", "/chat"),
            ("POST", "/chat/send"),
            ("GET", "/chat/stream"),
            ("POST", "/api/kraken_key"),
        ]
        allowed = [("GET", "/apps"), ("GET", "/"), ("GET", "/component_config"), ("GET", "/charts")]

        async def _check():
            res = {}
            for method, path in blocked + allowed:
                res[(method, path)] = await status(method, path)
                res[("loopback", method, path)] = await status(method, path, "127.0.0.1")
            return res

        res = asyncio.run(_check())
        for method, path in blocked:
            self.assertEqual(res[(method, path)], 403, msg=(method, path))
            self.assertEqual(res[("loopback", method, path)], 403, msg=(method, path))
        for method, path in allowed:
            self.assertEqual(res[(method, path)], 200, msg=(method, path))

    def test_prefix_and_extra_paths_blocked_for_all_methods(self) -> None:
        launch_mod = self._load_launch("predbat_launch_prefix")
        for method in ("GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS"):
            for path in (
                "/chat",
                "/chat/",
                "/chat/send",
                "/chat/providers/models",
                "/chat/anything/new",
                "/api/kraken_key",
                "/api/kraken_key/",
            ):
                self.assertTrue(launch_mod.is_blocked_request(method, path), msg=(method, path))
        for path in ("/chatter", "/charts", "/", "/plan"):
            self.assertFalse(launch_mod.is_blocked_request("GET", path), msg=path)

    def test_blocked_request_helper(self) -> None:
        launch_mod = self._load_launch("predbat_launch_helper")
        self.assertTrue(launch_mod.is_blocked_request("post", "/apps"))
        self.assertFalse(launch_mod.is_blocked_request("GET", "/apps"))
        self.assertTrue(launch_mod.is_blocked_request("GET", "/api/internals/download/"))
        self.assertFalse(launch_mod.is_blocked_request("GET", "/"))

    def _write_apps_yaml(self, body: str) -> str:
        path = os.path.join(self._tmpdir, "apps.yaml")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("pred_bat:\n  module: predbat\n" + body)
        return path

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_unsupported_option_enabled_exits(self) -> None:
        launch_mod = self._load_launch("predbat_launch_options")
        for value in ("true", "True", "yes", "on", "1", "'true'", "\"yes\"", "maybe"):
            path = self._write_apps_yaml("  mcp_enable: {}  # c\n".format(value))
            with redirect_stdout(io.StringIO()) as buf:
                with self.assertRaises(SystemExit) as ctx:
                    launch_mod.refuse_unsupported_options(path)
            self.assertEqual(ctx.exception.code, 1, msg=value)
            self.assertIn("not supported", buf.getvalue())

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_unsupported_option_absent_or_false_passes(self) -> None:
        launch_mod = self._load_launch("predbat_launch_options_ok")
        bodies = ["", "  mcp_enable: false\n", "  mcp_enable: False # off\n",
                  "  mcp_enable: no\n", "  # mcp_enable: true\n"]
        for body in bodies:
            path = self._write_apps_yaml(body)
            launch_mod.refuse_unsupported_options(path)

    def _write_raw_yaml(self, text: str) -> str:
        path = os.path.join(self._tmpdir, "apps_raw.yaml")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def _assert_refused(self, launch_mod, text: str) -> str:
        path = self._write_raw_yaml(text)
        with redirect_stdout(io.StringIO()) as buf:
            with self.assertRaises(SystemExit) as ctx:
                launch_mod.refuse_unsupported_options(path)
        self.assertEqual(ctx.exception.code, 1, msg=text)
        return buf.getvalue()

    def _assert_allowed(self, launch_mod, text: str) -> None:
        path = self._write_raw_yaml(text)
        with redirect_stdout(io.StringIO()) as buf:
            launch_mod.refuse_unsupported_options(path)
        self.assertEqual(buf.getvalue(), "", msg=text)

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_option_check_parses_yaml_like_predbat(self) -> None:
        launch_mod = self._load_launch("predbat_launch_yaml_forms")
        enabled_forms = {
            "flow style": "pred_bat: {module: predbat, mcp_enable: true}\n",
            "value on next line": "pred_bat:\n  module: predbat\n  mcp_enable:\n    true\n",
            "merge key": (
                "defaults: &d\n  mcp_enable: true\n"
                "pred_bat:\n  <<: *d\n  module: predbat\n"
            ),
            "escaped key": 'pred_bat:\n  module: predbat\n  "mcp\\u005fenable": true\n',
            "hex escaped key": 'pred_bat:\n  module: predbat\n  "mcp\\x5fenable": yes\n',
            "complex key": "pred_bat:\n  module: predbat\n  ? mcp_enable\n  : true\n",
            "secret reference": "pred_bat:\n  module: predbat\n  mcp_enable: !secret mcp\n",
            "duplicate key": "pred_bat:\n  module: predbat\n  mcp_enable: true\n  mcp_enable: false\n",
            "non-scalar": "pred_bat:\n  module: predbat\n  mcp_enable: [false]\n",
            "anchor alias": "x: &on true\npred_bat:\n  module: predbat\n  mcp_enable: *on\n",
        }
        for name, text in enabled_forms.items():
            out = self._assert_refused(launch_mod, text)
            self.assertIn("not supported", out, msg=name)

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_option_check_allows_explicit_off_forms(self) -> None:
        launch_mod = self._load_launch("predbat_launch_yaml_off")
        for text in (
            "pred_bat: {module: predbat, mcp_enable: false}\n",
            "pred_bat:\n  module: predbat\n  mcp_enable:\n    false\n",
            "pred_bat:\n  module: predbat\n  mcp_enable: 'false'\n",
            "pred_bat:\n  module: predbat\n  mcp_enable: ~\n",
            "pred_bat:\n  module: predbat\n  mcp_enable: 0\n",
            "defaults: &d\n  mcp_enable: false\npred_bat:\n  <<: *d\n  module: predbat\n",
            "pred_bat:\n  module: predbat\n",
        ):
            self._assert_allowed(launch_mod, text)

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_option_check_fails_closed_on_unusable_file(self) -> None:
        launch_mod = self._load_launch("predbat_launch_yaml_bad")
        self._assert_refused(launch_mod, "pred_bat: [unclosed\n")
        self._assert_refused(launch_mod, "other_app:\n  module: x\n")
        self._assert_refused(launch_mod, "- just\n- a list\n")
        with redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                launch_mod.refuse_unsupported_options(os.path.join(self._tmpdir, "missing.yaml"))
        self.assertEqual(ctx.exception.code, 1)

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_shipped_apps_yaml_passes_option_check(self) -> None:
        launch_mod = self._load_launch("predbat_launch_options_shipped")
        launch_mod.refuse_unsupported_options(
            os.path.join(REPO_ROOT, "predbat", "rootfs", "apps.yaml")
        )

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not installed")
    def test_extra_listener_modules_get_access_policy(self) -> None:
        import aiohttp.web as aiohttp_web

        launch_mod = self._load_launch("predbat_launch_listeners")
        fake_web = types.ModuleType("web")
        fake_web.web = aiohttp_web
        sys.modules["web"] = fake_web
        extra = types.ModuleType("web_mcp")
        extra.web = aiohttp_web
        sys.modules["web_mcp"] = extra
        self.addCleanup(lambda: sys.modules.pop("web_mcp", None))

        with redirect_stdout(io.StringIO()):
            launch_mod.restrict_web_to_ingress()
        self.assertIs(extra.web, fake_web.web)
        middleware = extra.web.Application().middlewares[0]

        async def ok_handler(_request):
            return aiohttp_web.Response(text="ok")

        async def _check():
            outside = await middleware(
                types.SimpleNamespace(remote="10.0.0.5", path="/", method="GET"), ok_handler
            )
            ingress = await middleware(
                types.SimpleNamespace(remote="172.30.32.2", path="/", method="GET"), ok_handler
            )
            return outside.status, ingress.status

        self.assertEqual(asyncio.run(_check()), (403, 200))

    def _run_main_with_apps_yaml(self, body: str, module_name: str):
        """Run launch.main() against a temp CONFIG_DIR with stubbed patch steps."""
        config_dir = os.path.join(self._tmpdir, "config_" + module_name)
        os.makedirs(config_dir)
        with open(os.path.join(config_dir, "apps.yaml"), "w", encoding="utf-8") as handle:
            handle.write("pred_bat:\n  module: predbat\n" + body)
        marker = os.path.join(config_dir, "hass_started")
        with open(os.path.join(config_dir, "hass.py"), "w", encoding="utf-8") as handle:
            handle.write("open({!r}, 'w').close()\n".format(marker))

        launch_mod = self._load_launch(module_name)
        launch_mod.CONFIG_DIR = config_dir
        calls = []
        real_refuse = launch_mod.refuse_unsupported_options

        def recording_refuse(path):
            calls.append(("refuse", path))
            return real_refuse(path)

        launch_mod.refuse_unsupported_options = recording_refuse
        for name in (
            "block_self_update",
            "extend_secret_names",
            "mask_sensitive_response_fields",
            "restrict_web_to_ingress",
        ):
            setattr(launch_mod, name, (lambda n: lambda: calls.append((n, None)))(name))

        old_cwd, old_path, old_argv = os.getcwd(), list(sys.path), list(sys.argv)

        def restore():
            os.chdir(old_cwd)
            sys.path[:] = old_path
            sys.argv[:] = old_argv

        self.addCleanup(restore)
        exit_code = None
        with redirect_stdout(io.StringIO()) as buf:
            try:
                launch_mod.main()
            except SystemExit as exc:
                exit_code = exc.code
        restore()
        return exit_code, calls, os.path.exists(marker), buf.getvalue(), config_dir

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_main_refuses_unsupported_option_before_start(self) -> None:
        code, calls, started, out, config_dir = self._run_main_with_apps_yaml(
            "  mcp_enable: true\n", "predbat_launch_main_refuse"
        )
        self.assertEqual(code, 1)
        self.assertFalse(started)
        self.assertIn("not supported", out)
        self.assertEqual(calls, [("refuse", os.path.join(config_dir, "apps.yaml"))])

    @unittest.skipUnless(_YAML_AVAILABLE, "pyyaml not installed")
    def test_main_checks_options_first_then_starts(self) -> None:
        code, calls, started, _out, config_dir = self._run_main_with_apps_yaml(
            "  mcp_enable: false\n", "predbat_launch_main_ok"
        )
        self.assertIsNone(code)
        self.assertTrue(started)
        self.assertEqual(calls[0], ("refuse", os.path.join(config_dir, "apps.yaml")))
        self.assertEqual(
            [name for name, _ in calls[1:]],
            [
                "block_self_update",
                "extend_secret_names",
                "mask_sensitive_response_fields",
                "restrict_web_to_ingress",
            ],
        )

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not installed")
    def test_missing_optional_listener_module_is_logged(self) -> None:
        import aiohttp.web as aiohttp_web

        launch_mod = self._load_launch("predbat_launch_listener_missing")
        launch_mod.EXTRA_LISTENER_MODULES = ("predbat_no_such_module_for_test",)
        fake_web = types.ModuleType("web")
        fake_web.web = aiohttp_web
        sys.modules["web"] = fake_web
        with redirect_stdout(io.StringIO()) as buf:
            launch_mod.restrict_web_to_ingress()
        out = buf.getvalue()
        self.assertIn("optional module predbat_no_such_module_for_test could not be imported", out)
        self.assertIn("ModuleNotFoundError", out)

    def test_restricted_paths_exist_in_vendor_routes(self) -> None:
        launch_mod = self._load_launch("predbat_launch_routes")
        with open(os.path.join(REPO_ROOT, "predbat", "vendor", "web.py"), "r", encoding="utf-8") as handle:
            source = handle.read()
        routes = set()
        for method, path in re.findall(
            r"router\.add_(get|post|put|delete|patch|route)\(\s*[\"']([^\"']+)[\"']", source
        ):
            routes.add((method.upper(), path))
        paths = {path for _method, path in routes}
        self.assertIn("/", paths)
        for path in sorted(launch_mod.BLOCKED_PATHS):
            self.assertIn(path, paths, msg="restricted path is not a vendor route: " + path)
        for prefix in launch_mod.BLOCKED_PREFIXES:
            self.assertTrue(
                any(p == prefix or p.startswith(prefix + "/") for p in paths),
                msg="restricted prefix matches no vendor route: " + prefix,
            )
        for method, path in sorted(launch_mod.BLOCKED_METHOD_PATHS):
            self.assertIn((method, path), routes, msg="restricted route missing: {} {}".format(method, path))


class Issue6353ValidationTestCase(unittest.TestCase):
    """Test #6353 XSS mitigation: query validation and security headers."""
    
    def setUp(self) -> None:
        self._tmpdir = tempfile.mkdtemp(prefix="predbat_6353_")
        self._predbat_dir = os.path.join(self._tmpdir, "predbat")
        os.makedirs(self._predbat_dir)
        shutil.copy(LAUNCH_SRC, os.path.join(self._predbat_dir, "launch.py"))
        # Copy vendor/web.py stub for restrict_web_to_ingress() import
        vendor_dir = os.path.join(self._predbat_dir, "vendor")
        os.makedirs(vendor_dir, exist_ok=True)
        web_stub = os.path.join(vendor_dir, "web.py")
        with open(web_stub, "w", encoding="utf-8") as f:
            f.write("# Stub for test\n")
        sys.path.insert(0, self._predbat_dir)
        self._launch = importlib.import_module("launch")
    
    def tearDown(self) -> None:
        sys.path = [p for p in sys.path if p != self._predbat_dir]
        if "launch" in sys.modules:
            del sys.modules["launch"]
        shutil.rmtree(self._tmpdir, ignore_errors=True)
    
    def test_valid_chart_allowed(self) -> None:
        """Valid chart from allowlist."""
        for chart in self._launch.ALLOWED_CHARTS:
            with self.subTest(chart=chart):
                self.assertTrue(self._launch.validate_charts_query(f"chart={chart}"))
    
    def test_invalid_chart_rejected(self) -> None:
        """Chart outside allowlist returns False."""
        self.assertFalse(self._launch.validate_charts_query("chart=InvalidChart"))
        self.assertFalse(self._launch.validate_charts_query("chart=<script>alert(1)</script>"))
        self.assertFalse(self._launch.validate_charts_query("chart=../etc/passwd"))
        self.assertFalse(self._launch.validate_charts_query("chart=';alert(1)//"))
        self.assertFalse(self._launch.validate_charts_query("chart=</script>"))
    
    def test_chart_with_xss_payload_rejected(self) -> None:
        """XSS payloads in chart param get 400 before reaching handler."""
        xss_payloads = [
            "';alert(1)//",
            "</script><script>alert(1)</script>",
            "<img src=x onerror=alert(1)>",
            "javascript:alert(1)",
        ]
        for payload in xss_payloads:
            with self.subTest(payload=payload):
                self.assertFalse(
                    self._launch.validate_charts_query(f"chart={payload}"),
                    f"XSS payload {payload} was not rejected"
                )
    
    def test_query_with_no_chart_key_allowed(self) -> None:
        """Query with no chart key (or empty) is allowed (upstream defaults to Battery)."""
        # B5: /charts with no chart parameter must be allowed
        self.assertTrue(self._launch.validate_charts_query(""))
        # Query with other params but no chart
        self.assertTrue(self._launch.validate_charts_query("other=value"))
    
    def test_no_chart_param_allowed(self) -> None:
        """Empty query (upstream defaults to Battery) must be allowed."""
        # B5: /charts with no chart parameter must be allowed
        self.assertTrue(self._launch.validate_charts_query(""))
    
    def test_duplicate_chart_param_rejected(self) -> None:
        """Multiple chart params return False."""
        self.assertFalse(self._launch.validate_charts_query("chart=Battery&chart=Power"))
    
    def test_chart_trailing_newline_rejected(self) -> None:
        """Trailing newline in chart param rejected (regex must use \\Z not $)."""
        self.assertFalse(self._launch.validate_charts_query("chart=Battery%0a"))
        self.assertFalse(self._launch.validate_charts_query("chart=Battery\n"))
    
    def test_valid_entity_id_allowed(self) -> None:
        """Valid entity_id returns True."""
        self.assertTrue(self._launch.validate_entity_query("entity_id=sensor.battery_soc"))
        self.assertTrue(self._launch.validate_entity_query("entity_id=switch.predbat_auto_update"))
    
    def test_invalid_entity_id_rejected(self) -> None:
        """entity_id outside pattern returns False."""
        self.assertFalse(self._launch.validate_entity_query("entity_id=invalid"))
        self.assertFalse(self._launch.validate_entity_query("entity_id=SENSOR.test"))
        self.assertFalse(self._launch.validate_entity_query("entity_id=sensor.test@example"))
        self.assertFalse(self._launch.validate_entity_query("entity_id=sensor.test;rm -rf /"))
        self.assertFalse(self._launch.validate_entity_query("entity_id=<script>alert(1)</script>"))
        self.assertFalse(self._launch.validate_entity_query("entity_id=';alert(1)//"))
    
    def test_entity_xss_payload_rejected(self) -> None:
        """XSS payloads in entity_id get 400 before reaching handler."""
        xss_payloads = [
            "';alert(1)//",
            "</script>",
            "<img src=x onerror=alert(1)>",
        ]
        for payload in xss_payloads:
            with self.subTest(payload=payload):
                self.assertFalse(
                    self._launch.validate_entity_query(f"entity_id={payload}"),
                    f"XSS payload {payload} was not rejected"
                )
    
    def test_entity_trailing_newline_rejected(self) -> None:
        """Trailing newline in entity_id rejected (regex must use \\Z not $)."""
        self.assertFalse(self._launch.validate_entity_query("entity_id=sensor.test%0a"))
        self.assertFalse(self._launch.validate_entity_query("entity_id=sensor.test\n"))
    
    def test_entity_attribute_trailing_newline_rejected(self) -> None:
        """Trailing newline in entity_attribute rejected."""
        self.assertFalse(
            self._launch.validate_entity_query("entity_id=sensor.test&entity_attribute=state%0a")
        )
        self.assertFalse(
            self._launch.validate_entity_query("entity_id=sensor.test&entity_attribute=state\n")
        )
    
    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_security_headers_on_success_response(self) -> None:
        """Security headers present on 200 responses (exercise real middleware)."""
        async def test_headers():
            # Import vendor web module to satisfy restrict_web_to_ingress
            import sys
            vendor_path = os.path.join(REPO_ROOT, "predbat", "vendor")
            if vendor_path not in sys.path:
                sys.path.insert(0, vendor_path)
            
            import aiohttp
            import aiohttp.web as aiohttp_web
            
            # Create fake web module for launch.py
            fake_web = types.ModuleType("web")
            fake_web.web = aiohttp_web
            sys.modules["web"] = fake_web
            
            async def dummy_handler(request):
                return aiohttp_web.Response(text="OK", status=200)
            
            # Reload launch module with web in sys.modules
            launch_mod = self._launch
            with redirect_stdout(io.StringIO()):
                launch_mod.restrict_web_to_ingress()
            
            app = fake_web.web.Application()
            app.router.add_get("/test", dummy_handler)
            
            runner = aiohttp_web.AppRunner(app)
            await runner.setup()
            try:
                site = aiohttp_web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                port = runner.addresses[0][1]
                
                async with aiohttp.ClientSession() as session:
                    async with session.get(f"http://127.0.0.1:{port}/test") as resp:
                        self.assertEqual(resp.status, 200)
                        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                        self.assertEqual(resp.headers.get("Referrer-Policy"), "no-referrer")
                        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
                        self.assertIn("object-src 'none'", resp.headers.get("Content-Security-Policy", ""))
            finally:
                if runner is not None:
                    await runner.cleanup()
                if "web" in sys.modules:
                    del sys.modules["web"]
        
        asyncio.run(test_headers())
    
    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_security_headers_on_400_response(self) -> None:
        """Security headers present on 400 responses (invalid query)."""
        async def test_headers_400():
            import sys
            vendor_path = os.path.join(REPO_ROOT, "predbat", "vendor")
            if vendor_path not in sys.path:
                sys.path.insert(0, vendor_path)
            
            import aiohttp
            import aiohttp.web as aiohttp_web
            
            fake_web = types.ModuleType("web")
            fake_web.web = aiohttp_web
            sys.modules["web"] = fake_web
            
            async def charts_handler(request):
                return aiohttp_web.Response(text="Charts", status=200)
            
            launch_mod = self._launch
            with redirect_stdout(io.StringIO()):
                launch_mod.restrict_web_to_ingress()
            
            app = fake_web.web.Application()
            app.router.add_get("/charts", charts_handler)
            
            runner = aiohttp_web.AppRunner(app)
            await runner.setup()
            try:
                site = aiohttp_web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                port = runner.addresses[0][1]
                
                async with aiohttp.ClientSession() as session:
                    async with session.get(
                        f"http://127.0.0.1:{port}/charts?chart=<script>alert(1)</script>"
                    ) as resp:
                        self.assertEqual(resp.status, 400)
                        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
            finally:
                if runner is not None:
                    await runner.cleanup()
                if "web" in sys.modules:
                    del sys.modules["web"]
        
        asyncio.run(test_headers_400())
    
    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_security_headers_on_403_response(self) -> None:
        """Security headers present on 403 responses (blocked path)."""
        async def test_headers_403():
            import sys
            vendor_path = os.path.join(REPO_ROOT, "predbat", "vendor")
            if vendor_path not in sys.path:
                sys.path.insert(0, vendor_path)
            
            import aiohttp
            import aiohttp.web as aiohttp_web
            
            fake_web = types.ModuleType("web")
            fake_web.web = aiohttp_web
            sys.modules["web"] = fake_web
            
            async def handler(request):
                return aiohttp_web.Response(text="OK", status=200)
            
            launch_mod = self._launch
            with redirect_stdout(io.StringIO()):
                launch_mod.restrict_web_to_ingress()
            
            app = fake_web.web.Application()
            app.router.add_get("/apps_editor", handler)
            
            runner = aiohttp_web.AppRunner(app)
            await runner.setup()
            try:
                site = aiohttp_web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                port = runner.addresses[0][1]
                
                async with aiohttp.ClientSession() as session:
                    async with session.get(f"http://127.0.0.1:{port}/apps_editor") as resp:
                        self.assertEqual(resp.status, 403)
                        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
            finally:
                if runner is not None:
                    await runner.cleanup()
                if "web" in sys.modules:
                    del sys.modules["web"]
        
        asyncio.run(test_headers_403())


    # ------------------------------------------------------------------
    # /entity regression tests (pure validators)
    # ------------------------------------------------------------------

    def test_entity_empty_query_allowed(self) -> None:
        """Empty GET /entity (no params) renders the entity picker and must pass."""
        self.assertTrue(self._launch.validate_entity_query(""))

    def test_entity_days_only_query_allowed(self) -> None:
        """History Days form with no entity selected sends only days=N."""
        self.assertTrue(self._launch.validate_entity_query("days=14"))
        self.assertTrue(self._launch.validate_entity_query("entity_search=&days=7"))

    def test_entity_multiple_valid_entity_ids_allowed(self) -> None:
        """The UI sends one entity_id per selected entity."""
        self.assertTrue(
            self._launch.validate_entity_query(
                "entity_id=sensor.battery_soc&entity_attribute=state"
                "&entity_id=switch.predbat_auto_update&entity_attribute=&days=7"
            )
        )

    def test_entity_one_invalid_entity_id_among_many_rejected(self) -> None:
        self.assertFalse(
            self._launch.validate_entity_query(
                "entity_id=sensor.battery_soc&entity_id=<script>alert(1)</script>"
            )
        )
        self.assertFalse(
            self._launch.validate_entity_query("entity_id=sensor.ok&entity_id=sensor.bad%0a")
        )
        self.assertFalse(self._launch.validate_entity_query("entity_id="))

    def test_entity_attribute_valid_and_invalid(self) -> None:
        q = "entity_id=sensor.test&entity_attribute={}"
        self.assertTrue(self._launch.validate_entity_query(q.format("state")))
        self.assertTrue(self._launch.validate_entity_query(q.format("")))
        self.assertTrue(self._launch.validate_entity_query(q.format("unit_of_measurement,friendly_name")))
        self.assertTrue(self._launch.validate_entity_query(q.format("a" * 128)))
        self.assertFalse(self._launch.validate_entity_query(q.format("a" * 129)))
        self.assertFalse(self._launch.validate_entity_query(q.format("state%0a")))
        self.assertFalse(self._launch.validate_entity_query(q.format("state\n")))
        self.assertFalse(self._launch.validate_entity_query(q.format("a b")))
        self.assertFalse(self._launch.validate_entity_query(q.format("<script>")))
        self.assertFalse(self._launch.validate_entity_query(q.format("state;x")))

    def test_entity_attribute_each_element_validated(self) -> None:
        q = "entity_id=sensor.test&entity_attribute={}"
        self.assertTrue(self._launch.validate_entity_query(q.format("state,unit,friendly_name")))
        self.assertTrue(self._launch.validate_entity_query(q.format("state,,unit")))
        self.assertFalse(self._launch.validate_entity_query(q.format("state%0a,unit")))
        self.assertFalse(self._launch.validate_entity_query(q.format("state,unit%0a")))
        self.assertFalse(self._launch.validate_entity_query(q.format("state,bad%20attr")))
        self.assertFalse(self._launch.validate_entity_query(q.format("state,<x>")))
        # one entity_attribute per entity_id, each validated
        self.assertFalse(
            self._launch.validate_entity_query(
                "entity_id=sensor.a&entity_attribute=state&entity_id=sensor.b&entity_attribute=bad%0a"
            )
        )

    def test_entity_post_fields_validation(self) -> None:
        v = self._launch.validate_entity_post_fields
        self.assertTrue(v(["switch.predbat_auto_update"]))
        self.assertTrue(v(["number.predbat_forecast_hours"]))
        self.assertFalse(v([]))
        self.assertFalse(v(["switch.a", "switch.b"]))
        self.assertFalse(v(["invalid"]))
        self.assertFalse(v(["switch.test%0a"]))
        self.assertFalse(v(["switch.test\n"]))
        self.assertFalse(v(["<script>alert(1)</script>"]))
        self.assertFalse(v([""]))

    # ------------------------------------------------------------------
    # /entity regression tests (real middleware over a real socket)
    # ------------------------------------------------------------------

    def _serve_and_request(self, client_coro, allowed_remotes=None):
        """Run the production middleware on a real aiohttp server and call client_coro(session, base, seen)."""
        seen = {"post": []}

        async def main():
            import aiohttp
            import aiohttp.web as aiohttp_web

            vendor_path = os.path.join(REPO_ROOT, "predbat", "vendor")
            if vendor_path not in sys.path:
                sys.path.insert(0, vendor_path)
            fake_web = types.ModuleType("web")
            fake_web.web = aiohttp_web
            sys.modules["web"] = fake_web

            async def entity_get(request):
                return aiohttp_web.Response(text="entity page", status=200)

            async def entity_post(request):
                # Like Predbat's html_entity_post: reads the body after the middleware did.
                postdata = await request.post()
                seen["post"].append(dict(postdata))
                raise fake_web.web.HTTPFound("./entity?entity_id={}&days={}".format(
                    postdata.get("entity_id", ""), postdata.get("days", "7")))

            async def boom(request):
                raise fake_web.web.HTTPNotFound(text="handler 404")

            launch_mod = self._launch
            saved_remotes = launch_mod.ALLOWED_REMOTES
            if allowed_remotes is not None:
                launch_mod.ALLOWED_REMOTES = set(allowed_remotes)
            try:
                with redirect_stdout(io.StringIO()):
                    launch_mod.restrict_web_to_ingress()
            finally:
                launch_mod.ALLOWED_REMOTES = saved_remotes

            app = fake_web.web.Application()
            app.router.add_get("/entity", entity_get)
            app.router.add_post("/entity", entity_post)
            app.router.add_get("/boom", boom)

            runner = None
            try:
                runner = aiohttp_web.AppRunner(app)
                await runner.setup()
                site = aiohttp_web.TCPSite(runner, "127.0.0.1", 0)
                await site.start()
                port = runner.addresses[0][1]
                async with aiohttp.ClientSession() as session:
                    return await client_coro(session, f"http://127.0.0.1:{port}", seen)
            finally:
                if runner is not None:
                    await runner.cleanup()
                if "web" in sys.modules:
                    del sys.modules["web"]

        return asyncio.run(main())

    def _assert_security_headers(self, resp) -> None:
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("Referrer-Policy"), "no-referrer")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertIn("object-src 'none'", resp.headers.get("Content-Security-Policy", ""))

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_entity_get_requests_over_http(self) -> None:
        async def client(session, base, seen):
            results = {}
            for name, query in (
                ("empty", ""),
                ("days_only", "?days=14"),
                ("days_7", "?days=7"),
                ("multi_valid", "?entity_id=sensor.a_b&entity_attribute=state,unit&entity_id=switch.c&entity_attribute=&days=7"),
                ("one_invalid", "?entity_id=sensor.a_b&entity_id=bad%20id"),
                ("attr_newline", "?entity_id=sensor.a_b&entity_attribute=state%0a"),
                ("attr_element_newline", "?entity_id=sensor.a_b&entity_attribute=state%0a,unit"),
                ("attr_comma_list", "?entity_id=sensor.a_b&entity_attribute=state,unit,friendly_name"),
                ("id_newline", "?entity_id=sensor.a_b%0a"),
            ):
                async with session.get(base + "/entity" + query) as resp:
                    self._assert_security_headers(resp)
                    results[name] = resp.status
            return results

        results = self._serve_and_request(client)
        self.assertEqual(results["empty"], 200)
        self.assertEqual(results["days_only"], 200)
        self.assertEqual(results["days_7"], 200)
        self.assertEqual(results["multi_valid"], 200)
        self.assertEqual(results["one_invalid"], 400)
        self.assertEqual(results["attr_newline"], 400)
        self.assertEqual(results["attr_element_newline"], 400)
        self.assertEqual(results["attr_comma_list"], 200)
        self.assertEqual(results["id_newline"], 400)

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_entity_post_requests_over_http(self) -> None:
        async def client(session, base, seen):
            import aiohttp

            results = {}

            # Switch toggle: browser FormData -> multipart/form-data (see get_entity_toggle_js).
            form = aiohttp.FormData(default_to_multipart=True)
            form.add_field("entity_id", "switch.predbat_auto_update")
            form.add_field("days", "7")
            form.add_field("value", "on")
            async with session.post(base + "/entity", data=form, allow_redirects=False) as resp:
                self._assert_security_headers(resp)
                results["toggle"] = resp.status

            # Number/select/History Days style: urlencoded form with entity_id, days, value.
            async with session.post(
                base + "/entity",
                data={"entity_id": "number.predbat_forecast_hours", "days": "14", "value": "48"},
                allow_redirects=False,
            ) as resp:
                self._assert_security_headers(resp)
                results["number"] = resp.status

            for name, data in (
                ("invalid_urlencoded", {"entity_id": "<script>alert(1)</script>", "days": "7", "value": "on"}),
                ("invalid_newline", {"entity_id": "switch.test\n", "days": "7", "value": "on"}),
                ("missing", {"days": "7", "value": "on"}),
            ):
                async with session.post(base + "/entity", data=data, allow_redirects=False) as resp:
                    self._assert_security_headers(resp)
                    results[name] = resp.status

            # POST: query string is not validated (UI sends data in the body only).
            async with session.post(
                base + "/entity?days=7",
                data={"entity_id": "switch.predbat_auto_update", "days": "7", "value": "on"},
                allow_redirects=False,
            ) as resp:
                self._assert_security_headers(resp)
                results["post_with_query"] = resp.status

            bad_form = aiohttp.FormData(default_to_multipart=True)
            bad_form.add_field("entity_id", "not an entity")
            bad_form.add_field("value", "on")
            async with session.post(base + "/entity", data=bad_form, allow_redirects=False) as resp:
                self._assert_security_headers(resp)
                results["invalid_multipart"] = resp.status
            return results

        results = self._serve_and_request(client)
        # HTTPFound (302) raised by the handler is a valid pass-through.
        self.assertEqual(results["toggle"], 302)
        self.assertEqual(results["number"], 302)
        self.assertEqual(results["post_with_query"], 302)
        self.assertEqual(results["invalid_urlencoded"], 400)
        self.assertEqual(results["invalid_newline"], 400)
        self.assertEqual(results["missing"], 400)
        self.assertEqual(results["invalid_multipart"], 400)

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_entity_post_body_still_readable_by_handler(self) -> None:
        """The middleware reads the body; the handler must still see all fields."""
        async def client(session, base, seen):
            import aiohttp

            form = aiohttp.FormData(default_to_multipart=True)
            form.add_field("entity_id", "switch.predbat_auto_update")
            form.add_field("days", "7")
            form.add_field("value", "off")
            async with session.post(base + "/entity", data=form, allow_redirects=False) as resp:
                self.assertEqual(resp.status, 302)
                self.assertIn("entity_id=switch.predbat_auto_update", resp.headers.get("Location", ""))
            return seen

        seen = self._serve_and_request(client)
        self.assertEqual(
            seen["post"],
            [{"entity_id": "switch.predbat_auto_update", "days": "7", "value": "off"}],
        )

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_foreign_remote_gets_403_with_headers(self) -> None:
        """A remote outside ALLOWED_REMOTES (here 127.0.0.1 is made foreign) gets 403 + security headers."""
        async def client(session, base, seen):
            results = {}
            async with session.get(base + "/entity") as resp:
                self._assert_security_headers(resp)
                results["get"] = resp.status
            async with session.post(
                base + "/entity",
                data={"entity_id": "switch.predbat_auto_update", "days": "7", "value": "on"},
                allow_redirects=False,
            ) as resp:
                self._assert_security_headers(resp)
                results["post"] = resp.status
            return results

        results = self._serve_and_request(client, allowed_remotes={"172.30.32.2"})
        self.assertEqual(results["get"], 403)
        self.assertEqual(results["post"], 403)
        self.assertEqual(self._launch.ALLOWED_REMOTES, {"172.30.32.2", "127.0.0.1", "::1"})

    @unittest.skipUnless(_AIOHTTP_AVAILABLE, "aiohttp not available")
    def test_security_headers_on_http_exception(self) -> None:
        """HTTPException raised by a handler or by routing (404) carries the security headers."""
        async def client(session, base, seen):
            results = {}
            async with session.get(base + "/boom") as resp:
                self._assert_security_headers(resp)
                results["handler_404"] = resp.status
            async with session.get(base + "/no_such_route") as resp:
                self._assert_security_headers(resp)
                results["unknown_route_404"] = resp.status
            return results

        results = self._serve_and_request(client)
        self.assertEqual(results["handler_404"], 404)
        self.assertEqual(results["unknown_route_404"], 404)


if __name__ == "__main__":
    unittest.main()
