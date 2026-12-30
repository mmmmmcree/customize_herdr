"""Exercise installs in a temporary Herdr home with a simulated CLI."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, gettempdir
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import install


def put(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.home = root / "test home - 示例"
        self.repo = root / "repo"
        self.mod = self.repo / "mods/vc-source"
        self.shared = self.home / "shared.json"
        self.layout = self.home / "layouts/vc-left.json"
        self.manifest = self.home / install.MANIFEST
        self.calls = []
        for path in ("layouts/main.json", "layouts/my-layout.json", "settings.json",
                     ".customize-herdr/wallpaper.json"):
            put(self.home / path, '{"keep":true}')
        put(self.shared, '{"layout":"my-layout","other":42}')
        put(self.mod / "main.js", "version 1")
        put(self.mod / "mod.json", '{"place":"none"}')
        put(self.mod / "runtime.js", "placeholder")
        for path in ("bridge.py", "icons/git.svg", "LICENSE.txt", "__pycache__/bridge.pyc"):
            put(self.mod / path, "fixture")
        for context in (
            patch.object(install, "ROOT", self.repo),
            patch.object(install, "_build", self.build),
            patch.object(install, "_pillow_works", return_value=True),
            patch.object(install, "_herdr", return_value="mock-herdr"),
            patch.object(install.subprocess, "run", side_effect=self.cli),
            patch.object(install.time, "sleep"),
            redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()),
        ):
            context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)

    def build(self, home, dest):
        self.assertEqual(home, self.home)
        for key in install.ASSETS:
            put(dest / key, "{}")
        put(dest / "mods/vc-side/main.js", "sidebar")
        put(dest / "mods/vc-side/mod.json", '{"place":"none"}')

    def cli(self, args, *, env, **kwargs):
        self.assertEqual(args[0], "mock-herdr")
        self.assertEqual(env["HERDR_APP_HOME"], str(self.home))
        if args[1] == "check":
            mod = Path(args[2])
            self.assertTrue((mod / "main.js").exists())
            self.assertNotEqual(mod.parent, self.home / "mods")
            self.calls.append(("check", mod.name))
        else:
            self.assertEqual(args[1:4], ["do", "layout.switch", "--name"])
            self.assertTrue((self.home / "layouts" / f"{args[4]}.json").exists())
            self.calls.append(("switch", args[4]))
            shared = json.loads(self.shared.read_bytes())
            shared["layout"] = args[4]
            put(self.shared, json.dumps(shared, separators=(",", ":")))
        return subprocess.CompletedProcess(args, 0)

    def test_checks_then_switches_and_preserves_right_across_updates(self):
        before = snapshot(self.home)
        install.deploy(self.home)
        self.assertEqual(self.calls, [("check", "vc-side"), ("check", "vc-source"),
                                      ("switch", "vc-left")])
        installed = self.home / "mods/vc-source"
        self.assertEqual((installed / "runtime.js").read_text(encoding="utf-8").strip(),
                         f"export const PYTHON = {json.dumps(sys.executable)};")
        for name in ("bridge.py", "icons/git.svg", "LICENSE.txt"):
            self.assertTrue((installed / name).is_file())
        self.assertFalse((installed / "__pycache__").exists())
        install.deploy(self.home, side="right")
        put(self.mod / "main.js", "version 2")
        (self.mod / "icons/git.svg").unlink()
        install.deploy(self.home)
        self.assertEqual(self.calls[-1], ("switch", "vc-right"))
        self.assertEqual((installed / "main.js").read_bytes(), b"version 2")
        self.assertFalse((installed / "icons/git.svg").exists())
        install.deploy(self.home, remove=True)
        self.assertEqual(self.calls[-1], ("switch", "my-layout"))
        self.assertEqual(snapshot(self.home), before)
        install.deploy(self.home, remove=True)
        self.assertEqual(snapshot(self.home), before)

    def test_pillow_installs_privately_once_and_uninstalls_with_mod(self):
        before = snapshot(self.home)
        private = self.home / install.PILLOW
        downloads = []

        def pip(args, **kwargs):
            self.assertEqual(args[:5], [sys.executable, "-I", "-m", "pip", "install"])
            for flag in ("--only-binary=:all:", "--no-compile", "--no-input"):
                self.assertIn(flag, args)
            target = Path(args[args.index("--target") + 1])
            self.assertTrue(target.is_relative_to(self.home))
            self.assertNotEqual(target, private)
            downloads.append(target)
            put(target / "PIL/__init__.py", "wheel")
            put(target / "pillow.dist-info/licenses/LICENSE", "license")
            return subprocess.CompletedProcess(args, 0)

        def available(folder=None):
            return folder is not None and (folder / "PIL/__init__.py").is_file()

        with patch.object(install, "_herdr", return_value=None), \
                patch.object(install, "_pillow_works", side_effect=available), \
                patch.object(install.subprocess, "run", side_effect=pip):
            install.deploy(self.home, no_switch=True)
            self.assertEqual((private / "PIL/__init__.py").read_bytes(), b"wheel")
            self.assertTrue((private / "pillow.dist-info/licenses/LICENSE").is_file())
            installed = snapshot(self.home)
            install.deploy(self.home, no_switch=True)
            install.deploy(self.home, no_switch=True, offline=True)
            self.assertEqual(snapshot(self.home), installed)
            self.assertEqual(len(downloads), 1)
            install.deploy(self.home, no_switch=True, remove=True)
        self.assertEqual(snapshot(self.home), before)
        self.assertFalse(private.exists())

    def test_no_download_if_offline_and_native_fallback_when_pip_fails(self):
        with patch.object(install, "_herdr", return_value=None), \
                patch.object(install, "_pillow_works", return_value=False), \
                patch.object(install.subprocess, "run") as pip:
            install.deploy(self.home, no_switch=True, offline=True)
            pip.assert_not_called()
            pip.return_value = subprocess.CompletedProcess([], 1)
            for failure in (None, subprocess.TimeoutExpired("pip", 90)):
                pip.side_effect = failure
                with redirect_stderr(io.StringIO()) as warnings:
                    install.deploy(self.home, no_switch=True)
                self.assertIn("native wallpaper opacity", warnings.getvalue())
                self.assertFalse((self.home / install.PILLOW).exists())
                self.assertTrue((self.home / "mods/vc-source/main.js").is_file())
            self.assertEqual(pip.call_count, 2)

    def test_pillow_is_rolled_back_with_a_rejected_layout(self):
        before = snapshot(self.home)
        with patch.object(install, "_pillow_files", return_value={install.PILLOW + "PIL/a": b"x"}), \
                patch.object(install, "_switch", side_effect=RuntimeError("rejected")):
            with self.assertRaisesRegex(RuntimeError, "rejected"):
                install.deploy(self.home)
        self.assertEqual(snapshot(self.home), before)

    def test_offline_install_restores_original_and_leaves_extra_files(self):
        put(self.layout, "original bytes")
        put(self.home / "mods/vc-source/personal.txt", "keep")
        before = snapshot(self.home)
        with patch.object(install, "_herdr", return_value=None):
            for remove in (False, False, True):
                argv = ["script", "--home", str(self.home), "--no-switch"]
                with patch.object(sys, "argv", argv):
                    install.main(remove=remove)
                if not remove:
                    self.assertEqual(self.layout.read_bytes(), b"{}")
        self.assertEqual(self.calls, [])
        self.assertEqual(snapshot(self.home), before)

    def test_wallpaper_fields_do_not_count_as_layout_edits(self):
        layout = {"theme": "vc-dark", "root": {"children": [
            {"id": "main", "background": "border", "content": {"pane": {"background": "body"}}}
        ]}}

        def build(home, dest):
            self.build(home, dest)
            put(dest / "layouts/vc-left.json", json.dumps(layout))

        with patch.object(install, "_build", build):
            install.deploy(self.home)
            edited = json.loads(self.layout.read_bytes())
            edited["theme"] = "vc-light"
            edited["terminal_opacity"] = 0
            main = edited["root"]["children"][0]
            main["background"] = {"image": "backgrounds/abc.jpg"}
            main["content"]["pane"].pop("background")
            put(self.layout, json.dumps(edited, indent=4))
            install.deploy(self.home)
            self.assertEqual(json.loads(self.layout.read_bytes()), edited)
            install.deploy(self.home, remove=True)
            self.assertFalse((self.home / install.STATE / "edits").exists())
            self.assertTrue((self.home / install.STATE / "wallpaper.json").is_file())

    def test_other_layout_edits_archived_on_both_upgrade_and_remove(self):
        put(self.layout, "pre-existing")
        install.deploy(self.home)
        put(self.layout, '{"my-layout-edit":true}')
        install.deploy(self.home)
        self.assertEqual(self.layout.read_bytes(), b"{}")
        put(self.layout, "broken layout")
        install.deploy(self.home, remove=True)
        self.assertEqual(self.layout.read_bytes(), b"pre-existing")
        archives = (self.home / install.STATE / "edits").rglob("vc-left.json")
        self.assertEqual({path.read_bytes() for path in archives},
                         {b'{"my-layout-edit":true}', b"broken layout"})

    def test_reinstall_repairs_missing_files_and_rejects_corrupt_backups(self):
        put(self.layout, "original")
        install.deploy(self.home)
        runtime = self.home / "mods/vc-source/runtime.js"
        runtime.unlink()
        install.deploy(self.home)
        self.assertTrue(runtime.exists())
        put(self.home / install.STATE / "originals/layouts/vc-left.json", "changed")
        before = snapshot(self.home)
        with self.assertRaisesRegex(ValueError, "backup"):
            install.deploy(self.home, remove=True)
        self.assertEqual(snapshot(self.home), before)

    def test_user_edits_are_never_silently_replaced(self):
        install.deploy(self.home)
        put(self.home / "mods/vc-source/main.js", "modified locally")
        before = snapshot(self.home)
        for remove in (False, True):
            with self.assertRaisesRegex(ValueError, "Local edits"):
                install.deploy(self.home, remove=remove)
            self.assertEqual(snapshot(self.home), before)

    def test_rejected_check_or_switch_does_not_leave_files(self):
        put(self.layout, "pre-existing")
        before = snapshot(self.home)
        for command in ("check", "do"):
            def fail(home, exe, *args):
                if args[0] == command:
                    self.assertEqual(self.layout.read_bytes(),
                                     b"pre-existing" if command == "check" else b"{}")
                    raise RuntimeError("rejected")
            with patch.object(install, "_run", side_effect=fail), self.assertRaises(RuntimeError):
                install.deploy(self.home)
            self.assertEqual(snapshot(self.home), before)

    def test_uninstall_respects_user_selected_layout(self):
        install.deploy(self.home)
        put(self.shared, '{"layout":"main"}')
        self.calls.clear()
        install.deploy(self.home, remove=True)
        self.assertEqual(self.calls, [])
        self.assertEqual(json.loads(self.shared.read_bytes())["layout"], "main")

    def test_untrusted_manifest_cannot_remove_other_files(self):
        install.deploy(self.home)
        info = json.loads(self.manifest.read_bytes())
        info["files"]["mods/vc-side/../../settings.json"] = info["files"]["layouts/vc-left.json"]
        put(self.manifest, json.dumps(info))
        before = snapshot(self.home)
        with self.assertRaisesRegex(ValueError, "Unexpected file"):
            install.deploy(self.home, remove=True)
        self.assertEqual(snapshot(self.home), before)

    def test_ctrl_c_smart_preserves_across_upgrades_and_restores_byte_for_byte(self):
        keys = self.home / "keys.json"
        original = '{\n  "terminal": {\n    "ctrl-shift-c": "terminal.copy"\n  }\n}\n'
        put(keys, original)
        install.deploy(self.home, ctrl_c="smart")
        self.assertEqual(json.loads(keys.read_bytes())["terminal"]["ctrl-c"], "vc-tabs.smart-copy")
        self.assertEqual(json.loads(keys.read_bytes())["terminal"]["ctrl-shift-c"], "terminal.copy")
        # Upgrading without --ctrl-c preserves smart mode.
        install.deploy(self.home)
        self.assertEqual(json.loads(keys.read_bytes())["terminal"]["ctrl-c"], "vc-tabs.smart-copy")
        # Switching smart -> copy -> smart restores ctrl-shift-c cleanly.
        install.deploy(self.home, ctrl_c="copy")
        term = json.loads(keys.read_bytes())["terminal"]
        self.assertEqual(term["ctrl-c"], "vc-tabs.copy-only")
        self.assertEqual(term["ctrl-shift-c"], {"command": "terminal.send_key", "args": {"keys": "ctrl-c"}})
        install.deploy(self.home, ctrl_c="smart")
        term = json.loads(keys.read_bytes())["terminal"]
        self.assertEqual(term["ctrl-c"], "vc-tabs.smart-copy")
        self.assertEqual(term["ctrl-shift-c"], "terminal.copy")
        # Disabling restores byte-for-byte.
        install.deploy(self.home, ctrl_c="off")
        self.assertEqual(keys.read_text(encoding="utf-8"), original)
        self.assertFalse((self.home / install.KEYS_BACKUP).exists())
        # Re-enable then uninstall restores byte-for-byte too.
        install.deploy(self.home, ctrl_c="smart")
        install.deploy(self.home, remove=True)
        self.assertEqual(keys.read_text(encoding="utf-8"), original)
        self.assertFalse((self.home / install.KEYS_BACKUP).exists())

    def test_ctrl_c_surgical_restore_keeps_unrelated_user_edits(self):
        keys = self.home / "keys.json"
        put(keys, '{"terminal":{"ctrl-shift-c":"terminal.copy"}}\n')
        install.deploy(self.home, ctrl_c="smart")
        edited = json.loads(keys.read_bytes())
        edited["global"] = {"alt-q": "app.help"}
        put(keys, json.dumps(edited, indent=2) + "\n")
        # Re-installing without changing mode must not overwrite user edits or erase dirty state.
        install.deploy(self.home)
        install.deploy(self.home, ctrl_c="copy")
        install.deploy(self.home, remove=True)
        final = json.loads(keys.read_bytes())
        self.assertEqual(final["global"], {"alt-q": "app.help"})
        self.assertNotIn("ctrl-c", final["terminal"])
        self.assertEqual(final["terminal"]["ctrl-shift-c"], "terminal.copy")

    def test_ctrl_c_creates_and_deletes_missing_keys_json_and_skips_macos(self):
        keys = self.home / "keys.json"
        self.assertFalse(keys.exists())
        with patch.object(install.sys, "platform", "darwin"):
            install.deploy(self.home, ctrl_c="smart")
        self.assertFalse(keys.exists())
        install.deploy(self.home, ctrl_c="smart")
        self.assertTrue(keys.exists())
        install.deploy(self.home, remove=True)
        self.assertFalse(keys.exists())

    def test_ctrl_c_rolls_back_on_rejected_switch(self):
        keys = self.home / "keys.json"
        put(keys, '{"global":{"alt-1":"space.select:1"}}\n')
        before = snapshot(self.home)
        with patch.object(install, "_switch", side_effect=RuntimeError("rejected")):
            with self.assertRaisesRegex(RuntimeError, "rejected"):
                install.deploy(self.home, ctrl_c="smart")
        self.assertEqual(snapshot(self.home), before)

    def test_split_workspace_tree_does_not_count_as_layout_edit(self):
        layout = {
            "theme": "vc-dark",
            "id": "root",
            "type": "row",
            "children": [{
                "id": "sheet",
                "type": "row",
                "children": [{
                    "id": "main",
                    "type": "block",
                    "background": "border",
                    "content": {"tab": "active", "pane": {"background": "background"}},
                }],
            }],
        }

        def build(home, dest):
            self.build(home, dest)
            put(dest / "layouts/vc-left.json", json.dumps(layout))

        with patch.object(install, "_build", build):
            install.deploy(self.home)
            split_layout = json.loads(self.layout.read_bytes())
            split_layout["children"][0]["children"][0] = {
                "id": "vc-split-root",
                "type": "row",
                "size": {"weight": 1},
                "children": [
                    {
                        "id": "main",
                        "type": "block",
                        "size": {"weight": 2},
                        "background": {"image": "backgrounds/vc-bg-" + "a" * 32 + ".jpg"},
                        "content": {"tab": "active", "pane": {"background": "#12131400"}},
                    },
                    {
                        "id": "vc-split-node-1",
                        "type": "column",
                        "size": {"weight": 1},
                        "children": [
                            {"id": "vc-split-slot-1", "type": "column", "children": []},
                            {"id": "vc-split-slot-2", "type": "column", "children": []},
                        ],
                    },
                ],
            }
            put(self.layout, json.dumps(split_layout, indent=2))
            install.deploy(self.home)
            self.assertEqual(json.loads(self.layout.read_bytes()), split_layout)
            install.deploy(self.home, remove=True)
            self.assertFalse((self.home / install.STATE / "edits").exists())

    @unittest.skipUnless(os.name == "nt", "Windows NTFS ACL test")
    def test_windows_install_inherits_acl_and_heals_protected_files(self):
        # Set up outside TemporaryDirectory() because Python 3.12+ creates it with 0o700.
        root = Path(gettempdir()) / f"herdr-acl-{uuid.uuid4().hex}"
        root.mkdir()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        acl_home = (root / "home").resolve()
        put(acl_home / "layouts/main.json", '{"keep":true}')
        put(acl_home / "shared.json", '{"layout":"main"}')

        with patch.object(self, "home", acl_home):
            install.deploy(acl_home, no_switch=True)
            for rel in (
                "mods/vc-source/main.js",
                "mods/vc-side/main.js",
                "layouts/vc-left.json",
                "themes/vc-dark.json",
                install.MANIFEST,
            ):
                self.assertFalse(install._has_protected_dacl(acl_home / rel), rel)

            main_js = acl_home / "mods/vc-source/main.js"
            original_bytes = main_js.read_bytes()
            with TemporaryDirectory(dir=acl_home) as temp:
                broken = Path(temp) / "main.js"
                broken.write_bytes(original_bytes)
                broken.replace(main_js)
            self.assertTrue(install._has_protected_dacl(main_js))

            install.deploy(acl_home, no_switch=True)
            self.assertFalse(install._has_protected_dacl(main_js))
            self.assertEqual(main_js.read_bytes(), original_bytes)

            install.deploy(acl_home, no_switch=True, ctrl_c="copy")
            programs = acl_home / install.PROGRAMS_FILE
            self.assertTrue(programs.is_file())
            self.assertFalse(install._has_protected_dacl(programs))
            self.assertFalse(install._has_protected_dacl(acl_home / install.KEYS_FILE))
            prog_bytes = programs.read_bytes()
            with TemporaryDirectory(dir=acl_home) as temp:
                broken = Path(temp) / "programs.json"
                broken.write_bytes(prog_bytes)
                broken.replace(programs)
            self.assertTrue(install._has_protected_dacl(programs))
            install.deploy(acl_home, no_switch=True)
            self.assertFalse(install._has_protected_dacl(programs))
            self.assertEqual(programs.read_bytes(), prog_bytes)

    def test_codex_copy_auto_tracks_ctrl_c_and_cleans_up(self):
        programs = self.home / install.PROGRAMS_FILE
        backup = self.home / install.PROGRAMS_BACKUP
        install.deploy(self.home)
        self.assertFalse(programs.exists())
        install.deploy(self.home, ctrl_c="copy")
        self.assertTrue(programs.exists())
        self.assertFalse(backup.exists())
        self.assertEqual(json.loads(programs.read_bytes())["programs"]["codex"]["run"], install.CODEX_COPY_RUN)
        install.deploy(self.home)
        self.assertEqual(json.loads(programs.read_bytes())["programs"]["codex"]["run"], install.CODEX_COPY_RUN)
        install.deploy(self.home, ctrl_c="off")
        self.assertFalse(programs.exists())
        install.deploy(self.home, ctrl_c="smart")
        self.assertTrue(programs.exists())
        install.deploy(self.home, remove=True)
        self.assertFalse(programs.exists())

    def test_codex_copy_preserves_and_restores_existing_programs_json(self):
        programs = self.home / install.PROGRAMS_FILE
        original = (
            '{\n'
            '    "programs": {\n'
            '        "claude": {\n'
            '            "run": ["my-claude"]\n'
            '        },\n'
            '        "codex": {\n'
            '            "name": "Codex CLI",\n'
            '            "run": ["my-codex"]\n'
            '        }\n'
            '    }\n'
            '}\n'
        )
        put(programs, original)
        install.deploy(self.home, ctrl_c="copy")
        data = json.loads(programs.read_bytes())
        self.assertEqual(data["programs"]["claude"]["run"], ["my-claude"])
        self.assertEqual(data["programs"]["codex"]["name"], "Codex CLI")
        self.assertEqual(data["programs"]["codex"]["run"], install.CODEX_COPY_RUN)
        # Unmodified uninstall restores byte-for-byte.
        install.deploy(self.home, ctrl_c="off")
        self.assertEqual(programs.read_text(encoding="utf-8"), original)
        self.assertFalse((self.home / install.PROGRAMS_BACKUP).exists())
        # Modified unrelated entries are preserved across surgical restore.
        install.deploy(self.home, ctrl_c="copy")
        edited = json.loads(programs.read_bytes())
        edited["programs"]["gemini"] = {"run": ["gemini"]}
        put(programs, json.dumps(edited, indent=2) + "\n")
        install.deploy(self.home, remove=True)
        final = json.loads(programs.read_bytes())
        self.assertEqual(final["programs"]["claude"]["run"], ["my-claude"])
        self.assertEqual(final["programs"]["gemini"]["run"], ["gemini"])
        self.assertEqual(final["programs"]["codex"]["run"], ["my-codex"])
        self.assertFalse((self.home / install.PROGRAMS_BACKUP).exists())
        # User custom codex.run override is not clobbered on uninstall.
        put(programs, original)
        install.deploy(self.home, ctrl_c="copy")
        custom = json.loads(programs.read_bytes())
        custom["programs"]["codex"]["run"] = ["user-codex"]
        custom_text = json.dumps(custom, indent=4) + "\n"
        put(programs, custom_text)
        install.deploy(self.home, remove=True)
        self.assertEqual(programs.read_text(encoding="utf-8"), custom_text)

    def test_codex_copy_explicit_on_and_off_override_ctrl_c(self):
        programs = self.home / install.PROGRAMS_FILE
        keys = self.home / install.KEYS_FILE
        # Opt-out persists across upgrades while ctrl-c stays active.
        install.deploy(self.home, ctrl_c="copy", codex_copy="off")
        self.assertEqual(json.loads(keys.read_bytes())["terminal"]["ctrl-c"], "vc-tabs.copy-only")
        self.assertFalse(programs.exists())
        install.deploy(self.home)
        install.deploy(self.home, ctrl_c="smart")
        self.assertFalse(programs.exists())
        # Disabling ctrl-c clears opt-out so future ctrl-c re-enables default codex copy.
        install.deploy(self.home, ctrl_c="off")
        install.deploy(self.home, ctrl_c="copy")
        self.assertTrue(programs.exists())
        install.deploy(self.home, ctrl_c="off")
        # Standalone explicit opt-in survives ctrl-c toggles (including macOS) until --codex-copy off or remove.
        with patch.object(install.sys, "platform", "darwin"):
            install.deploy(self.home, codex_copy="on")
        self.assertTrue(programs.exists())
        install.deploy(self.home, ctrl_c="copy")
        install.deploy(self.home, ctrl_c="off")
        self.assertTrue(programs.exists())
        install.deploy(self.home, codex_copy="off")
        self.assertFalse(programs.exists())
        install.deploy(self.home, codex_copy="on")
        install.deploy(self.home, remove=True)
        self.assertFalse(programs.exists())

    def test_codex_copy_rolls_back_on_rejected_switch(self):
        programs = self.home / install.PROGRAMS_FILE
        put(programs, '{"programs":{"claude":{"run":["claude"]}}}\n')
        before = snapshot(self.home)
        with patch.object(install, "_switch", side_effect=RuntimeError("rejected")):
            with self.assertRaisesRegex(RuntimeError, "rejected"):
                install.deploy(self.home, codex_copy="on")
        self.assertEqual(snapshot(self.home), before)

    def test_acl_heal_preserves_wallpaper_layout_edits(self):
        layout = {"theme": "vc-dark", "root": {"children": [
            {"id": "main", "background": "border", "content": {"pane": {"background": "body"}}}
        ]}}

        def build(home, dest):
            self.build(home, dest)
            put(dest / "layouts/vc-left.json", json.dumps(layout))

        written = []
        real_write = install._write

        def spy_write(path, data):
            written.append(path)
            return real_write(path, data)

        with patch.object(install, "_build", build):
            install.deploy(self.home, no_switch=True)
            edited = json.loads(self.layout.read_bytes())
            edited["theme"] = "vc-light"
            edited["terminal_opacity"] = 0
            main = edited["root"]["children"][0]
            main["background"] = {"image": "backgrounds/abc.jpg"}
            main["content"]["pane"].pop("background")
            edited_bytes = json.dumps(edited, indent=4).encode("utf-8")
            self.layout.write_bytes(edited_bytes)

            with patch.object(install, "_has_protected_dacl", side_effect=lambda p: p == self.layout), \
                    patch.object(install, "_write", side_effect=spy_write):
                install.deploy(self.home, no_switch=True)

            self.assertIn(self.layout, written)
            self.assertEqual(self.layout.read_bytes(), edited_bytes)


if __name__ == "__main__":
    unittest.main()
