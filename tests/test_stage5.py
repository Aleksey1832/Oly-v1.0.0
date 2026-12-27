"""Headless security regression. Run only via run_baseline.py --security."""
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parent
if (__name__ != "__main__" or not sys.flags.isolated or Path.cwd() != ROOT
        or ROOT.parent.name != "test_output" or ROOT.parent.parent.name != "tests"
        or not ROOT.name.startswith("oly-baseline-")
        or not (ROOT / ".oly-test-sandbox").is_file()
        or "core.license" not in sys.modules or "core.activation" not in sys.modules
        or "core.secrets" in sys.modules):
    raise SystemExit("REFUSED: run_baseline.py --security only")

import json
import hashlib
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta
from contextlib import contextmanager
import subprocess
import config
from core import license as lic, hardware as hw, activation
from activation_fixture import fixture_key, ORIGINAL_PUBLIC_KEY

FAKE_HWID = hashlib.sha256(b"oly-stage5-synthetic-hardware").hexdigest()
PIN = "1234"
KEY = fixture_key(FAKE_HWID[:16])


@contextmanager
def fixture(name):
    folder = lic.LICENSE_DIR / name
    folder.mkdir()
    with patch.multiple(lic, LICENSE_DIR=folder, LICENSE_FILE=folder / "license.dat",
                        ATTEMPTS_FILE=folder / "attempts.dat",
                        get_hardware_id=lambda: FAKE_HWID):
        yield


