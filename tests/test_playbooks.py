"""Run the real playbooks and role files against a mock Zabbix API and injected facts.

Nothing here installs packages, uses sudo, touches a firewall or leaves 127.0.0.1.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from mock_zabbix_api import TOKEN, MockZabbix

ROOT = Path(__file__).resolve().parent.parent
HOST = "web01.example.com"
PSK = "0123456789abcdef" * 4


class PlaybookCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.inventory = self.tmp / "hosts.yml"
        self.inventory.write_text(json.dumps({"monitored_servers": {"hosts": {HOST: {}}}}))

    def run_playbook(self, playbook, *args, extra=None, env=None):
        command = ["ansible-playbook", "-i", str(self.inventory), str(ROOT / playbook), *args]
        for values in (self.defaults(), extra or {}):
            command += ["-e", json.dumps(values)]
        full_env = {**os.environ, "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
                    "ANSIBLE_NOCOLOR": "1", "ANSIBLE_FORCE_COLOR": "0", **(env or {})}
        done = subprocess.run(command, cwd=ROOT, env=full_env, capture_output=True, text=True)
        done.output = " ".join((done.stdout + done.stderr).split())
        return done

    def defaults(self):
        return {}

    def assertOk(self, done):
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def assertRefused(self, done, message):
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn(message, done.output)


class AgentRole(PlaybookCase):
    def defaults(self):
        return {"zabbix_agent_server": ["192.0.2.10"], "out_dir": str(self.tmp)}

    def step(self, step, *args, **extra):
        return self.run_playbook("tests/agent.yml", *args, extra={"step": step, **extra})

    def render(self, **extra):
        self.assertOk(self.step("render", **extra))
        text = (self.tmp / "zabbix_agentd.conf").read_text()
        return [line for line in text.splitlines() if line and not line.startswith("#")]

    def compute(self, **extra):
        facts = {"distribution": "Debian", "version": "13", "family": "Debian", "arch": "x86_64"}
        self.assertOk(self.step("compute", **{"facts": facts, **extra}))
        return json.loads((self.tmp / "computed.json").read_text())

    def test_default_config(self):
        self.assertEqual(self.render(), [
            "PidFile=/run/zabbix/zabbix_agentd.pid",
            "LogFile=/var/log/zabbix/zabbix_agentd.log",
            "LogFileSize=0",
            f"Hostname={HOST}",
            "Server=192.0.2.10",
            "ServerActive=192.0.2.10",
            "ListenPort=10050",
            "Include=/etc/zabbix/zabbix_agentd.d/*.conf",
        ])

    def test_psk_config_names_the_file_and_never_the_key(self):
        lines = self.render(zabbix_agent_psk=PSK, zabbix_agent_psk_identity="psk-001",
                            zabbix_agent_server_active=[])
        for line in ("TLSConnect=psk", "TLSAccept=psk", "TLSPSKIdentity=psk-001",
                     "TLSPSKFile=/etc/zabbix/zabbix_agentd.psk"):
            self.assertIn(line, lines)
        self.assertNotIn(PSK, "\n".join(lines))
        self.assertFalse([line for line in lines if line.startswith("ServerActive")])

    def test_active_checks_skip_ranges(self):
        lines = self.render(zabbix_agent_server=["192.0.2.0/24", "192.0.2.10"])
        self.assertIn("Server=192.0.2.0/24,192.0.2.10", lines)
        self.assertIn("ServerActive=192.0.2.10", lines)

    def test_validation(self):
        accepted = [
            {},
            {"zabbix_agent_server": ["192.0.2.0/24", "2001:db8::10"]},
            {"zabbix_agent_server": ["zabbix.example.com"],
             "zabbix_agent_firewall_sources": ["192.0.2.10"]},
            {"zabbix_agent_server": ["zabbix.example.com"], "zabbix_agent_manage_firewall": False},
            {"zabbix_agent_psk": PSK, "zabbix_agent_psk_identity": "psk-001"},
        ]
        for extra in accepted:
            with self.subTest(accepted=extra):
                self.assertOk(self.step("validate", **extra))

        refused = [
            ({"zabbix_agent_server": []}, "at least one address"),
            ({"zabbix_agent_server": ["192.0.2.10\nUserParameter=x,id"]}, "unexpected characters"),
            ({"zabbix_agent_hostname": "web01\n"}, "unexpected characters"),
            ({"zabbix_agent_listen_port": 80}, "The port must be"),
            ({"zabbix_agent_server": ["zabbix.example.com"]}, "Firewall rules need IP addresses"),
            ({"zabbix_agent_firewall_sources": ["0.0.0.0/0"]}, "/0 is refused"),
            ({"zabbix_agent_firewall_sources": ["::/0"]}, "/0 is refused"),
            ({"zabbix_agent_firewall_sources": ["192.0.2.300"]}, "Firewall rules need IP addresses"),
            ({"zabbix_agent_psk": PSK}, "Set both zabbix_agent_psk"),
            ({"zabbix_agent_psk": "abc", "zabbix_agent_psk_identity": "x"}, "Set both zabbix_agent_psk"),
        ]
        for extra, message in refused:
            with self.subTest(refused=extra):
                self.assertRefused(self.step("validate", **extra), message)

    def test_supported_systems_and_repositories(self):
        base = "https://repo.zabbix.com/zabbix/"
        cases = [
            ("Rocky", "9", "RedHat", "x86_64", "7.0", "7.0/rhel/9/$basearch/"),
            ("RedHat", "10", "RedHat", "aarch64", "8.0", "8.0/stable/rhel/10/$basearch/"),
            ("Debian", "13", "Debian", "x86_64", "7.0", "7.0/debian"),
            ("Ubuntu", "24", "Debian", "aarch64", "7.0", "7.0/ubuntu-arm64"),
            ("Ubuntu", "24", "Debian", "aarch64", "8.0", "8.0/stable/ubuntu"),
        ]
        for distribution, version, family, arch, zabbix, path in cases:
            with self.subTest(distribution=distribution, version=version, zabbix=zabbix):
                facts = {"distribution": distribution, "version": version, "family": family, "arch": arch}
                self.assertOk(self.step("supported_os", facts=facts))
                self.assertEqual(self.compute(facts=facts, zabbix_agent_version=zabbix)["uri"], base + path)

    def test_unsupported_systems_are_refused(self):
        for distribution, version, family in (("CentOS", "7", "RedHat"), ("Debian", "11", "Debian"),
                                              ("Fedora", "43", "RedHat"), ("SLES", "15", "Suse")):
            with self.subTest(distribution=distribution, version=version):
                facts = {"distribution": distribution, "version": version, "family": family, "arch": "x86_64"}
                self.assertRefused(self.step("supported_os", facts=facts), "is not supported by this role")

    def test_firewall_selection(self):
        running, stopped = {"stdout": "running"}, {"stdout": "", "stderr": "not running"}
        active, inactive = {"stdout": "Status: active\n\nTo"}, {"stdout": "Status: inactive"}
        missing = {"rc": 2, "msg": "No such file or directory"}
        cases = [
            (running, missing, "firewalld"), (running, inactive, "firewalld"),
            (missing, active, "ufw"), (stopped, active, "ufw"),
            (missing, missing, "none"), (stopped, inactive, "none"), (running, active, "none"),
        ]
        for firewalld, ufw, expected in cases:
            with self.subTest(firewalld=firewalld, ufw=ufw):
                got = self.compute(__zabbix_agent_firewalld_probe=firewalld, __zabbix_agent_ufw_probe=ufw)
                self.assertEqual(got["firewall"], expected)

    def test_uninstall_needs_confirmation(self):
        self.assertRefused(self.step("uninstall"), "zabbix_agent_uninstall_confirm=true")


class ZabbixHostRole(PlaybookCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.pem = str(Path(tmp.name) / "server.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                        "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                        "-keyout", cls.pem + ".key", "-out", cls.pem + ".crt"],
                       check=True, capture_output=True)
        Path(cls.pem).write_text(Path(cls.pem + ".key").read_text() + Path(cls.pem + ".crt").read_text())

    def setUp(self):
        super().setUp()
        self.zabbix = MockZabbix(self.pem)
        self.addCleanup(self.zabbix.close)

    def defaults(self):
        return {"zabbix_host_api_url": self.zabbix.url, "zabbix_host_api_validate_certs": False,
                "zabbix_host_ip": "192.0.2.11"}

    def play(self, playbook, *args, token=TOKEN, **extra):
        return self.run_playbook(f"playbooks/{playbook}.yml", *args, extra=extra,
                                 env={"ZABBIX_API_TOKEN": token})

    def register(self, *args, **extra):
        values = {"zabbix_host_groups": ["Linux servers"],
                  "zabbix_host_templates": ["Linux by Zabbix agent"],
                  "zabbix_host_macros": [{"macro": "{$OWNER}", "value": "platform-team"}], **extra}
        # Fact gathering would need the server, so it runs locally here.
        return self.play("onboard", "--tags", "register", "--connection", "local", *args, **values)

    def test_register_creates_the_host_and_is_idempotent(self):
        self.assertOk(self.register())
        host = self.zabbix.hosts[HOST]
        self.assertEqual(host["groups"], [{"groupid": "2"}])
        self.assertEqual(host["templates"], [{"templateid": "10"}])
        self.assertEqual(host["macros"][0]["macro"], "{$OWNER}")
        self.assertEqual((host["interfaces"][0]["ip"], host["interfaces"][0]["port"]), ("192.0.2.11", "10050"))
        writes = len(self.zabbix.writes)
        again = self.register()
        self.assertOk(again)
        self.assertIn("changed=0", again.stdout)
        self.assertEqual(len(self.zabbix.writes), writes)

    def test_register_with_proxy_and_psk_hides_secrets(self):
        done = self.register("-vvv", zabbix_host_proxy="proxy01.example.com",
                             zabbix_agent_psk=PSK, zabbix_agent_psk_identity="psk-001")
        self.assertOk(done)
        host = self.zabbix.hosts[HOST]
        self.assertEqual((host["monitored_by"], host["proxyid"]), ("1", "20"))
        self.assertEqual((host["tls_connect"], host["tls_accept"]), ("2", "2"))
        self.assertEqual(self.zabbix.writes[0][1]["tls_psk"], PSK)
        # The command line that this test builds is echoed by -vvv, so look at task output only.
        tasks = done.stdout[done.stdout.index("PLAY ["):]
        self.assertNotIn(PSK, tasks)
        self.assertNotIn(TOKEN, tasks)

    def test_check_mode_writes_nothing(self):
        done = self.register("--check", "--diff")
        self.assertOk(done)
        self.assertIn("changed=1", done.stdout)
        self.assertEqual(self.zabbix.writes, [])

    def test_update_replaces_only_the_lists_that_are_set(self):
        self.assertOk(self.register())
        self.zabbix.hosts[HOST]["status"] = "1"
        self.assertOk(self.play("update_host", zabbix_host_groups=["Databases"]))
        host = self.zabbix.hosts[HOST]
        self.assertEqual(host["groups"], [{"groupid": "3"}])
        self.assertEqual(host["templates"], [{"templateid": "10"}])
        self.assertEqual(host["macros"][0]["value"], "platform-team")
        self.assertEqual(host["interfaces"][0]["ip"], "192.0.2.11")
        self.assertEqual(host["status"], "1", "a disabled host must stay disabled")

    def test_update_does_not_create_a_missing_host(self):
        self.assertRefused(self.play("update_host", zabbix_host_groups=["Databases"]), "is not in Zabbix")
        self.assertEqual(self.zabbix.hosts, {})

    def test_remove_needs_a_limit_and_confirmation(self):
        self.assertOk(self.register())
        self.assertRefused(self.play("remove_host", zabbix_host_remove_confirm=True), "with --limit")
        self.assertRefused(self.play("remove_host", "--limit", HOST), "zabbix_host_remove_confirm=true")
        self.assertOk(self.play("remove_host", "--limit", HOST, "--check"))
        self.assertIn(HOST, self.zabbix.hosts)
        self.assertOk(self.play("remove_host", "--limit", HOST, zabbix_host_remove_confirm=True))
        self.assertEqual(self.zabbix.hosts, {})

    def test_bad_api_settings_are_refused(self):
        self.assertRefused(self.register(zabbix_host_api_url="http://zabbix.example.com"), "https:// URL")
        self.assertRefused(self.play("update_host", token=""), "ZABBIX_API_TOKEN")

    def test_wrong_token_fails_without_writing(self):
        done = self.play("update_host", token="wrong", zabbix_host_no_log=False, zabbix_host_groups=["Databases"])
        self.assertRefused(done, "Not authorized")
        self.assertEqual(self.zabbix.writes, [])


if __name__ == "__main__":
    unittest.main()