class Stage5(unittest.TestCase):
    def active(self):
        manager = lic.LicenseManager()
        self.assertTrue(manager.activate_first_run(PIN, KEY))
        return manager

    def test_s01_wrong_key_no_file_then_retry(self):
        with fixture("s01_retry"):
            manager = lic.LicenseManager()
            self.assertFalse(manager.activate_first_run(PIN, "XXXX-XXXX-XXXX-XXXX"))
            self.assertFalse(lic.LICENSE_FILE.exists())
            self.assertTrue(lic.LicenseManager().is_first_run())
            self.assertTrue(manager.activate_first_run(PIN, KEY))
            self.assertTrue(lic.LicenseManager().is_activated())

    def test_s01_write_failure(self):
        with fixture("s01_write"):
            manager = lic.LicenseManager()
            with patch.object(lic.os, "replace", side_effect=OSError("test")):
                self.assertFalse(manager.activate_first_run(PIN, KEY))
            self.assertFalse(manager.is_activated())
            self.assertFalse(lic.LICENSE_FILE.exists())
            self.assertEqual(list(lic.LICENSE_DIR.glob("*.tmp")), [])
            self.assertTrue(manager.activate_first_run(PIN, KEY))

    def test_s05_activation_fails_if_attempt_reset_fails(self):
        with fixture("s05_activation_reset"):
            manager = lic.LicenseManager()
            original = Path.unlink
            def deny(path, *args, **kwargs):
                if path == lic.ATTEMPTS_FILE:
                    raise PermissionError("test")
                return original(path, *args, **kwargs)
            with patch.object(Path, "unlink", deny):
                self.assertFalse(manager.activate_first_run(PIN, KEY))
            self.assertFalse(manager.is_activated())
            self.assertFalse(lic.LICENSE_FILE.exists())
            self.assertTrue(manager.activate_first_run(PIN, KEY))

    def test_s02_reject_other_hwid_and_bad_key(self):
        with fixture("s02_record"):
            self.active()
            good = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
            for k, v in (("hw_id", FAKE_HWID[:-1] + ("0" if FAKE_HWID[-1] != "0" else "1")),
                         ("serial_key", None), ("serial_key", "XXXX-XXXX-XXXX-XXXX"),
                         ("activated", "true")):
                with self.subTest(field=k, value_type=type(v).__name__):
                    lic.LICENSE_FILE.write_text(json.dumps(dict(good, **{k: v})), encoding="utf-8")
                    manager = lic.LicenseManager()
                    self.assertTrue(manager.is_first_run())
                    self.assertFalse(manager.is_activated())
                    self.assertFalse(manager.verify_pin(PIN))
            lic.LICENSE_FILE.write_text(json.dumps(good), encoding="utf-8")
            self.assertTrue(lic.LicenseManager().verify_pin(PIN))

    def test_s03_salted_pin(self):
        results = []
        for name in ("s03_a", "s03_b"):
            with fixture(name):
                self.active()
                record = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
                self.assertEqual(record["pin_iterations"], 600_000)
                self.assertEqual(len(bytes.fromhex(record["pin_salt"])), 16)
                self.assertEqual(record["pin_hash"], hashlib.pbkdf2_hmac(
                    "sha256", PIN.encode(), bytes.fromhex(record["pin_salt"]), 600_000, dklen=32).hex())
                results.append(record)
        self.assertNotEqual(results[0]["pin_salt"], results[1]["pin_salt"])
        self.assertNotEqual(results[0]["pin_hash"], results[1]["pin_hash"])

    def test_s06_signature_and_no_private_module(self):
        self.assertNotIn("core.secrets", sys.modules)
        self.assertFalse((ROOT / "core/secrets.py").exists())
        self.assertFalse((ROOT / "_ADMIN_STUFF").exists())
        self.assertFalse((ROOT / "core/demo_license.py").exists())
        formatted = "-".join(FAKE_HWID[i:i+4] for i in range(0,16,4)).upper()
        self.assertEqual(len(KEY), 86)
        self.assertEqual(KEY, fixture_key(formatted))
        self.assertTrue(activation.verify_serial(formatted, KEY))
        self.assertTrue(activation.verify_serial(formatted, " " + KEY + "\n"))
        for bad in (None, "", KEY[:-1], KEY+"=", KEY+"A", KEY[:8]+"!"+KEY[9:],
                    KEY[:5]+("A" if KEY[5] != "A" else "B")+KEY[6:],
                    KEY.upper(), "XXXX-XXXX-XXXX-XXXX"):
            with self.subTest(bad=bad):
                self.assertFalse(activation.verify_serial(formatted, bad))
        self.assertFalse(activation.verify_serial("0000000000000000", KEY))
        self.assertFalse(activation.verify_serial("not hwid", KEY))

    def test_s06_real_and_missing_public_key_reject_test_signature(self):
        for public in ("", "00", ORIGINAL_PUBLIC_KEY):
            with patch.object(activation, "PUBLIC_KEY_HEX", public):
                self.assertFalse(activation.verify_serial(FAKE_HWID[:16], KEY))

    def test_s06_wrong_signature_after_restart(self):
        with fixture("s06_other"):
            self.active()
            altered = json.loads(lic.LICENSE_FILE.read_text(encoding="utf-8"))
            altered["serial_key"] = fixture_key("0000000000000000")
            lic.LICENSE_FILE.write_text(json.dumps(altered), encoding="utf-8")
            self.assertFalse(lic.LicenseManager().is_activated())

    def test_s05_five_attempts_and_expiry(self):
        with fixture("s05_five"):
            manager = self.active()
            for index in range(5):
                self.assertFalse(manager.verify_pin("0000"))
                self.assertEqual(manager.is_blocked()[0], index == 4)
            self.assertFalse(lic.LicenseManager().verify_pin(PIN))
            lic.ATTEMPTS_FILE.write_text(json.dumps({"attempts":5,
                "block_until":(datetime.now()-timedelta(seconds=1)).isoformat()}), encoding="utf-8")
            self.assertEqual(manager.get_pin_status_info()["attempts"], 0)
            self.assertFalse(manager.is_blocked()[0])
            self.assertTrue(manager.verify_pin(PIN))
            self.assertFalse(lic.ATTEMPTS_FILE.exists())

    def test_s05_correct_pin_resets_attempts(self):
        with fixture("s05_reset"):
            manager = self.active()
            self.assertFalse(manager.verify_pin("0000"))
            self.assertEqual(manager.get_pin_status(), (1,None))
            self.assertTrue(manager.verify_pin(PIN))
            self.assertEqual(manager.get_pin_status(), (0,None))

    def test_s05_corrupt_attempts_fail_closed(self):
        with fixture("s05_corrupt"):
            self.active()
            for text in ("{", "null", '{"attempts":true}', '{"attempts":-1}', '{"attempts":6}',
                         '{"attempts":5}', '{"attempts":5,"block_until":"invalid"}',
                         '{"attempts":1,"block_until":"2026-01-01T00:00:00"}',
                         json.dumps({"attempts":5,"block_until":(datetime.now()+timedelta(days=15)).isoformat()})):
                with self.subTest(record_type=text[:18]):
                    lic.ATTEMPTS_FILE.write_text(text, encoding="utf-8")
                    manager=lic.LicenseManager()
                    self.assertFalse(manager.verify_pin(PIN))
                    repaired=json.loads(lic.ATTEMPTS_FILE.read_text(encoding="utf-8"))
                    self.assertEqual(repaired["attempts"], 5)
                    deadline=datetime.fromisoformat(repaired["block_until"])
                    self.assertTrue(datetime.now() < deadline <= datetime.now()+timedelta(minutes=15))
                    self.assertTrue(lic.LicenseManager().is_blocked()[0])

    def test_s05_attempt_write_failure_blocks_session(self):
        with fixture("s05_write"):
            manager=self.active()
            with patch.object(lic.os,"replace",side_effect=OSError("test")):
                self.assertFalse(manager.verify_pin("0000"))
            self.assertTrue(manager.is_blocked()[0])
            self.assertFalse(manager.verify_pin(PIN))
            self.assertEqual(list(lic.LICENSE_DIR.glob("*.tmp")),[])

    def test_s05_read_permission_error_blocks(self):
        with fixture("s05_read"):
            manager=self.active()
            original=Path.open
            def deny(path,*args,**kwargs):
                if path == lic.ATTEMPTS_FILE:
                    raise PermissionError("test")
                return original(path,*args,**kwargs)
            with patch.object(Path,"open",deny):
                self.assertTrue(manager.is_blocked()[0])
                self.assertFalse(manager.verify_pin(PIN))

    def test_s09_windows_commands_mocked(self):
        with patch.object(hw.platform,"system",return_value="Windows"), patch.object(
            hw.subprocess,"check_output",side_effect=["CPU123\n","DISK123\n"]
        ) as call:
            self.assertEqual(hw.HardwareCollector.get_cpu_id(),"CPU123")
            self.assertEqual(hw.HardwareCollector.get_disk_serial(),"DISK123")
        for item, expression in zip(call.call_args_list,(
            "(Get-WmiObject Win32_Processor).ProcessorId",
            "(Get-WmiObject Win32_DiskDrive).SerialNumber",
        )):
            args=item.args[0]
            self.assertIsInstance(args,list)
            self.assertTrue(args[0].replace("\\","/").lower().endswith("/system32/windowspowershell/v1.0/powershell.exe"))
            self.assertEqual(args[1:],["-NoProfile","-NonInteractive","-Command",expression])
            self.assertFalse(item.kwargs["shell"])
            self.assertEqual(item.kwargs["timeout"],5)

    def test_s09_macos_commands_mocked(self):
        with patch.object(hw.platform,"system",return_value="Darwin"), patch.object(
            hw.subprocess,"check_output",side_effect=["Serial Number (system): SERIAL123\n","CPU name\n","Volume UUID: UUID123\n"]
        ) as call:
            self.assertEqual(hw.HardwareCollector.get_mac_serial(),"SERIAL123")
            self.assertEqual(hw.HardwareCollector.get_cpu_id(),hashlib.sha256(b"CPU name").hexdigest()[:16])
            self.assertEqual(hw.HardwareCollector.get_disk_serial(),"UUID123")
        for item in call.call_args_list:
            self.assertIsInstance(item.args[0],list)
            self.assertFalse(item.kwargs["shell"])

    def test_s09_linux_command_mocked(self):
        with patch.object(hw.platform,"system",return_value="Linux"), patch.object(
            hw.subprocess,"check_output",return_value="UUID123\n") as call:
            self.assertEqual(hw.HardwareCollector.get_disk_serial(),"UUID123")
        self.assertFalse(call.call_args.kwargs["shell"])
        self.assertEqual(call.call_args.args[0][1:],["-o","UUID","-n","/dev/sda"])

    def test_s09_timeout_falls_back(self):
        with patch.object(hw.platform,"system",return_value="Windows"), patch.object(
            hw.subprocess,"check_output",side_effect=subprocess.TimeoutExpired("test",5)):
            self.assertIsNone(hw.HardwareCollector.get_cpu_id())
            self.assertIsNone(hw.HardwareCollector.get_disk_serial())

    def test_s07_windows_frozen_uses_profile(self):
        with patch.object(config.sys,"frozen",True,create=True), patch.object(config.sys,"platform","win32"):
            self.assertEqual(Path(config._get_persistent_dir()),ROOT / "appdata/Oly")
        self.assertEqual(Path(config._get_persistent_dir()),ROOT)
        self.assertEqual(Path(config.DB_PATH),ROOT / "data/tasks.db")

    def test_s07_frozen_config_import(self):
        code = ("import logging.handlers, sys, runpy; "
                "from pathlib import Path; "
                "sys.platform='win32'; "
                "sys.frozen=True; "
                "c=runpy.run_path('config.py'); "
                "assert Path(c['DB_PATH']) == Path.cwd()/'appdata/Oly/tasks.db'; "
                "assert Path(c['LOGS_DIR']) == Path.cwd()/'appdata/Oly/logs'; "
                "assert (Path(c['LOGS_DIR'])/'app.log').is_file()")
        subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=ROOT, check=True)

    def test_s07_installer_permissions(self):
        if not (ROOT/"installer.iss").is_file():
            self.skipTest("Local installer script is not present")
        source=(ROOT/"installer.iss").read_text(encoding="utf-8")
        active=[line.strip().lower() for line in source.splitlines() if not line.lstrip().startswith(";")]
        self.assertTrue(any("privilegesrequired=admin"==line for line in active))
        self.assertFalse(any("permissions:" in line for line in active))
        self.assertFalse(any(line=="[run]" for line in active))
        self.assertFalse(any("runascurrentuser" in line for line in active))

    def test_g01_ignore_rules_present(self):
        rules=(ROOT/".gitignore").read_text(encoding="utf-8").splitlines()
        for pattern in ("*.exe",".env",".env.*","*.pem","*.key","*.lic","*.dat",
                        "core/secrets.py","_ADMIN_STUFF/","test_output/"):
            self.assertIn(pattern,rules)
        self.assertNotIn("core/activation.py",rules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
